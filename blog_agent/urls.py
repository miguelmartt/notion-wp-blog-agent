"""Comprobaciones de dominios y URLs."""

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
