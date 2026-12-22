"""WordPress: lectura de la web del cliente y alta del borrador."""

import html
import json
import time
from urllib.parse import urlparse

import requests

from . import config, red
from .errores import ErrorConfiguracion, ErrorExplicado
from .html_seguro import html_a_texto, sanear_borrador, texto_plano
from .secretos import log, registrar_secreto
from .urls import _es_dominio

META_YOAST = {"_yoast_wpseo_title": "meta_titulo", "_yoast_wpseo_metadesc": "meta_descripcion"}


def load_wp_credentials():
    """{"https://dominio": {"wp_user": ..., "wp_app_password": ...}}"""
    fichero = config.WP_CREDENTIALS_FILE
    try:
        with open(fichero, encoding="utf-8-sig") as f:
            creds = json.load(f)
    except FileNotFoundError:
        raise ErrorConfiguracion(f"No encuentro {fichero}: cópialo de wp_credentials.example.json") from None
    except OSError as e:
        raise ErrorConfiguracion(f"No puedo leer {fichero} ({type(e).__name__})") from None
    except ValueError:
        raise ErrorConfiguracion(f"{fichero} no es un JSON válido") from None
    if not (isinstance(creds, dict) and all(isinstance(val, dict) for val in creds.values())):
        raise ErrorConfiguracion(f"{fichero} no tiene la forma de wp_credentials.example.json")
    for val in creds.values():
        password = str(val.get("wp_app_password", ""))
        registrar_secreto(password)
        registrar_secreto(password.replace(" ", ""))
    return creds


def wp_auth_for(wp_url, creds):
    for web, val in creds.items():
        if web.strip().rstrip("/").lower() == wp_url.lower():
            usuario, clave = val.get("wp_user"), val.get("wp_app_password")
            return (usuario, clave) if usuario and clave else None
    return None


def _host(wp_url):
    return urlparse(wp_url).hostname


def _api(wp_url, ruta):
    return f"{wp_url}/wp-json/wp/v2/{ruta}"


def _leer(wp_url, ruta, auth=None, **params):
    """GET a la API REST. Lanza ErrorExplicado si no se puede leer."""
    r = red.pedir_o_explicar(
        _host(wp_url), "get", _api(wp_url, ruta), repetible=True, params=params, auth=auth, timeout=30
    )
    try:
        r.raise_for_status()
        return r.json()
    except (requests.HTTPError, ValueError):
        raise ErrorExplicado(f"{_host(wp_url)} responde {r.status_code} al leer {ruta}") from None


def wp_comprobar_acceso(wp_url, auth):
    """Comprueba, antes de gastar, que se podrá crear el borrador. Lanza ErrorExplicado.

    Ver los borradores exige el mismo permiso que crearlos (edit_posts). Sin seguir
    redirecciones: en un alta, el POST se perdería por el camino.
    """
    r = red.pedir_o_explicar(
        _host(wp_url), "get", _api(wp_url, "posts"), repetible=True, auth=auth, timeout=30,
        params={"status": "draft", "per_page": 1, "_fields": "id"}, allow_redirects=False,
    )
    codigo = r.status_code
    if codigo in (301, 302, 303, 307, 308):
        destino = r.headers.get("Location", "").split("/wp-json")[0] or "otra dirección"
        raise ErrorExplicado(f"{wp_url} redirige a {destino}: usa esa en Notion y en wp_credentials.json")
    try:
        datos = r.json()
    except ValueError:
        datos = None
    if codigo == 200 and isinstance(datos, list):
        return
    if codigo == 401:
        motivo = "no acepta el usuario o la contraseña de aplicación de wp_credentials.json"
    elif codigo == 400:
        # «status: draft» no permitido. El detalle dice si es que no nos ha reconocido.
        try:
            anonimo = datos["data"]["details"]["status"]["data"]["status"] == 401
        except (KeyError, TypeError):
            anonimo = False
        motivo = (
            "no recibe la contraseña: el servidor descarta la cabecera Authorization (docs/TROUBLESHOOTING.md)"
            if anonimo
            else "no deja crear entradas a ese usuario: dale el rol Autor o Colaborador"
        )
    elif codigo == 403:
        motivo = "bloquea la API REST (403): mira si es un plugin de seguridad o el cortafuegos"
    elif codigo in (200, 404):
        motivo = "no tiene la API REST de WordPress en /wp-json: revisa la dirección o el plugin que la quita"
    else:
        motivo = f"responde {codigo} a la API REST"
    raise ErrorExplicado(f"{wp_url} {motivo}")


def wp_fetch_reference_posts(wp_url, auth=None, n=3):
    """Últimas entradas publicadas: marcan el tono."""
    entradas = _leer(wp_url, "posts", auth, per_page=n, _fields="title,content,link")
    return [
        {
            "title": html_a_texto(p["title"]["rendered"]),
            "text": html_a_texto(p["content"]["rendered"], max_chars=3000),
            "url": p.get("link", ""),
        }
        for p in entradas
    ]


