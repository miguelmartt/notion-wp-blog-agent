"""HTTP con reintentos para las APIs conocidas (Notion, WordPress, Serper, Telegram).

Qué se repite:

- 429: el servidor no ha atendido la petición. Se espera lo que pida.
- La conexión no llegó a abrirse: tampoco ha podido hacer nada.
- 5xx, 409 o corte a medias: solo si repetir es inofensivo. En un alta no se sabe si
  llegó a crearse, así que decide quien llama (ver wordpress.wp_publish_draft).

Las páginas de la SERP no pasan por aquí: tienen su propia descarga, con topes. La IA
tampoco (ver proveedores._llamar), pero espera igual.
"""

import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError

from .errores import ErrorExplicado
from .secretos import log

ESPERAS = (2, 8, 20)  # segundos antes de cada reintento, si el servidor no dice otra cosa
ESPERA_MAXIMA = 90  # si pide más, no se espera: la siguiente ejecución lo intentará
# 409 es el de Notion cuando dos cambios chocan.
TEMPORALES = frozenset({408, 409, 500, 502, 503, 504, 520, 521, 522, 523, 524, 529})
# No se ha podido conectar, o se ha cortado antes de tener la respuesta entera.
CORTES = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)


def _no_salio(error):
    """La conexión no llegó a abrirse: el servidor no ha recibido nada."""
    if isinstance(error, requests.ConnectTimeout):
        return True
    motivo = getattr(error.args[0], "reason", None) if error.args else None
    return isinstance(motivo, (NewConnectionError, ConnectTimeoutError))


def _espera_pedida(respuesta):
    """Segundos que pide el servidor (Retry-After o el JSON de Telegram), o None."""
    valor = respuesta.headers.get("Retry-After")
    if valor is None:
        try:
            valor = respuesta.json()["parameters"]["retry_after"]
        except Exception:  # lo normal: no lo dice
            return None
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        pass
    try:
        fecha = parsedate_to_datetime(str(valor))
    except (TypeError, ValueError):
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return max(0, int((fecha - datetime.now(timezone.utc)).total_seconds()) + 1)


def esperar(servicio, motivo, intento, respuesta=None):
    """Espera antes de repetir. False si hay que dejarlo: ya van todos, o pide demasiado."""
    if intento == len(ESPERAS):
        return False
    segundos = None if respuesta is None else _espera_pedida(respuesta)
    if segundos is None:
        segundos = ESPERAS[intento]
    elif segundos > ESPERA_MAXIMA:
        log.warning("%s pide esperar %s s: lo dejo.", servicio, segundos)
        return False
    log.warning("%s: %s. Reintento %s de %s en %s s.", servicio, motivo, intento + 1, len(ESPERAS), segundos)
    time.sleep(segundos)
    return True


def _certificado_malo(error):
    """Repetir no lo arregla. Los demás fallos de TLS son cortes como otro cualquiera."""
    return isinstance(error, requests.exceptions.SSLError) and "CERTIFICATE_VERIFY_FAILED" in str(error)


def pedir(metodo, url, *, repetible, **opciones):
    """requests.<metodo>(url, ...) con reintentos. Devuelve la última respuesta.

    `repetible`: repetir la petición no cambia nada (lecturas, búsquedas, poner
    un valor). Con False solo se reintenta lo que seguro que no se ha procesado.
    """
    servicio = url.split("/")[2]  # el resto puede llevar tokens (Telegram) o ids
    intento = 0
    while True:
        try:
            respuesta = getattr(requests, metodo)(url, **opciones)
        except CORTES as e:
            repetir = not _certificado_malo(e) and (repetible or _no_salio(e))
            if not (repetir and esperar(servicio, type(e).__name__, intento)):
                raise
        else:
            codigo = respuesta.status_code
            repetir = codigo == 429 or (repetible and codigo in TEMPORALES)
            if not (repetir and esperar(servicio, codigo, intento, respuesta)):
                return respuesta
        intento += 1


def pedir_o_explicar(quien, metodo, url, **opciones):
    """Como `pedir`, pero si el servicio no responde lanza un ErrorExplicado temporal."""
    try:
        respuesta = pedir(metodo, url, **opciones)
    except CORTES as e:
        if _certificado_malo(e):
            raise ErrorExplicado(f"El certificado https de {quien} no es válido") from None
        raise ErrorExplicado(f"{quien} no responde ({type(e).__name__})", temporal=True) from None
    if respuesta.status_code == 429 or respuesta.status_code in TEMPORALES:
        raise ErrorExplicado(f"{quien} no responde bien ahora ({respuesta.status_code})", temporal=True)
    return respuesta
