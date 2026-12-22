"""Proveedores de IA: OpenAI, Anthropic y Gemini, con la misma entrada y la misma salida.

`pedir_json` manda las instrucciones con un esquema y devuelve el diccionario. Cada
proveedor avisa a su manera de que ha cortado, se ha negado o no puede seguir: aquí
todo acaba en un ErrorExplicado.

Una respuesta que se corta puede haberse cobrado, así que esa llamada no se repite sola.
Solo se reintenta lo que seguro que no se ha llegado a escribir (ver `_llamar`).
"""

import json
import re

from . import config, costes, red
from .errores import ErrorExplicado
from .secretos import log

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
# Tope del segundo intento, cuando la respuesta no ha cabido en AI_MAX_TOKENS.
TOPE_AMPLIADO = 32000

# Se crean al usarlos: importar el paquete no necesita claves ni las dos librerías.
openai_client = None
anthropic_client = None
_no_admite = set()  # opciones que el modelo ha rechazado en esta ejecución


class _Cortada(Exception):
    """La respuesta no vale, pero otra igual puede salir bien."""


def parse_json_robusto(texto):
    """Extrae JSON aunque venga con fences o comas finales."""
    t = texto.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?", "", t).strip()
        t = re.sub(r"```$", "", t).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        ini = t.find("{")
        fin = t.rfind("}")
        if ini >= 0 and fin > ini:
            candidato = re.sub(r",\s*}", "}", t[ini : fin + 1])
            candidato = re.sub(r",\s*]", "]", candidato)
            return json.loads(candidato)
        raise


def pedir_json(sistema, usuario, esquema, temperatura=None):
    """Respuesta de la IA como diccionario. Reintenta una vez si llega cortada o rota."""
    pedir = _anthropic if config.AI_PROVIDER == "anthropic" else _openai
    tope = config.AI_MAX_TOKENS
    for ultimo in (False, True):
        try:
            datos = parse_json_robusto(pedir(sistema, usuario, esquema, temperatura, tope))
            if isinstance(datos, dict):
                # Sin medios emojis (\ud83d a secas): no se pueden guardar ni mandar a ningún sitio.
                return json.loads(json.dumps(datos, ensure_ascii=False).encode("utf-8", "ignore"))
            motivo = "no es un objeto JSON"
        except _Cortada as e:
            motivo = str(e)
        except json.JSONDecodeError:
            motivo = "el JSON no está completo"
        except ErrorExplicado as e:
            if ultimo and e.temporal:  # el primer intento se ha pagado: que no se repita solo en cada ejecución
                raise ErrorExplicado(str(e), detiene=e.detiene) from e
            raise
        if not ultimo:
            log.warning("Respuesta de %s no válida (%s): lo pido otra vez.", config.AI_NOMBRE, motivo)
            tope = max(tope, TOPE_AMPLIADO)
    raise ErrorExplicado(f"{config.AI_NOMBRE} no ha dado una respuesta válida: {motivo}")


def comprobar_modelo():
    """Pregunta por el modelo, sin gastar tokens. Lanza ErrorExplicado si no se puede usar."""
    cliente = _cliente_anthropic() if config.AI_PROVIDER == "anthropic" else _cliente_openai()
    _llamar(lambda: cliente.models.retrieve(config.AI_MODEL), gratis=True)


def _llamar(hacer, opcionales=(), gratis=False):
    """Hace una llamada a la IA y explica sus fallos.

    Las librerías van sin sus reintentos porque repiten también lo que se queda sin
    respuesta, y eso puede pagarse dos veces. Aquí solo se repite lo que el proveedor
    ha rechazado o no ha llegado a recibir, o todo si preguntar es `gratis`.
    `opcionales` son las opciones que se pueden dejar de mandar si el modelo no las admite.
    """
    intento = 0
    while True:
        try:
            return hacer()
        except Exception as e:
            if getattr(e, "status_code", None) == 400 and _adaptar(e, opcionales):
                continue
            fallo, repetir = _explicar(e, gratis)
            if not fallo:
                raise
            if not (repetir and red.esperar(config.AI_MODEL, fallo, intento, getattr(e, "response", None))):
                raise fallo from e
        intento += 1


# Anthropic puede fallar con la respuesta ya abierta: el código HTTP es un 200 y manda el tipo.
_CODIGO_DE = {"overloaded_error": 529, "api_error": 500, "timeout_error": 504, "rate_limit_error": 429}
_SIN_SALDO = re.compile("insufficient_quota|credit balance|api usage limits|billing_hard_limit")