def wp_fetch_related(wp_url, keyword, auth=None, n=6):
    """Entradas publicadas que tocan el tema, para el enlazado interno."""
    busqueda = " ".join(keyword.split()[:4])
    entradas = _leer(wp_url, "posts", auth, search=busqueda, per_page=n, _fields="link,title")
    return [
        {"titulo": html_a_texto(p["title"]["rendered"]), "url": p["link"]} for p in entradas if p.get("link")
    ]


def _terminos(wp_url, auth, taxonomia, n):
    """{nombre: id} de las categorías o etiquetas más usadas."""
    terminos = _leer(
        wp_url, taxonomia, auth, per_page=n, orderby="count", order="desc", _fields="id,name"
    )
    return {html.unescape(t["name"]).strip(): t["id"] for t in terminos}


def wp_fetch_categories(wp_url, auth):
    return _terminos(wp_url, auth, "categories", 100)


def wp_fetch_tags(wp_url, auth):
    return _terminos(wp_url, auth, "tags", 50)


def wp_resolve_tags(wp_url, auth, tags, conocidas=None):
    """IDs de las tags sugeridas que YA existen en WordPress.

    No crea ninguna: las que no existen se devuelven aparte para la Nota de
    Notion y las crea (o no) una persona. Devuelve (ids, sugeridas_nuevas).
    """
    conocidas = {nombre.lower(): tag_id for nombre, tag_id in (conocidas or {}).items()}
    ids = []
    nuevas = []
    for name in (tags or [])[:5]:
        name = texto_plano(name, 40)
        if not name:
            continue
        tag_id = conocidas.get(name.lower())
        if tag_id is None:
            try:
                # WordPress guarda los nombres escapados: «I+D &amp; más».
                encontradas = _leer(wp_url, "tags", auth, search=html.escape(name, quote=False), per_page=20)
            except ErrorExplicado as e:
                log.warning("No pude buscar la tag %s: %s", name, e)
                continue
            iguales = [t["id"] for t in encontradas if html.unescape(t.get("name", "")).lower() == name.lower()]
            tag_id = iguales[0] if iguales else None
        if tag_id is None:
            if name not in nuevas:
                nuevas.append(name)
        elif tag_id not in ids:
            ids.append(tag_id)
    return ids, nuevas


def wp_ensure_author(wp_url, auth, desired_name):
    """ID del usuario WP cuyo nombre coincide EXACTAMENTE. None si no hay uno solo."""
    if not desired_name:
        return None
    try:
        usuarios = _leer(wp_url, "users", auth, search=desired_name, per_page=10)
    except ErrorExplicado as e:
        log.warning("No pude resolver autor %s: %s", desired_name, e)
        return None
    exactos = [u for u in usuarios if html.unescape(u.get("name", "")).strip() == desired_name.strip()]
    if len(exactos) == 1:
        return exactos[0]["id"]
    log.warning(
        "Autor %s: %s coincidencias exactas, dejo el autor por defecto.", desired_name, len(exactos)
    )
    return None


def wp_unique_slug(wp_url, slug_base, auth):
    """El slug, o el primero libre de slug-2, slug-3... Cuenta también los borradores."""
    candidatos = [slug_base] + [f"{slug_base}-{i}" for i in range(2, 21)]
    entradas = _leer(
        wp_url, "posts", auth, slug=",".join(candidatos), status="any", per_page=100, _fields="slug"
    )
    usados = {p["slug"] for p in entradas}
    return next((slug for slug in candidatos if slug not in usados), candidatos[-1])


def enlaces_rotos(urls):
    """Los que dan 404 o 410. Ante cualquier otra respuesta, el enlace se respeta."""
    rotos = set()
    for url in urls:
        try:
            r = red.pedir("head", url, repetible=False, timeout=10, allow_redirects=False)
        except requests.RequestException:
            continue
        if r.status_code in (404, 410):
            rotos.add(url)
    return rotos


def wp_buscar_borrador(wp_url, auth, slug, titulo):
    """La entrada con ese slug y ese título, si existe: la de una subida que se cortó.

    En cualquier estado: puede que alguien ya la haya programado o publicado.
    """
    entradas = _leer(wp_url, "posts", auth, slug=slug, status="any", context="edit", _fields="id,title,meta")
    return next((p for p in entradas if html.unescape(p["title"]["raw"]) == titulo), None)


def _post_entrada(wp_url, auth, cuerpo):
    """POST del borrador. None si no se sabe si ha llegado a crearse: 5xx, corte o
    un «creado» que no se entiende (avisos de PHP mezclados con el JSON)."""
    try:
        r = red.pedir(
            "post", _api(wp_url, "posts"), repetible=False, auth=auth, json=cuerpo, timeout=60,
            allow_redirects=False,
        )
    except red.CORTES as e:
        log.warning("%s: %s al crear el borrador.", _host(wp_url), type(e).__name__)
        return None
    if r.status_code in red.TEMPORALES or (r.status_code < 400 and not _id_de(r)):
        log.warning("%s: respuesta %s sin confirmar al crear el borrador.", _host(wp_url), r.status_code)
        return None
    return r


