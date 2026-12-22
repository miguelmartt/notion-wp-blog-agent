"""Notion: cola de artículos, clientes y cupo."""

from datetime import datetime, timedelta, timezone

from . import config, red
from .errores import ErrorExplicado
from .secretos import log, redactar_secretos
from .urls import id_notion

API = "https://api.notion.com/v1"

PENDIENTE = "Pendiente"
# El artículo ya se está generando: el cron no lo vuelve a coger.
EN_CURSO = "En curso"
GENERADO = "Generado"
REVISAR = "Revisar"

# Columnas de cada base y su tipo (docs/NOTION_SETUP.md).
COLUMNAS_ARTICULOS = {
    "Artículo": "title", "Keyword": "rich_text", "Enfoque": "rich_text", "Cliente": "relation",
    "Estado": "select", "Enlace al borrador": "url", "Nota": "rich_text",
}
COLUMNAS_CLIENTES = {"Cliente": "title", "Cupo/mes": "number"}
OPCIONALES_CLIENTES = {"CTA": "rich_text", "Palabras": "number"}

# Lo que hay que pintar delante para que la guía siga leyéndose como en Notion.
_MARCAS = {
    "heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "heading_4": "#### ",
    "bulleted_list_item": "- ", "numbered_list_item": "1. ", "to_do": "- ", "quote": "> ",
}
# Tienen contenido propio, pero son otra página: no forman parte de la guía.
_OTRA_PAGINA = frozenset({"child_page", "child_database"})
_MAX_NIVELES = 6


def _pedir(metodo, ruta, **opciones):
    """Llamada a la API. Todas se pueden repetir: o leen, o ponen un valor."""
    cabeceras = {
        "Authorization": f"Bearer {config.NOTION_TOKEN}",
        "Notion-Version": config.NOTION_VERSION,
        "Content-Type": "application/json",
    }
    r = red.pedir_o_explicar(
        "Notion", metodo, API + ruta, repetible=True, headers=cabeceras, timeout=30, **opciones
    )
    if r.status_code == 401:
        raise ErrorExplicado("Notion no acepta NOTION_TOKEN: revísalo en .env", detiene=True)
    if r.status_code == 403:
        raise ErrorExplicado(
            "La integración de Notion no tiene permiso para esto (¿es de solo lectura?)", detiene=True, temporal=True
        )
    if r.status_code == 404:
        raise ErrorExplicado("Notion no encuentra la página o la base: compártela con la integración")
    if r.status_code == 400:
        raise ErrorExplicado(f"Notion no acepta la petición: {_mensaje(r)}")
    r.raise_for_status()
    return r.json()


def _mensaje(respuesta):
    """El motivo que da Notion («Could not find property...»): no lleva datos sensibles."""
    try:
        return str(respuesta.json()["message"])[:300]
    except (ValueError, KeyError, TypeError):
        return "sin detalle"


def _consultar(filtro=None, orden=None, base=None):
    """Filas que cumplen el filtro, de todas las páginas. Sin `base`, la de artículos."""
    cuerpo = {"page_size": 100}
    if filtro:
        cuerpo["filter"] = filtro
    if orden:
        cuerpo["sorts"] = orden
    while True:
        datos = _pedir("post", f"/databases/{base or config.ARTICULOS_DB_ID}/query", json=dict(cuerpo))
        yield from datos.get("results", [])
        if not datos.get("has_more"):
            return
        cuerpo["start_cursor"] = datos["next_cursor"]


def _plano(rich_text):
    return "".join(t.get("plain_text", "") for t in rich_text or [])


def _con_enlaces(rich_text):
    """Texto plano, con los enlaces puestos en Notion como [texto](url)."""
    partes = []
    for t in rich_text or []:
        texto = t.get("plain_text", "")
        partes.append(f"[{texto}]({t['href']})" if t.get("href") and texto else texto)
    return "".join(partes)