def _es(e, *nombres):
    """Las dos librerías llaman igual a sus errores, y así no hace falta tenerlas instaladas."""
    return any(clase.__name__ in nombres for clase in type(e).__mro__)


def _a_medias(e):
    motivo = f"{config.AI_NOMBRE} no ha terminado de responder ({type(e).__name__}) y puede haberlo cobrado"
    return ErrorExplicado(motivo, detiene=True)


def _explicar(e, gratis=False):
    """(ErrorExplicado, si se puede repetir ya). Sin ErrorExplicado si `e` no es de la librería.

    Casi todos son de la cuenta o del servicio y no han generado nada: se para la
    ejecución y el artículo sigue en Pendiente. Del texto original no se enseña nada:
    puede llevar parte de la clave.
    """
    ia, detalle, repetir = config.AI_NOMBRE, str(e).lower(), False
    codigo, tipo = getattr(e, "status_code", None), getattr(e, "type", None)
    if codigo == 200 or tipo == "timeout_error":
        codigo = _CODIGO_DE.get(tipo, 500)
    if codigo is None:
        if not _es(e, "APIConnectionError", "TransportError"):
            return None, False
        if not (gratis or _es(e.__cause__, "ConnectError", "ConnectTimeout", "PoolTimeout")):
            return _a_medias(e), False
        motivo, repetir = f"{ia} no responde ({type(e).__name__})", True
    elif codigo == 402 or _SIN_SALDO.search(detalle):
        motivo = f"No queda saldo en {ia}, o has llegado a tu límite de gasto"
    elif codigo == 401 or "api key not valid" in detalle:
        motivo = f"{ia} no acepta la clave: revisa {config.AI_VAR_CLAVE}"
    elif codigo == 403:
        motivo = f"La clave de {ia} no tiene permiso para usar {config.AI_MODEL}"
    elif codigo == 404:
        motivo = f"{ia} no tiene el modelo {config.AI_MODEL}: revisa {config.AI_VAR_MODELO}"
    elif codigo == 429:
        motivo, repetir = f"{ia} ha llegado al límite de peticiones de tu cuenta", True
    elif codigo in (408, 504, 524) and not gratis:  # se le ha acabado el tiempo escribiendo
        return _a_medias(e), False
    elif codigo >= 500 or codigo in (408, 409):
        motivo, repetir = f"{ia} está fallando ahora ({codigo})", True
    else:
        return ErrorExplicado(f"{ia} no acepta la petición ({codigo}): mira el log"), False
    cabeceras = getattr(getattr(e, "response", None), "headers", {})
    repetir = repetir and cabeceras.get("x-should-retry") != "false"
    return ErrorExplicado(motivo, detiene=True, temporal=True), repetir


def _falta_libreria(nombre, fichero):
    return ErrorExplicado(f"Falta la librería {nombre}: pip install -r {fichero}", detiene=True, temporal=True)


# --- OpenAI y compatibles (Gemini, o lo que haya en OPENAI_BASE_URL) ---


def _cliente_openai():
    global openai_client
    if openai_client is None:
        try:
            from openai import OpenAI
        except ImportError:
            raise _falta_libreria("openai", "requirements.txt") from None
        base = {"base_url": GEMINI_URL} if config.AI_PROVIDER == "gemini" else {}
        openai_client = OpenAI(api_key=config.AI_API_KEY, max_retries=0, **base)
    return openai_client


def _formato(esquema):
    if "json_schema" not in _no_admite:
        return {"type": "json_schema", "json_schema": {"name": "articulo", "strict": True, "schema": esquema}}
    return {"type": "json_object"}


def _adaptar(e, opcionales):
    """Apunta la opción que el modelo rechaza, para no volver a mandarla. False si no es eso.

    Cada modelo admite unas: los que razonan no quieren temperature, y otros
    servidores compatibles no conocen json_schema.
    """
    detalle = f"{getattr(e, 'param', '')} {e}".lower()
    for pista, opciones in (
        (r"temperature", ("temperature",)),
        (r"reasoning|effort", ("reasoning_effort",)),
        (r"max_(completion_)?tokens", ("max_completion_tokens",)),
        (r"response_format|json_schema", ("json_schema", "response_format")),
    ):
        nueva = next((o for o in opciones if o in opcionales and o not in _no_admite), None)
        if nueva and re.search(pista, detalle):
            log.info("%s no admite %s: sigo sin mandarlo.", config.AI_MODEL, nueva)
            _no_admite.add(nueva)
            return True
    return False