def _id_de(respuesta):
    try:
        return respuesta.json()["id"]
    except (ValueError, KeyError, TypeError):
        return None


def _crear_borrador(wp_url, auth, cuerpo):
    """Crea la entrada sin arriesgarse a dejar dos.

    Si no se sabe si ha llegado a crearse, la busca y no la vuelve a mandar: una web lenta
    puede estar terminándola todavía. La siguiente ejecución la buscará otra vez.
    """
    r = _post_entrada(wp_url, auth, cuerpo)
    if r is not None and r.status_code in (401, 403) and "author" in cuerpo:
        log.warning("%s no deja firmar con ese autor (%s): uso el de la cuenta.", _host(wp_url), r.status_code)
        cuerpo = {campo: valor for campo, valor in cuerpo.items() if campo != "author"}
        r = _post_entrada(wp_url, auth, cuerpo)
    if r is None:
        for espera in red.ESPERAS:
            time.sleep(espera)
            creado = wp_buscar_borrador(wp_url, auth, cuerpo["slug"], cuerpo["title"])
            if creado:
                return creado
        raise ErrorExplicado(f"{_host(wp_url)} no ha confirmado si ha creado el borrador", temporal=True)
    if r.status_code < 400:
        return r.json()
    log.error("WordPress rechaza el borrador (%s): %s", r.status_code, r.text[:1000])
    raise ErrorExplicado(f"{_host(wp_url)} rechaza el borrador ({r.status_code})", temporal=r.status_code == 429)


def _guardar_meta(wp_url, auth, post, draft):
    """Título y descripción de Yoast. True si la web los ha guardado.

    WordPress ignora sin avisar los campos que no están registrados en la API. Y si
    rechaza uno, la entrada ya está creada: por eso van aparte y se comprueban.
    """
    valores = {clave: draft[campo] for clave, campo in META_YOAST.items() if draft[campo]}
    registrados = post.get("meta")
    if not isinstance(registrados, dict) or any(clave not in registrados for clave in valores):
        return not valores
    try:
        r = red.pedir(
            "post", _api(wp_url, f"posts/{post['id']}"), repetible=True, auth=auth,
            json={"meta": valores}, timeout=60, allow_redirects=False,
        )
        r.raise_for_status()
        guardados = r.json()["meta"]
    except (requests.RequestException, ValueError, KeyError) as e:
        log.warning("%s no guarda los meta de Yoast (%s).", _host(wp_url), type(e).__name__)
        return False
    return all(guardados.get(clave) for clave in valores)


def wp_publish_draft(wp_url, auth, draft, category_id=None, tag_ids=None, author_id=None):
    """Crea el borrador (nunca publica). Devuelve (enlace_para_editarlo, meta_ok)."""
    # Ya viene saneado; repetirlo (es idempotente) garantiza que nada sin sanear
    # llega a WordPress.
    draft, _ = sanear_borrador(draft, wp_url)
    if config.DRY_RUN:
        log.info("[DRY_RUN] no creo nada en WordPress: %s", draft["titulo"])
        return None, True
    cuerpo = {
        "title": draft["titulo"],
        "content": draft["html"],
        "status": "draft",
        "slug": draft["slug"],
        "excerpt": draft["excerpt"],
    }
    if category_id:
        cuerpo["categories"] = [category_id]
    if tag_ids:
        cuerpo["tags"] = tag_ids
    if author_id:
        cuerpo["author"] = author_id
    return _rematar_alta(wp_url, auth, _crear_borrador(wp_url, auth, cuerpo), draft)


def wp_retomar_borrador(wp_url, auth, slug, draft):
    """Si una subida anterior se cortó sin respuesta pero llegó a crear el borrador, lo
    termina y devuelve lo mismo que wp_publish_draft. Si no, None."""
    post = wp_buscar_borrador(wp_url, auth, slug, draft["titulo"])
    return _rematar_alta(wp_url, auth, post, draft) if post else None


def _rematar_alta(wp_url, auth, post, draft):
    enlace = f"{wp_url}/wp-admin/post.php?post={post['id']}&action=edit"
    return enlace, _guardar_meta(wp_url, auth, post, draft)


def get_desired_author(wp_url):
    """Nombre de autor configurado para ese dominio, o None."""
    host = _host(wp_url)
    for key, val in config.AUTHOR_MAP.items():
        clave = str(key).strip().lower().rstrip("/")
        if "://" in clave:
            clave = urlparse(clave).hostname or ""
        if _es_dominio(host, clave):
            return val
    return None