def _valor(props, nombre, tipo, base):
    """Valor de una propiedad. Si falta o es de otro tipo les pasa a todas las filas: se para ahí."""
    if nombre not in props:
        motivo = f"Falta la propiedad «{nombre}» en la base {base} de Notion (docs/NOTION_SETUP.md)"
    elif tipo not in props[nombre]:
        motivo = f"La propiedad «{nombre}» de la base {base} de Notion tiene que ser de tipo {tipo}"
    else:
        return props[nombre][tipo]
    raise ErrorExplicado(motivo, detiene=True, temporal=True)


def notion_get_pending_articles():
    """Artículos con Estado = Pendiente: primero el que lleva más tiempo sin tocarse.

    Al fallar uno se cambia su fila, así que pasa al final y no atasca a los demás.
    """
    return list(
        _consultar(
            {"property": "Estado", "select": {"equals": PENDIENTE}},
            orden=[{"timestamp": t, "direction": "ascending"} for t in ("last_edited_time", "created_time")],
        )
    )


def notion_get_articulo(referencia):
    """Un artículo por su enlace o su id, si todavía no tiene borrador."""
    fila = notion_get_page(id_notion(referencia))
    props = fila.get("properties") or {}
    if "Keyword" not in props or "Estado" not in props:
        raise ErrorExplicado("Esa página de Notion no es una fila de la base de artículos")
    estado = notion_estado(fila)
    if estado not in (PENDIENTE, REVISAR) or (props.get("Enlace al borrador") or {}).get("url"):
        raise ErrorExplicado(
            f"Ese artículo ya tiene borrador o está en marcha (Estado: {estado or 'vacío'}). "
            "Para generarlo otra vez, bórrale el enlace y ponlo en Pendiente"
        )
    return fila


def notion_get_atascados(horas=2):
    """Filas que se quedaron En curso porque la ejecución que las cogió murió.

    Un artículo tarda minutos. El margen es por si hay otra máquina trabajando
    con la misma base: el lock solo ve las ejecuciones de esta.
    """
    limite = datetime.now(timezone.utc) - timedelta(hours=horas)
    try:
        return list(
            _consultar({
                "and": [
                    {"property": "Estado", "select": {"equals": EN_CURSO}},
                    {"timestamp": "last_edited_time",
                     "last_edited_time": {"before": limite.strftime("%Y-%m-%dT%H:%M:%SZ")}},
                ]
            })
        )
    except ErrorExplicado as e:
        if e.detiene or e.temporal:
            raise
        # Notion puede rechazar el filtro si la opción En curso no existe todavía.
        log.info("Sin comprobar artículos a medias: %s", e)
        return []


def notion_get_page(page_id):
    return _pedir("get", f"/pages/{page_id}")


def _lineas(bloque_id, sangria="", nivel=1):
    params = {"page_size": 100}
    while True:
        try:
            datos = _pedir("get", f"/blocks/{bloque_id}/children", params=dict(params))
        except ErrorExplicado as e:
            if nivel == 1 or e.detiene or e.temporal:
                raise
            # Un bloque sincronizado con una página que no está compartida, por ejemplo.
            log.warning("Sigo sin una parte de la guía de estilo: %s.", e)
            return
        for bloque in datos["results"]:
            tipo = bloque["type"]
            contenido = bloque.get(tipo) or {}
            if tipo == "table_row":
                texto = " | ".join(_plano(celda) for celda in contenido.get("cells", []))
            else:
                texto = _plano(contenido.get("rich_text"))
            if texto:
                yield sangria + _MARCAS.get(tipo, "") + texto
            if bloque.get("has_children") and tipo not in _OTRA_PAGINA and nivel < _MAX_NIVELES:
                yield from _lineas(bloque["id"], sangria + ("  " if texto else ""), nivel + 1)
        if not datos.get("has_more"):
            return
        params["start_cursor"] = datos["next_cursor"]


def notion_get_page_text(page_id):
    """Texto de una página (guía de estilo del cliente): también tablas, columnas,
    desplegables y listas anidadas, con títulos y listas marcados como en markdown."""
    return "\n".join(_lineas(page_id))


