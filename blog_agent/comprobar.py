"""Orden `comprobar`: todo lo que se puede mirar sin gastar, escribir ni publicar nada."""

import os
import tempfile

import requests

from . import config, costes, notion, proveedores, red, wordpress
from .errores import ErrorConfiguracion, ErrorExplicado
from .urls import wp_url_valida

OK, AVISO, FALLA = "OK", "AVISO", "FALLA"


def _explicado(e):
    return str(e) if isinstance(e, ErrorExplicado) else f"error inesperado ({type(e).__name__})"


def _configuracion():
    for problema in config.problemas():
        yield FALLA, problema
    for aviso in config.avisos:
        yield AVISO, aviso
    if config.DRY_RUN:
        yield OK, "DRY_RUN activado: escribe los artículos, pero solo deja una vista previa"
    else:
        yield OK, "DRY_RUN=false: crea borradores de verdad en WordPress"
    try:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        with tempfile.TemporaryFile(dir=config.DATA_DIR):
            pass
        yield OK, f"Puedo escribir en {config.DATA_DIR}"
    except OSError as e:
        yield FALLA, f"No puedo escribir en {config.DATA_DIR} ({type(e).__name__}): revisa DATA_DIR"
    if os.name == "posix":
        for fichero in (os.path.join(config.BASE_DIR, ".env"), config.WP_CREDENTIALS_FILE):
            if os.path.exists(fichero) and os.stat(fichero).st_mode & 0o007:
                yield AVISO, f"{fichero} lo puede leer cualquier usuario de la máquina: chmod o-rwx {fichero}"


def _notion(clientes):
    """Columnas de las dos bases. Deja en `clientes` los ids de los clientes."""
    problemas, props = notion.notion_revisar_base(config.ARTICULOS_DB_ID, notion.COLUMNAS_ARTICULOS)
    for problema in problemas:
        yield FALLA, f"Base de artículos: {problema}"
    if not problemas:
        yield OK, f"Base de artículos: {len(notion.notion_get_pending_articles())} pendientes"
    base = ((props.get("Cliente") or {}).get("relation") or {}).get("database_id")
    if not base:
        return
    problemas, _ = notion.notion_revisar_base(base, notion.COLUMNAS_CLIENTES, notion.OPCIONALES_CLIENTES)
    for problema in problemas:
        yield FALLA, f"Base de clientes: {problema}"
    if not problemas:
        clientes += notion.notion_get_clientes(base)
        yield (OK if clientes else AVISO), f"Base de clientes: {len(clientes)}"


def _cliente(page_id, wp_creds):
    cliente = notion.notion_client_fields(page_id)
    url = cliente["wp_url"]
    if not wp_url_valida(url):
        yield FALLA, f"Cliente «{url or 'sin nombre'}»: el título tiene que ser su https://dominio"
        return
    auth = wordpress.wp_auth_for(url, wp_creds)
    if not auth:
        yield AVISO, f"{url}: sin credenciales de WordPress, sus artículos irán a Revisar"
        return
    wordpress.wp_comprobar_acceso(url, auth)
    guia = len(cliente["guia_estilo"].split())
    cupo = "sin límite" if cliente["cupo"] is None else f"cupo de {cliente['cupo']:g} al mes"
    yield OK, f"{url}: puede crear borradores, {cupo}, guía de {guia} palabras"
    if not guia:
        yield AVISO, f"{url}: la página del cliente en Notion está vacía, no hay guía de estilo que seguir"


def _ia():
    proveedores.comprobar_modelo()
    yield OK, f"{config.AI_NOMBRE}: {config.AI_MODEL} disponible"
    retirada = costes.aviso_retirada(config.AI_MODEL)
    if retirada:
        yield AVISO, retirada
    if not costes.precio(config.AI_MODEL):
        yield AVISO, f"No conozco el precio de {config.AI_MODEL}: contaré solo tokens (ver AI_PRECIO)"
    if config.AI_MAX_TOKENS < 8000:
        yield AVISO, (
            f"AI_MAX_TOKENS={config.AI_MAX_TOKENS} es poco para un modelo que razona: "
            "lo que no cabe se pide, y se paga, otra vez"
        )


def _telegram():
    api = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
    for metodo, falla in (
        ("getMe", "Telegram no acepta TELEGRAM_BOT_TOKEN"),
        ("getChat", "El bot no llega a TELEGRAM_CHAT_ID: escríbele primero o añádelo al grupo"),
    ):
        params = {"chat_id": config.TELEGRAM_CHAT_ID} if metodo == "getChat" else None
        try:
            r = red.pedir("get", f"{api}/{metodo}", repetible=True, params=params, timeout=15)
        except requests.RequestException as e:
            raise ErrorExplicado(f"Telegram no responde ({type(e).__name__})") from None
        if r.status_code != 200:
            yield FALLA, falla
            return
    yield OK, "Telegram: el bot puede avisar"


def ejecutar():
    """Una línea por comprobación. Devuelve True si no hay nada que arreglar."""
    todo_bien = True

    def apuntar(lineas):
        nonlocal todo_bien
        try:
            for estado, texto in lineas:
                todo_bien = todo_bien and estado != FALLA
                print(f"{estado:<6} {texto}", flush=True)
        except Exception as e:
            todo_bien = False
            print(f"{FALLA:<6} {_explicado(e)}", flush=True)

    apuntar(_configuracion())
    try:
        wp_creds = wordpress.load_wp_credentials()
        apuntar([(OK, f"{len(wp_creds)} webs en {config.WP_CREDENTIALS_FILE}")])
    except ErrorConfiguracion as e:
        wp_creds = {}
        apuntar([(FALLA, str(e))])
    if config.NOTION_TOKEN and config.ARTICULOS_DB_ID:
        clientes = []
        apuntar(_notion(clientes))
        for page_id in clientes:
            apuntar(_cliente(page_id, wp_creds))
    if config.AI_API_KEY:
        apuntar(_ia())
    if config.SERPER_API_KEY:
        apuntar([(OK, "Serper: hay clave (solo se puede probar gastando una búsqueda)")])
    else:
        apuntar([(AVISO, "Sin SERPER_API_KEY: los artículos se escriben sin investigar en Google")])
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        apuntar(_telegram())
    elif not (config.TELEGRAM_BOT_TOKEN or config.TELEGRAM_CHAT_ID):
        apuntar([(AVISO, "Sin Telegram: no llegarán avisos, mira Notion y el log")])
    print("\nTodo listo." if todo_bien else "\nHay cosas que arreglar: lo marcado como FALLA.")
    return todo_bien
