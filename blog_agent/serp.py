"""Investigación SERP: Google vía Serper, más descarga y limpieza de cada página."""

import codecs
import ipaddress
import re
import socket
import threading
import time
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool

from . import config, red
from .errores import ErrorExplicado
from .html_seguro import html_a_texto
from .secretos import log
from .urls import _es_dominio

# Descarga de páginas de la SERP: contenido de terceros, no fiable.
DESCARGA_MAX_BYTES = 1_500_000
DESCARGA_PLAZO_S = 20
DESCARGA_MAX_REDIRECCIONES = 3
DESCARGA_USER_AGENT = "Mozilla/5.0 (compatible; research-fetcher/1.0)"
# Con menos texto que esto no es una fuente: página vacía, aviso de cookies, solo JavaScript...
MIN_CARACTERES_FUENTE = 300
# Las que usan las webs. Python trae otras, como punycode, que con una página grande no acaban nunca.
_CODIFICACIONES = re.compile(
    "utf-8|utf-16.*|ascii|iso8859-.*|cp125.|cp866|koi8-.|mac-roman|gb.*|big5|shift_jis|euc_..|iso2022_jp"
)


def _google(consulta, cuantos):
    r = red.pedir_o_explicar(
        "Serper", "post", "https://google.serper.dev/search", repetible=True, timeout=30,
        headers={"X-API-KEY": config.SERPER_API_KEY, "Content-Type": "application/json"},
        json={"q": consulta, "gl": config.SERP_PAIS, "hl": config.SERP_IDIOMA, "num": cuantos},
    )
    if r.status_code in (401, 403):
        raise ErrorExplicado("Serper no acepta SERPER_API_KEY")
    if r.status_code >= 400:
        raise ErrorExplicado(f"Serper responde {r.status_code} (¿quedan créditos?)")
    return r.json().get("organic", [])


def serper_buscar_top(keyword, enfoque, n=10):
    """Primeros resultados orgánicos. Devuelve [{titulo, url, snippet}]."""
    if not config.SERPER_API_KEY:
        log.warning("SERPER_API_KEY vacío: salto investigación SERP.")
        return []
    try:
        organicos = _google(f"{keyword} {enfoque or ''}".strip(), n)
        if not organicos and enfoque:  # un enfoque largo puede dejar la búsqueda sin resultados
            organicos = _google(keyword, n)
    except ErrorExplicado as e:
        log.warning("Sigo sin investigación en Google: %s.", e)
        return []
    except Exception as e:
        log.warning("Sigo sin investigación en Google (%s).", type(e).__name__)
        return []
    return [
        {"titulo": item.get("title", ""), "url": item["link"], "snippet": item.get("snippet", "")}
        for item in organicos[:n]
        if item.get("link")
    ]


class URLNoPermitida(Exception):
    """URL de la SERP que no se descarga (no https, host interno, redirección rara...)."""


