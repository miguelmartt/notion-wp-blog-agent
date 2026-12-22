"""WordPress: lectura de la web del cliente y alta del borrador."""

import html
import json
from urllib.parse import urlparse

import requests

from . import config
from .html_seguro import html_a_texto, sanear_borrador, texto_plano
from .secretos import log, registrar_secreto
from .urls import _es_dominio


def load_wp_credentials():
    with open(config.WP_CREDENTIALS_FILE) as f:
        creds = json.load(f)
    for val in creds.values():
        password = str(val.get("wp_app_password", ""))
        registrar_secreto(password)
        registrar_secreto(password.replace(" ", ""))
    return creds


def wp_auth_for(wp_url, creds):
    for key, val in creds.items():
        if key.rstrip("/") == wp_url:
            return (val["wp_user"], val["wp_app_password"])
    return None


def wp_fetch_reference_posts(wp_url, n=3):
    url = f"{wp_url}/wp-json/wp/v2/posts"
    params = {"per_page": n, "_fields": "title,content"}
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    posts = []
    for p in r.json():
        title = html_a_texto(p["title"]["rendered"])
        content_text = html_a_texto(p["content"]["rendered"], max_chars=3000)
        posts.append({"title": title, "text": content_text})
    return posts


def wp_fetch_categories(wp_url, auth):
    url = f"{wp_url}/wp-json/wp/v2/categories"
    r = requests.get(url, params={"per_page": 100}, auth=auth, timeout=30)
    r.raise_for_status()
    return {c["name"].lower(): c["id"] for c in r.json()}


def wp_slug_exists(wp_url, slug, auth):
    try:
        r = requests.get(
            f"{wp_url}/wp-json/wp/v2/posts",
            params={"slug": slug, "_fields": "id"},
            auth=auth,
            timeout=30,
        )
        r.raise_for_status()
        return len(r.json()) > 0
    except Exception as e:
        log.warning("No pude comprobar slug %s: %s", slug, e)
        return False


def wp_unique_slug(wp_url, slug_base, auth):
    slug = slug_base
    for i in range(2, 7):
        if not wp_slug_exists(wp_url, slug, auth):
            return slug
        slug = f"{slug_base}-{i}"
    return slug


def wp_fetch_related(wp_url, keyword, n=2):
    """Posts existentes para enlazado interno (búsqueda pública)."""
    try:
        q = " ".join(keyword.split()[:4])
        r = requests.get(
            f"{wp_url}/wp-json/wp/v2/posts",
            params={"search": q, "per_page": n, "_fields": "link,title"},
            timeout=30,
        )
        r.raise_for_status()
        out = []
        for p in r.json():
            titulo = html_a_texto(p.get("title", {}).get("rendered", ""))
            out.append({"titulo": titulo, "url": p.get("link", "")})
        return [x for x in out if x["url"]][:n]
    except Exception as e:
        log.warning("Sin relacionados (%s)", e)
        return []


def wp_resolve_tags(wp_url, auth, tags):
    """IDs de las tags sugeridas que YA existen en WordPress.

    No crea ninguna: las que no existen se devuelven aparte para la Nota de
    Notion y las crea (o no) una persona. Devuelve (ids, sugeridas_nuevas).
    """
    ids = []
    nuevas = []
    for name in (tags or [])[:5]:
        name = texto_plano(name, 40)
        if not name:
            continue
        try:
            r = requests.get(
                f"{wp_url}/wp-json/wp/v2/tags",
                params={"search": name, "per_page": 5},
                auth=auth,
                timeout=30,
            )
            r.raise_for_status()
            found = None
            for t in r.json():
                if html.unescape(t.get("name", "")).lower() == name.lower():
                    found = t
                    break
            if found:
                if found["id"] not in ids:
                    ids.append(found["id"])
            elif name not in nuevas:
                nuevas.append(name)
        except Exception as e:
            log.warning("No pude buscar la tag %s (%s)", name, type(e).__name__)
    return ids, nuevas


def wp_ensure_author(wp_url, auth, desired_name):
    """ID del usuario WP cuyo nombre coincide EXACTAMENTE. None si no hay uno solo."""
    if not desired_name:
        return None
    try:
        r = requests.get(
            f"{wp_url}/wp-json/wp/v2/users",
            params={"search": desired_name, "per_page": 10},
            auth=auth,
            timeout=30,
        )
        r.raise_for_status()
        exactos = [
            u for u in r.json() if html.unescape(u.get("name", "")).strip() == desired_name.strip()
        ]
        if len(exactos) == 1:
            return exactos[0]["id"]
        log.warning(
            "Autor %s: %s coincidencias exactas, dejo el autor por defecto.", desired_name, len(exactos)
        )
    except Exception as e:
        log.warning("No pude resolver autor %s (%s)", desired_name, type(e).__name__)
    return None


def wp_publish_draft(wp_url, auth, draft, category_id=None, tag_ids=None, author_id=None):
    """Publica borrador. Devuelve (edit_link, meta_ok). Reintenta sin autor/meta."""
    # procesar_articulo ya lo ha saneado; repetirlo (es idempotente) garantiza
    # que nada sin sanear llega a WordPress.
    draft, _ = sanear_borrador(draft, wp_url)
    if config.DRY_RUN:
        log.info("[DRY_RUN] no publico, simulo: %s", draft.get("titulo"))
        return f"{wp_url}/wp-admin/edit.php?post_status=draft&post_type=post", True
    url = f"{wp_url}/wp-json/wp/v2/posts"
    body = {
        "title": draft["titulo"],
        "content": draft["html"],
        "status": "draft",
        "slug": draft["slug"],
        "excerpt": draft.get("excerpt", ""),
        "meta": {
            "_yoast_wpseo_title": draft["meta_titulo"],
            "_yoast_wpseo_metadesc": draft["meta_descripcion"],
        },
    }
    if category_id:
        body["categories"] = [category_id]
    if tag_ids:
        body["tags"] = tag_ids
    if author_id:
        body["author"] = author_id
    r = requests.post(url, auth=auth, json=body, timeout=60)
    if r.status_code in (401, 403):
        log.warning("WP %s, reintento sin autor. Resp: %s", r.status_code, r.text[:500])
        body.pop("author", None)
        r = requests.post(url, auth=auth, json=body, timeout=60)
    if r.status_code in (400, 403) and "meta" in r.text.lower():
        log.warning("WP rechazó meta Yoast, reintento sin meta. Añadir filtro en functions.php.")
        body.pop("meta", None)
        r = requests.post(url, auth=auth, json=body, timeout=60)
    try:
        r.raise_for_status()
    except Exception:
        log.error("WP publish falló %s: %s", r.status_code, r.text[:1000])
        raise
    post = r.json()
    meta_ok = "meta" in body
    return f"{wp_url}/wp-admin/post.php?post={post['id']}&action=edit", meta_ok


def get_desired_author(wp_url):
    """Nombre de autor configurado para ese dominio, o None."""
    host = urlparse(wp_url).hostname
    for key, val in config.AUTHOR_MAP.items():
        clave = str(key).strip().lower().rstrip("/")
        if "://" in clave:
            clave = urlparse(clave).hostname or ""
        if _es_dominio(host, clave):
            return val
    return None
