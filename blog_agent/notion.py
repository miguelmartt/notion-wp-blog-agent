"""Notion: cola de artículos, clientes y cupo."""

from datetime import datetime, timezone

import requests

from . import config
from .secretos import redactar_secretos

NOTION_HEADERS = {
    "Authorization": f"Bearer {config.NOTION_TOKEN}",
    "Notion-Version": config.NOTION_VERSION,
    "Content-Type": "application/json",
}


def notion_get_pending_articles():
    """Artículos con Estado = Pendiente."""
    url = f"https://api.notion.com/v1/databases/{config.ARTICULOS_DB_ID}/query"
    body = {"filter": {"property": "Estado", "select": {"equals": "Pendiente"}}}
    r = requests.post(url, headers=NOTION_HEADERS, json=body, timeout=30)
    r.raise_for_status()
    return r.json()["results"]


def notion_get_page(page_id):
    url = f"https://api.notion.com/v1/pages/{page_id}"
    r = requests.get(url, headers=NOTION_HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def notion_get_page_text(page_id):
    """Texto plano del contenido de una página (guía de estilo del cliente)."""
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    texts = []
    cursor = None
    while True:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        r = requests.get(url, headers=NOTION_HEADERS, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        for block in data["results"]:
            block_type = block["type"]
            rich_text = block.get(block_type, {}).get("rich_text", [])
            line = "".join(t.get("plain_text", "") for t in rich_text)
            if line:
                texts.append(line)
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return "\n".join(texts)


def notion_update_article(page_id, estado, enlace=None, nota=None):
    url = f"https://api.notion.com/v1/pages/{page_id}"
    properties = {"Estado": {"select": {"name": estado}}}
    if enlace:
        properties["Enlace al borrador"] = {"url": enlace}
    if nota is not None:
        properties["Nota"] = {"rich_text": [{"text": {"content": redactar_secretos(nota)[:2000]}}]}
    r = requests.patch(url, headers=NOTION_HEADERS, json={"properties": properties}, timeout=30)
    r.raise_for_status()


def notion_article_fields(article):
    props = article["properties"]

    def plain(prop):
        return "".join(t.get("plain_text", "") for t in props[prop].get("rich_text", []))

    def title(prop):
        return "".join(t.get("plain_text", "") for t in props[prop].get("title", []))

    cliente_rel = props["Cliente"]["relation"]
    cliente_id = cliente_rel[0]["id"] if cliente_rel else None
    return {
        "id": article["id"],
        "articulo": title("Artículo"),
        "keyword": plain("Keyword"),
        "enfoque": plain("Enfoque"),
        "cliente_id": cliente_id,
    }


def notion_client_fields(page_id):
    page = notion_get_page(page_id)
    props = page["properties"]
    titulo = "".join(t.get("plain_text", "") for t in props["Cliente"]["title"])
    cupo = props["Cupo/mes"]["number"]
    guia = notion_get_page_text(page_id)
    return {"wp_url": titulo.rstrip("/"), "cupo": cupo, "guia_estilo": guia}


def notion_count_usados_mes(cliente_page_id):
    """Artículos de ese cliente creados este mes con Estado != Pendiente."""
    primero_mes = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    primero_str = primero_mes.strftime("%Y-%m-%d")
    url = f"https://api.notion.com/v1/databases/{config.ARTICULOS_DB_ID}/query"
    usados = 0
    cursor = None
    while True:
        body = {
            "filter": {
                "and": [
                    {"property": "Cliente", "relation": {"contains": cliente_page_id}},
                    {"timestamp": "created_time", "created_time": {"on_or_after": primero_str}},
                ]
            },
            "page_size": 100,
        }
        if cursor:
            body["start_cursor"] = cursor
        r = requests.post(url, headers=NOTION_HEADERS, json=body, timeout=30)
        r.raise_for_status()
        data = r.json()
        for item in data.get("results", []):
            try:
                estado = item["properties"]["Estado"]["select"]["name"]
            except Exception:
                estado = ""
            if estado and estado != "Pendiente":
                usados += 1
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return usados
