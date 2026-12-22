"""Investigación SERP: Google vía Serper, más descarga y limpieza de cada página."""

import ipaddress
import re
import socket
import threading
import time
from urllib.parse import urljoin, urlparse

import requests

from . import config
from .html_seguro import html_a_texto
from .secretos import log

# Descarga de páginas de la SERP: contenido de terceros, no fiable.
DESCARGA_MAX_BYTES = 1_500_000
DESCARGA_PLAZO_S = 20
DESCARGA_MAX_REDIRECCIONES = 3
DESCARGA_USER_AGENT = "Mozilla/5.0 (compatible; research-fetcher/1.0)"


def serper_buscar_top(keyword, enfoque, n=None):
    """Top N resultados orgánicos. Devuelve [{titulo, url, snippet}]."""
    if not config.SERPER_API_KEY:
        log.warning("SERPER_API_KEY vacío: salto investigación SERP.")
        return []
    n = n or config.SERP_NUM_RESULTADOS
    q = f"{keyword} {enfoque}".strip() if enfoque else keyword
    try:
        r = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": config.SERPER_API_KEY, "Content-Type": "application/json"},
            json={"q": q, "gl": "es", "hl": "es", "num": n},
            timeout=30,
        )
        r.raise_for_status()
        organicos = r.json().get("organic", [])[:n]
        out = []
        for item in organicos:
            url = item.get("link", "")
            if not url:
                continue
            out.append({"titulo": item.get("title", ""), "url": url, "snippet": item.get("snippet", "")})
        return out
    except Exception as e:
        log.warning("Fallo Serper (%s), sigo sin SERP.", e)
        return []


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


def validar_url_publica(url):
    """Comprueba que una URL de terceros es https y que su host SOLO resuelve a IPs públicas.

    Riesgo residual (DNS rebinding): requests vuelve a resolver el nombre al
    conectar, así que un DNS malicioso con TTL 0 podría dar una IP pública aquí y
    una interna milisegundos después. La ventana es corta; para cerrarla del todo,
    bloquea en el firewall la salida del usuario del cron hacia redes internas y
    169.254.169.254 (ver docs/DEPLOY_VPS.md).
    """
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
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if not ip_publica(ip):
            raise URLNoPermitida(f"IP no pública ({ip})")


def _codificacion(respuesta, datos):
    """Charset de la cabecera o del <meta> (primeros 4 KB); utf-8 si no hay."""
    m = re.search(r"charset=[\"']?([\w.:-]{1,40})", respuesta.headers.get("Content-Type", ""), re.I)
    if m:
        return m.group(1)
    m = re.search(rb"<meta[^>]{0,200}charset=[\"']?([\w.:-]{1,40})", bytes(datos[:4096]), re.I)
    return m.group(1).decode("ascii") if m else "utf-8"


def _descargar_html(url, limite):
    """Descarga como mucho DESCARGA_MAX_BYTES, validando cada salto de redirección.

    Devuelve (bytes, codificacion). Lanza excepción si algo no cuadra.
    """
    actual = url
    with requests.Session() as sesion:
        sesion.trust_env = False  # sin proxies ni .netrc del entorno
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
    try:
        contenido = datos.decode(codificacion, errors="replace")
    except (LookupError, ValueError):
        contenido = datos.decode("utf-8", errors="replace")
    return html_a_texto(contenido, max_chars=max_chars)


def investigar_serp(keyword, enfoque, n=None):
    """Busca top Google y descarga contenido."""
    top = serper_buscar_top(keyword, enfoque, n=n)
    investigacion = []
    for item in top:
        texto = descargar_texto_url(item["url"])
        investigacion.append({**item, "texto": texto})
    return investigacion