def _openai(sistema, usuario, esquema, temperatura, tope):
    cliente = _cliente_openai()

    def pedir():
        opciones = {"response_format": _formato(esquema), "max_completion_tokens": tope}
        if config.AI_PROVIDER == "openai" and temperatura is not None:
            opciones["temperature"] = temperatura
        if config.AI_EFFORT:
            opciones["reasoning_effort"] = config.AI_EFFORT
        return cliente.chat.completions.create(
            model=config.AI_MODEL,
            messages=[{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
            **{nombre: valor for nombre, valor in opciones.items() if nombre not in _no_admite},
        )

    r = _llamar(pedir, ("temperature", "reasoning_effort", "max_completion_tokens", "json_schema", "response_format"))
    _sumar_openai(r)
    eleccion = (getattr(r, "choices", None) or [None])[0]
    mensaje, final = getattr(eleccion, "message", None), getattr(eleccion, "finish_reason", None)
    if getattr(mensaje, "refusal", None):
        raise ErrorExplicado(f"{config.AI_NOMBRE} se ha negado a escribir este artículo")
    if final == "content_filter":
        raise ErrorExplicado(f"El filtro de contenido de {config.AI_NOMBRE} ha bloqueado este artículo")
    if final == "length":
        raise _Cortada(f"no cabe en {tope} tokens, sube AI_MAX_TOKENS")
    if not getattr(mensaje, "content", None):
        raise _Cortada("está vacía")
    return mensaje.content


def _numero(valor):
    return valor if isinstance(valor, int) else 0


def _sumar_openai(r):
    uso = getattr(r, "usage", None)
    entrada, salida = _numero(getattr(uso, "prompt_tokens", 0)), _numero(getattr(uso, "completion_tokens", 0))
    # Gemini deja fuera de completion_tokens lo que ha pensado, y lo cobra: está en el total.
    salida = max(salida, _numero(getattr(uso, "total_tokens", 0)) - entrada)
    cache = _numero(getattr(getattr(uso, "prompt_tokens_details", None), "cached_tokens", 0))
    costes.actual.sumar(config.AI_MODEL, entrada - cache, cache, salida)


# --- Anthropic ---


def _cliente_anthropic():
    global anthropic_client
    if anthropic_client is None:
        try:
            from anthropic import Anthropic
        except ImportError:
            raise _falta_libreria("anthropic", "requirements-anthropic.txt") from None
        anthropic_client = Anthropic(api_key=config.AI_API_KEY, max_retries=0)
    return anthropic_client


def _anthropic(sistema, usuario, esquema, temperatura, tope):
    cliente = _cliente_anthropic()

    def pedir():
        # Sin temperature: los modelos actuales no la admiten.
        salida = {"format": {"type": "json_schema", "schema": esquema}}
        if config.AI_EFFORT and "reasoning_effort" not in _no_admite:
            salida["effort"] = config.AI_EFFORT
        empezada = False
        try:
            with cliente.messages.stream(
                model=config.AI_MODEL,
                max_tokens=tope,
                system=sistema,
                messages=[{"role": "user", "content": usuario}],
                output_config=salida,
            ) as flujo:
                for _ in flujo:
                    empezada = True
                if empezada:
                    return flujo.get_final_message()
        except Exception as e:
            if empezada:
                raise _a_medias(e) from e
            raise
        raise _Cortada("está vacía")

    m = _llamar(pedir, ("reasoning_effort",))
    uso = m.usage
    costes.actual.sumar(
        config.AI_MODEL,
        _numero(uso.input_tokens) + _numero(uso.cache_creation_input_tokens),
        _numero(uso.cache_read_input_tokens),
        _numero(uso.output_tokens),
    )
    if m.stop_reason == "refusal":
        raise ErrorExplicado("Anthropic se ha negado a escribir este artículo")
    if m.stop_reason == "max_tokens":
        raise _Cortada(f"no cabe en {tope} tokens, sube AI_MAX_TOKENS")
    if m.stop_reason != "end_turn":
        raise _Cortada(f"ha terminado con {m.stop_reason}")
    textos = [bloque.text for bloque in m.content if bloque.type == "text"]
    if not textos:
        raise _Cortada("está vacía")
    return textos[-1]