def ip_publica(ip):
    """True solo si la IP es pública y enrutable (IPv4 e IPv6)."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.teredo is not None or ip.is_site_local:
            return False
        embebidas = [ip.ipv4_mapped, ip.sixtofour]
        if ip in ipaddress.IPv6Network("64:ff9b::/96"):  # NAT64
            embebidas.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        for v4 in embebidas:
            if v4 is not None and not ip_publica(v4):
                return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


class _ConexionPublica(HTTPSConnection):
    """Mira la IP a la que se ha conectado de verdad, antes de mandar un solo byte.

    validar_url_publica resuelve el nombre y requests lo vuelve a resolver al
    conectar: entre medias, un DNS malicioso podría cambiar una IP pública por una
    interna (DNS rebinding). Aquí ya no hay nombre que valga.
    """

    def _new_conn(self):
        conexion = super()._new_conn()
        try:
            exigir_ip_publica(conexion.getpeername()[0])
        except Exception:
            conexion.close()
            raise
        return conexion


class _PoolPublico(HTTPSConnectionPool):
    ConnectionCls = _ConexionPublica


class _AdaptadorPublico(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"https": _PoolPublico}


def exigir_ip_publica(texto):
    ip = ipaddress.ip_address(texto.split("%", 1)[0])
    if not ip_publica(ip):
        raise URLNoPermitida(f"IP no pública ({ip})")


def validar_url_publica(url):
    """Comprueba que una URL de terceros es https y que su host SOLO resuelve a IPs públicas."""
    partes = urlparse(url)
    if partes.scheme != "https":
        raise URLNoPermitida("solo https")
    if "@" in partes.netloc:
        raise URLNoPermitida("URL con credenciales")
    try:
        puerto = partes.port
    except ValueError:
        raise URLNoPermitida("puerto no válido") from None
    if puerto not in (None, 443):
        raise URLNoPermitida("puerto no permitido")
    if not partes.hostname:
        raise URLNoPermitida("sin host")
    try:
        infos = socket.getaddrinfo(partes.hostname, 443, type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        raise URLNoPermitida("el host no resuelve") from None
    if not infos:
        raise URLNoPermitida("el host no resuelve")
    for info in infos:
        exigir_ip_publica(info[4][0])


def _codificacion(respuesta, datos):
    """Charset de la cabecera o del <meta> (primeros 4 KB); utf-8 si no hay o no es de los normales."""
    m = re.search(r"charset=[\"']?([\w.:-]{1,40})", respuesta.headers.get("Content-Type", ""), re.I)
    if not m:
        m = re.search(r"<meta[^>]{0,200}charset=[\"']?([\w.:-]{1,40})", datos[:4096].decode("latin-1"), re.I)
    try:
        nombre = codecs.lookup(m.group(1)).name if m else ""
    except (LookupError, ValueError):
        nombre = ""
    return nombre if _CODIFICACIONES.fullmatch(nombre) else "utf-8"


def _descargar_html(url, limite):
    """Descarga como mucho DESCARGA_MAX_BYTES, validando cada salto de redirección.

    Devuelve (bytes, codificacion). Lanza excepción si algo no cuadra.
    """
    actual = url
    with requests.Session() as sesion:
        sesion.trust_env = False  # sin proxies ni .netrc del entorno
        sesion.mount("https://", _AdaptadorPublico())
        for _ in range(DESCARGA_MAX_REDIRECCIONES + 1):
            validar_url_publica(actual)
            r = sesion.get(
                actual,
                headers={"User-Agent": DESCARGA_USER_AGENT, "Accept": "text/html,*/*;q=0.5"},
                timeout=(5, 10),
                allow_redirects=False,
                stream=True,
            )
            try:
                if r.status_code in (301, 302, 303, 307, 308):
                    destino = r.headers.get("Location", "")
                    if not destino:
                        raise URLNoPermitida("redirección sin Location")
                    actual = urljoin(actual, destino)
                    continue
                r.raise_for_status()
                tipo = r.headers.get("Content-Type", "").lower()
                if tipo and "html" not in tipo and not tipo.startswith("text/"):
                    raise URLNoPermitida("no es HTML")
                datos = bytearray()
                for trozo in r.iter_content(chunk_size=16384):
                    datos += trozo
                    if len(datos) >= DESCARGA_MAX_BYTES:
                        del datos[DESCARGA_MAX_BYTES:]
                        break
                    if time.monotonic() > limite:
                        raise requests.Timeout("plazo total agotado")
                return bytes(datos), _codificacion(r, datos)
            finally:
                r.close()
    raise URLNoPermitida("demasiadas redirecciones")


def descargar_texto_url(url, max_chars=4000):
    """Descarga una página de la SERP y devuelve texto plano limpio.

    Es contenido de terceros: solo https hacia IPs públicas, redirecciones
    validadas salto a salto, tope de bytes y plazo total. El plazo lo vigila un
    hilo aparte porque un servidor que gotea bytes despacio puede bloquear una
    lectura mucho más que el timeout de socket.
    """
    resultado = {}
    limite = time.monotonic() + DESCARGA_PLAZO_S

    def _trabajo():
        try:
            resultado["datos"] = _descargar_html(url, limite)
        except Exception as e:
            resultado["error"] = e

    hilo = threading.Thread(target=_trabajo, name="descarga-serp", daemon=True)
    hilo.start()
    hilo.join(DESCARGA_PLAZO_S + 1)
    if hilo.is_alive():
        log.warning("No pude descargar %s (plazo de %ss agotado)", url, DESCARGA_PLAZO_S)
        return ""
    if "error" in resultado:
        e = resultado["error"]
        log.warning("No pude descargar %s (%s: %s)", url, type(e).__name__, str(e)[:200])
        return ""
    datos, codificacion = resultado["datos"]
    return html_a_texto(datos.decode(codificacion, errors="replace"), max_chars=max_chars)


def _host_de(url):
    try:
        return urlparse(url).hostname
    except ValueError:
        return None


def investigar_serp(keyword, enfoque, n=None, excluir=""):
    """Las `n` primeras páginas de Google que se dejan leer, con su texto.

    La web del propio cliente (`excluir`) no cuenta: el artículo no se investiga
    a sí mismo.
    """
    n = config.SERP_NUM_RESULTADOS if n is None else n
    if not n:
        return []
    propia = _host_de(excluir)
    fuentes = []
    for item in serper_buscar_top(keyword, enfoque, max(10, n)):
        if len(fuentes) == n:
            break
        if _es_dominio(_host_de(item["url"]), propia):
            continue
        texto = descargar_texto_url(item["url"])
        if len(texto) >= MIN_CARACTERES_FUENTE:
            fuentes.append({**item, "texto": texto})
        elif texto:
            log.info("Sin texto que aprovechar: %s", item["url"])
    return fuentes
