"""Borradores en disco: lo que se ha pagado no se pierde, y en simulación se puede ver.

En DATA_DIR/borradores, con el id del artículo como nombre:

- .json   el trabajo de la IA. Se borra cuando Notion ya tiene el enlace al borrador;
          si algo falla antes, la siguiente ejecución sigue desde ahí sin volver a pagar.
- .html   vista previa, solo con DRY_RUN.
"""

import hashlib
import html
import json
import os
import re
import time

from . import config
from .secretos import log

DIAS_GUARDADOS = 90


def _ruta(page_id, extension):
    return os.path.join(config.DATA_DIR, "borradores", re.sub(r"[^\w-]", "", page_id) + extension)


def _escribir(ruta, contenido):
    """Escritura completa o ninguna, y solo legible por el usuario del agente."""
    os.makedirs(os.path.dirname(ruta), mode=0o700, exist_ok=True)
    temporal = ruta + ".tmp"
    fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fd, "w", encoding="utf-8") as f:
        f.write(contenido)
    os.replace(temporal, ruta)


def firma(datos, cliente):
    """Cambia si cambia el encargo: con otro enfoque u otra guía, lo guardado ya no vale."""
    encargo = [datos["keyword"], datos["enfoque"], cliente["wp_url"], cliente["guia_estilo"],
               cliente.get("cta"), cliente.get("palabras")]
    return hashlib.sha256(json.dumps(encargo, ensure_ascii=False).encode()).hexdigest()


def guardar(page_id, trabajo):
    """True si ha quedado en disco. Si no se puede, se sigue sin esa red."""
    try:
        _escribir(_ruta(page_id, ".json"), json.dumps(trabajo, ensure_ascii=False))
        return True
    except OSError as e:
        log.warning("No pude guardar el borrador en %s (%s).", config.DATA_DIR, type(e).__name__)
        return False


def _abrir(page_id):
    """Lo guardado de ese artículo; vacío si no hay o no se entiende."""
    try:
        with open(_ruta(page_id, ".json"), encoding="utf-8") as f:
            trabajo = json.load(f)
        return trabajo if isinstance(trabajo, dict) else {}
    except (OSError, ValueError):
        return {}


def recuperar(page_id, firma_actual):
    """El trabajo guardado de ese mismo encargo, o None."""
    trabajo = _abrir(page_id)
    return trabajo if trabajo.get("firma") == firma_actual else None


def entregado(page_id):
    """Lo que falta por apuntar en Notion si ese artículo ya está en WordPress, o None."""
    return _abrir(page_id).get("final")


def existe(page_id):
    return os.path.exists(_ruta(page_id, ".json"))


def borrar(page_id):
    for extension in (".json", ".html"):
        try:
            os.remove(_ruta(page_id, extension))
        except OSError:
            pass


def limpiar():
    """Quita lo que lleva meses sin tocarse: simulaciones viejas, artículos descartados."""
    carpeta = os.path.join(config.DATA_DIR, "borradores")
    limite = time.time() - DIAS_GUARDADOS * 86400
    try:
        for fichero in os.scandir(carpeta):
            if fichero.name.endswith((".json", ".html", ".tmp")) and fichero.stat().st_mtime < limite:
                os.remove(fichero.path)
    except OSError:
        pass


_PLANTILLA = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{titulo}</title>
<style>
:root {{ color-scheme: light dark; --texto: #1d2125; --tenue: #5b646d; --fondo: #fff; --panel: #f4f5f6; --linea: #d9dde1; --enlace: #0b57d0; }}
@media (prefers-color-scheme: dark) {{ :root {{ --texto: #e4e7ea; --tenue: #a0a9b2; --fondo: #17191c; --panel: #212428; --linea: #363b41; --enlace: #8ab4f8; }} }}
body {{ margin: 0; background: var(--fondo); color: var(--texto); font: 18px/1.65 Georgia, "Times New Roman", serif; }}
aside {{ background: var(--panel); border-bottom: 1px solid var(--linea); font: 14px/1.5 system-ui, sans-serif; }}
aside > div, main {{ max-width: 44rem; margin: 0 auto; padding: 1.5rem 1.25rem; }}
aside p {{ margin: 0 0 1rem; }}
dl {{ display: grid; grid-template-columns: max-content 1fr; gap: .35rem 1rem; margin: 0; }}
dt {{ color: var(--tenue); }}
dd {{ margin: 0; overflow-wrap: anywhere; }}
h1, h2, h3 {{ line-height: 1.25; text-wrap: balance; }}
h1 {{ font-size: 2.1rem; }} h2 {{ margin-top: 2.2rem; }}
a {{ color: var(--enlace); }}
</style>
</head>
<body>
<aside><div>
<p><strong>Vista previa.</strong> Así quedaría el borrador: todavía no se ha creado nada en WordPress.</p>
<dl>
{ficha}
</dl>
</div></aside>
<main>
<h1>{titulo}</h1>
{cuerpo}
</main>
</body>
</html>
"""


def vista_previa(page_id, borrador, ficha):
    """Página con el borrador tal como iría a WordPress. Devuelve su ruta.

    `borrador` viene saneado; `ficha` son pares (nombre, valor) en texto plano.
    """
    filas = "\n".join(
        f"<dt>{html.escape(nombre)}</dt><dd>{html.escape(str(valor))}</dd>" for nombre, valor in ficha if valor
    )
    ruta = _ruta(page_id, ".html")
    _escribir(ruta, _PLANTILLA.format(
        titulo=html.escape(borrador["titulo"]), ficha=filas, cuerpo=borrador["html"]
    ))
    return ruta