def notion_update_article(page_id, estado, enlace=None, nota=None):
    properties = {"Estado": {"select": {"name": estado}}}
    if enlace:
        properties["Enlace al borrador"] = {"url": enlace}
    if nota is not None:
        # Notion admite 2000 caracteres y cuenta cada emoji como dos.
        properties["Nota"] = {"rich_text": [{"text": {"content": redactar_secretos(nota)[:1900]}}]}
    _pedir("patch", f"/pages/{page_id}", json={"properties": properties})


def notion_article_fields(article):
    props = article["properties"]
    cliente_rel = _valor(props, "Cliente", "relation", "Artículos")
    for nombre in ("Enlace al borrador", "Nota"):  # se escriben al final: mejor saberlo antes de pagar
        _valor(props, nombre, COLUMNAS_ARTICULOS[nombre], "Artículos")
    enfoque = props.get("Enfoque") or {}
    if "rich_text" not in enfoque:
        log.warning("Escribo sin enfoque: la columna «Enfoque» falta o no es de tipo rich_text.")
    return {
        "id": article["id"],
        "articulo": _plano(_valor(props, "Artículo", "title", "Artículos")).strip(),
        "keyword": _plano(_valor(props, "Keyword", "rich_text", "Artículos")).strip(),
        "enfoque": _plano(enfoque.get("rich_text")).strip(),
        "cliente_id": cliente_rel[0]["id"] if cliente_rel else None,
    }


def notion_titulo(fila):
    """Cómo llamar a un artículo en un aviso, aunque a la fila le falten cosas."""
    props = fila.get("properties") or {}
    for nombre, tipo in (("Artículo", "title"), ("Keyword", "rich_text")):
        texto = _plano((props.get(nombre) or {}).get(tipo)).strip()
        if texto:
            return texto
    return "artículo sin título"


def notion_client_fields(page_id):
    props = notion_get_page(page_id)["properties"]
    return {
        "wp_url": _plano(_valor(props, "Cliente", "title", "Clientes")).strip().rstrip("/"),
        "cupo": _valor(props, "Cupo/mes", "number", "Clientes"),
        "guia_estilo": notion_get_page_text(page_id),
        # Columnas opcionales: si la base no las tiene, vale lo de serie.
        "cta": _con_enlaces((props.get("CTA") or {}).get("rich_text")).strip(),
        "palabras": (props.get("Palabras") or {}).get("number"),
    }


def notion_estado(fila):
    return (((fila.get("properties") or {}).get("Estado") or {}).get("select") or {}).get("name", "")


def _ocupa_cupo(fila):
    """Cuenta lo que tiene borrador o está en ello, no los intentos que no llegaron."""
    estado = notion_estado(fila)
    con_borrador = bool(((fila.get("properties") or {}).get("Enlace al borrador") or {}).get("url"))
    return estado not in ("", PENDIENTE) and (estado != REVISAR or con_borrador)


def notion_count_usados_mes(cliente_page_id):
    """Artículos de ese cliente creados este mes que ya han gastado cupo."""
    primero_mes = datetime.now(timezone.utc).strftime("%Y-%m-01")
    filas = _consultar({
        "and": [
            {"property": "Cliente", "relation": {"contains": cliente_page_id}},
            {"timestamp": "created_time", "created_time": {"on_or_after": primero_mes}},
        ]
    })
    return sum(_ocupa_cupo(fila) for fila in filas)


def notion_revisar_base(base, columnas, opcionales=None):
    """Lo que no cuadra en las columnas de una base. Devuelve (problemas, propiedades)."""
    props = _pedir("get", f"/databases/{base}")["properties"]
    problemas = [
        f"falta la columna «{nombre}» ({tipo})" for nombre, tipo in columnas.items() if nombre not in props
    ]
    problemas += [
        f"«{nombre}» es de tipo {props[nombre]['type']} y tiene que ser {tipo}"
        for nombre, tipo in {**columnas, **(opcionales or {})}.items()
        if nombre in props and props[nombre]["type"] != tipo
    ]
    return problemas, props


def notion_get_clientes(base):
    """Ids de todas las filas de la base de clientes."""
    return [fila["id"] for fila in _consultar(base=base)]
