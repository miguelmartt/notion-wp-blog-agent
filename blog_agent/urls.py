"""Comprobaciones de dominios, URLs e identificadores."""

import re
import unicodedata
from urllib.parse import urlparse


def _sin_www(host):
    host = (host or "").strip().lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _es_dominio(host, dominio):
    """host es `dominio` o un subdominio suyo (no vale «dominio.otra-cosa» ni «xdominio»)."""
    host, dominio = _sin_www(host), _sin_www(dominio)
    return bool(host and dominio) and (host == dominio or host.endswith("." + dominio))


def wp_url_valida(wp_url):
    """URL base del cliente: solo https://host[/ruta], sin credenciales, query ni fragmento."""
    try:
        partes = urlparse(wp_url or "")
        puerto = partes.port
    except ValueError:
        return False
    return (
        partes.scheme == "https"
        and bool(partes.hostname)
        and "@" not in partes.netloc
        and not partes.query
        and not partes.fragment
        and puerto in (None, 443)
    )


def misma_pagina(una, otra):
    """Las dos URLs llevan al mismo sitio (con o sin www, barra final, query o ancla)."""

    def clave(url):
        partes = urlparse(url or "")
        return _sin_www(partes.hostname), partes.path.rstrip("/")

    try:
        return clave(una) == clave(otra)
    except ValueError:
        return False


def slug_de(texto, tope=75):
    """«¿Cómo dormir MEJOR?» → «como-dormir-mejor», cortando por palabra."""
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")
    if len(slug) > tope:
        slug = slug[: tope + 1].rsplit("-", 1)[0][:tope]
    return slug


def id_notion(texto):
    """Id de una página o base de Notion a partir de su enlace. Si no lo reconoce, el texto tal cual."""
    texto = str(texto or "").strip()
    # Un artículo abierto desde la tabla lleva su id en ?p=; el de la ruta es el de la base.
    abierto = re.search(r"[?&]p=([0-9a-fA-F-]{32,36})", texto)
    candidato = abierto.group(1) if abierto else re.split(r"[?#]", texto)[0].rstrip("/")
    encontrado = re.search(r"[0-9a-fA-F]{32}$", candidato.replace("-", ""))
    return encontrado.group().lower() if encontrado else texto
