"""Flujo principal: un artículo de principio a fin y el bucle sobre los pendientes.

Cada artículo pasa por estas fases:

1. _preparar   leer Notion y comprobar cupo y acceso a WordPress, sin gastar nada
2. _redactar   investigar y escribir: es lo que se paga, y queda guardado en disco
3. _rematar    versión del editor, saneado, enlaces, llamada a la acción y longitud
4. _entregar   borrador en WordPress, o vista previa si DRY_RUN
5. _informar   Notion y Telegram

Lo que falla sin ser culpa del artículo (un servicio caído, la IA sin saldo) lo deja
en Pendiente para la siguiente ejecución. A partir de la fase 3 sigue desde lo
guardado, sin volver a pagar.
"""

import html
import re
from datetime import datetime
from urllib.parse import urlparse

from . import bloqueo, borradores, config, costes, ia, notion, serp, telegram, wordpress
from .errores import ErrorConfiguracion, ErrorExplicado
from .html_seguro import (
    contar_palabras,
    enlaces,
    href_permitido,
    resumen_saneado,
    sanear_borrador,
    sanear_html,
    texto_plano,
)
from .secretos import log
from .urls import misma_pagina, wp_url_valida

# Un enlace puesto en la CTA de Notion: llega como [texto](url).
_ENLACE_CTA = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


class _Apartar(Exception):
    """El artículo no se puede generar tal como está en Notion: le toca a una persona."""


def _preparar(datos, wp_creds):
    """Comprueba que se puede generar. Devuelve (cliente, auth). No gasta ni escribe nada."""
    if not datos["cliente_id"]:
        raise _Apartar("Falta enlazar el Cliente en Notion")
    if not datos["keyword"]:
        raise _Apartar("Falta Keyword en Notion")
    cliente = notion.notion_client_fields(datos["cliente_id"])
    url = cliente["wp_url"]
    if not wp_url_valida(url):
        raise _Apartar(f"La URL del cliente en Notion tiene que ser https://dominio, y es: {url or '(vacía)'}")
    auth = wordpress.wp_auth_for(url, wp_creds)
    if not auth:
        raise _Apartar(f"Faltan credenciales WordPress para {url} en wp_credentials.json")
    if cliente["cupo"] is not None:
        try:
            usados = notion.notion_count_usados_mes(datos["cliente_id"])
        except Exception as e:
            # Sin cupo comprobado no se gasta en Serper ni en IA.
            log.warning("No pude comprobar cupo (%s), no genero.", type(e).__name__)
            raise _Apartar(
                f"No se pudo comprobar el cupo mensual de {url}: no se ha generado nada. "
                "Vuelve a ponerlo en Pendiente para reintentar"
            ) from None
        log.info("Cupo %s: %s/%s", url, usados, cliente["cupo"])
        if usados >= cliente["cupo"]:
            raise _Apartar(f"Cupo mensual alcanzado ({usados}/{cliente['cupo']}) en {url}")
    wordpress.wp_comprobar_acceso(url, auth)
    return cliente, auth


def _leer_web(url, auth, keyword):
    """Lo que ayuda a escribir y enlazar. Nada es imprescindible: lo que falle, se queda vacío."""
    web = {}
    for clave, vacio, leer, args in (
        ("referencias", [], wordpress.wp_fetch_reference_posts, (url, auth)),
        ("relacionados", [], wordpress.wp_fetch_related, (url, keyword, auth)),
        ("categorias", {}, wordpress.wp_fetch_categories, (url, auth)),
        ("etiquetas", {}, wordpress.wp_fetch_tags, (url, auth)),
    ):
        try:
            web[clave] = leer(*args)
        except Exception as e:
            log.warning("Sigo sin %s de %s (%s).", clave, url, e if isinstance(e, ErrorExplicado) else type(e).__name__)
            web[clave] = vacio
    dominio = urlparse(url).hostname
    paginas = {p["url"]: p["titulo"] for p in web["relacionados"]}
    paginas.update({r["url"]: r["title"] for r in web["referencias"]})
    web["paginas"] = [
        {"url": enlace, "titulo": titulo} for enlace, titulo in paginas.items() if href_permitido(enlace, dominio)
    ]
    return web


def _llamada_a_la_accion(cliente):
    """Párrafo de cierre y a dónde lleva: la CTA del cliente en Notion, o una neutra."""
    home = cliente["wp_url"] + "/"
    texto = cliente.get("cta") or ""
    enlace = _ENLACE_CTA.search(texto)
    if enlace and href_permitido(enlace.group(2), urlparse(home).hostname):
        antes, (ancla, destino), despues = texto[: enlace.start()], enlace.groups(), texto[enlace.end():]
    elif texto:
        antes, ancla, destino, despues = "", texto, home, ""
    else:
        antes, ancla, destino, despues = "Si necesitas ayuda con esto, ", "habla con nosotros", home, "."
    antes, ancla, despues = (html.escape(_ENLACE_CTA.sub(r"\1", parte)) for parte in (antes, ancla, despues))
    return f'<p>{antes}<a href="{html.escape(destino)}">{ancla}</a>{despues}</p>', destino


def _redactar(datos, cliente, web):
    """Investigación y las dos pasadas de IA. Todo lo que cuesta dinero está aquí."""
    url, keyword, guia = cliente["wp_url"], datos["keyword"], cliente["guia_estilo"]
    encargo = {
        "home_url": url,
        "paginas": web["paginas"],
        "conversion": _llamada_a_la_accion(cliente)[1],
        "palabras": cliente.get("palabras"),
    }
    gasto = costes.empezar()
    try:
        log.info("Investigando SERP para: %s...", keyword)
        fuentes = serp.investigar_serp(keyword, datos["enfoque"], excluir=url)
        log.info("SERP: %s fuentes. Escribiendo con %s...", len(fuentes), config.AI_MODEL)
        draft = ia.generar_borrador(
            keyword, datos["enfoque"], guia, web["referencias"], fuentes,
            categorias=list(web["categorias"]), etiquetas=list(web["etiquetas"]), cta=cliente.get("cta"), **encargo,
        )
        try:
            revision = ia.revisar_borrador(draft, guia, keyword, **encargo)
        except Exception as e:
            # El artículo ya está escrito y pagado: se entrega sin corregir, y se dice.
            log.warning("La segunda pasada ha fallado: %s", _motivo(e), exc_info=_traza(e))
            revision = {"fallo": _motivo(e)}
    finally:
        costes.apuntar(url, datos["id"], gasto)
    return {
        "fecha": datetime.now().isoformat(timespec="minutes"),
        "draft": draft,
        "revision": revision,
        "fuentes": len(fuentes),
        "coste": str(gasto),
    }


def _version_buena(draft, revision, longitud, pegas):
    """El HTML del editor, o el del redactor si el editor ha fallado o ha devuelto un trozo."""
    if "fallo" in revision:
        pegas.append(f"el texto: está sin corregir, la segunda pasada ha fallado ({revision['fallo']})")
        return draft["html"]
    corregido = revision.get("html_corregido")
    if contar_palabras(corregido) < 0.6 * min(contar_palabras(draft["html"]), longitud.minimo):
        pegas.append("el texto: está sin corregir, el editor lo ha devuelto incompleto")
        return draft["html"]
    nota = texto_plano(revision.get("nota"), 300)
    if revision.get("ok") is not True:
        # Citado: es lo que opina la IA, no algo que haya comprobado el programa.
        pegas.append("el texto: el editor (la IA) no lo da por bueno" + (f" y dice: «{nota}»" if nota else ""))
    elif nota:
        log.info("Nota del editor: %s", nota)
    return corregido


def _rematar(trabajo, datos, cliente, web):
    """Deja el borrador listo para WordPress. Devuelve (borrador, palabras, pegas).

    `pegas` son los motivos por los que una persona tiene que mirarlo con más cuidado.
    """
    url = cliente["wp_url"]
    dominio, longitud, pegas = urlparse(url).hostname, ia.longitud(cliente.get("palabras")), []
    cuerpo = _version_buena(trabajo["draft"], trabajo["revision"], longitud, pegas)

    # El modelo ha leído webs de terceros: desde aquí se trabaja sobre el HTML ya saneado.
    borrador, informe = sanear_borrador({**trabajo["draft"], "html": cuerpo}, url)
    saneado = resumen_saneado(informe)
    if saneado:
        log.warning("Saneado del borrador: %s", saneado)
        pegas.append(f"el HTML, que se ha saneado ({saneado})")
    if not borrador["titulo"]:
        borrador["titulo"] = texto_plano(datos["articulo"] or datos["keyword"], 160)
        pegas.append("el título: la IA no ha puesto ninguno")

    cierre, destino = _llamada_a_la_accion(cliente)
    conocidas = [url, destino, *(p["url"] for p in web["paginas"])]
    dudosos = [e for e in dict.fromkeys(enlaces(borrador["html"])) if not any(misma_pagina(e, c) for c in conocidas)]
    rotos = wordpress.enlaces_rotos(dudosos[:10])
    if rotos:
        borrador["html"], _ = sanear_html(borrador["html"], dominio, quitar=rotos)
        pegas.append("los enlaces: he quitado los que iban a páginas que no existen: " + ", ".join(sorted(rotos)))

    puestos = enlaces(borrador["html"])
    if not any(misma_pagina(e, destino) for e in puestos):
        borrador["html"] += cierre
    relacionados = [
        r for r in web["relacionados"]
        if r["titulo"] and href_permitido(r["url"], dominio)
        and not r["url"].rstrip("/").endswith("/" + borrador["slug"])  # una versión anterior de este mismo artículo
        and not any(misma_pagina(e, r["url"]) for e in puestos)
    ][:2]
    if relacionados and "leer también" not in borrador["html"].lower():
        lista = "".join(
            f'<li><a href="{html.escape(r["url"])}">{html.escape(r["titulo"])}</a></li>' for r in relacionados
        )
        borrador["html"] += f"<h2>Leer también</h2><ul>{lista}</ul>"

    borrador, _ = sanear_borrador(borrador, url)
    palabras = contar_palabras(borrador["html"])
    log.info("Artículo final: ~%s palabras.", palabras)
    if not longitud.minimo <= palabras <= longitud.tope:
        pegas.append(f"la longitud: {palabras} palabras, y se pedían {longitud.minimo}-{longitud.maximo}")
    if config.SERPER_API_KEY and config.SERP_NUM_RESULTADOS and not trabajo["fuentes"]:
        pegas.append("los datos: está escrito sin investigar, no he podido leer ninguna página de Google")
    return borrador, palabras, pegas


def _clasificar(borrador, url, auth, web, apuntes):
    """Categoría, etiquetas y autor que ya existen en la web. Lo que no existe, no se crea."""
    categoria = texto_plano(borrador.get("categoria_sugerida"), 60)
    ids = {nombre.lower(): cat_id for nombre, cat_id in web["categorias"].items()}
    cat_id = ids.get(categoria.lower())
    if categoria and ids and not cat_id:
        apuntes.append(f"Sin categoría: «{categoria}» no existe en WP.")
    tag_ids, nuevas = wordpress.wp_resolve_tags(url, auth, borrador.get("tags"), web["etiquetas"])
    if nuevas:
        apuntes.append(
            "Tags sugeridas que no existen en WP (créalas a mano si encajan): " + ", ".join(nuevas) + "."
        )
    return cat_id, tag_ids, wordpress.wp_ensure_author(url, auth, wordpress.get_desired_author(url))


def _entregar(trabajo, borrador, datos, url, auth, web, apuntes):
    """Crea el borrador en WordPress y devuelve su enlace. Con DRY_RUN, None y una vista previa."""
    if config.DRY_RUN:
        ruta = borradores.vista_previa(datos["id"], borrador, [
            ("Web", url),
            ("URL", f"/{borrador['slug']}/"),
            ("Título SEO", f"{borrador['meta_titulo']} ({len(borrador['meta_titulo'])} caracteres)"),
            ("Descripción SEO", f"{borrador['meta_descripcion']} ({len(borrador['meta_descripcion'])} caracteres)"),
            ("Extracto", borrador["excerpt"]),
            ("Categoría", texto_plano(borrador.get("categoria_sugerida"), 60)),
            ("Etiquetas", ", ".join(texto_plano(t, 40) for t in borrador.get("tags") or [])),
        ])
        log.info("[DRY_RUN] Vista previa: %s", ruta)
        apuntes.append(
            f"Simulación: no hay nada en WordPress. Vista previa: {ruta}. Para subir este mismo texto, "
            "pon DRY_RUN=false y la fila en Pendiente."
        )
        return None

    cat_id, tag_ids, author_id = _clasificar(borrador, url, auth, web, apuntes)
    # Con slug apuntado, una subida anterior se cortó: puede que llegara a crearlo.
    entrega = trabajo.get("slug") and wordpress.wp_retomar_borrador(url, auth, trabajo["slug"], borrador)
    if not entrega:
        try:
            borrador["slug"] = wordpress.wp_unique_slug(url, borrador["slug"], auth)
        except ErrorExplicado as e:
            if e.temporal:
                raise
            log.warning("No pude comprobar el slug, lo resuelve WordPress: %s", e)
        trabajo["slug"] = borrador["slug"]
        borradores.guardar(datos["id"], trabajo)
        entrega = wordpress.wp_publish_draft(url, auth, borrador, cat_id, tag_ids, author_id)
    enlace, meta_ok = entrega
    if not meta_ok:
        apuntes.append(
            f"Meta Yoast no guardado, ponlo a mano. Título: {borrador['meta_titulo']} | "
            f"Descripción: {borrador['meta_descripcion']}"
        )
    return enlace


def _informar(page_id, final):
    """Lo apunta en Notion y avisa. Si Notion falla, que al menos se sepa dónde está el borrador."""
    enlace = final["enlace"]
    try:
        notion.notion_update_article(page_id, final["estado"], enlace, final["nota"])
    except Exception as e:
        if not enlace:
            raise
        raise ErrorExplicado(
            f"El borrador ya está en WordPress ({enlace}), pero no puedo apuntarlo en Notion. {_motivo(e)}",
            detiene=getattr(e, "detiene", False), temporal=True,
        ) from e
    if enlace:
        borradores.borrar(page_id)
    telegram.avisar_telegram(f"{final['estado']}: {final['titulo']}\n{enlace or final['web']}\n\n{final['nota']}")


def _terminar(trabajo, datos, cliente, auth, web):
    """De lo que ha escrito la IA al borrador en WordPress y el aviso."""
    url, apuntes = cliente["wp_url"], []
    borrador, palabras, pegas = _rematar(trabajo, datos, cliente, web)
    enlace = _entregar(trabajo, borrador, datos, url, auth, web, apuntes)
    resumen = [f"~{palabras} palabras", f"{trabajo['fuentes']} fuentes de Google", trabajo["coste"]]
    nota = [" | ".join(parte for parte in resumen if parte)]
    if pegas:
        nota += ["Revisa:", *(f"- {pega}" for pega in pegas)]
    final = {
        "estado": notion.REVISAR if pegas or not enlace else notion.GENERADO,
        "enlace": enlace,
        "nota": "\n".join(nota + apuntes),
        "titulo": borrador["titulo"],
        "web": url,
    }
    if enlace:
        borradores.guardar(datos["id"], {**trabajo, "final": final})
    _informar(datos["id"], final)


def procesar_articulo(article_raw, wp_creds, regenerar=False):
    """Genera un artículo y lo deja en WordPress como borrador. `regenerar` ignora lo guardado."""
    datos = notion.notion_article_fields(article_raw)
    entregado = None if regenerar else borradores.entregado(datos["id"])
    if entregado:  # se subió, pero no se pudo apuntar: generarlo otra vez dejaría dos
        log.info("%s ya está en WordPress: solo falta decirlo.", datos["id"])
        _informar(datos["id"], entregado)
        return
    try:
        cliente, auth = _preparar(datos, wp_creds)
    except _Apartar as e:
        log.warning("%s: %s", datos["id"], e)
        _a_revisar(article_raw, f"{e}.")
        return

    # "En curso" ANTES de gastar en Serper y en IA: si algo revienta a mitad,
    # el cron no lo vuelve a coger cada hora (borradores duplicados).
    notion.notion_update_article(datos["id"], notion.EN_CURSO)

    firma = borradores.firma(datos, cliente)
    trabajo = None if regenerar else borradores.recuperar(datos["id"], firma)
    guardado = trabajo is not None
    if guardado:
        log.info("Sigo con lo generado el %s: no se vuelve a pagar.", trabajo["fecha"])
    else:
        # Lo que haya es de otro encargo, o se ha pedido rehacerlo: que no vuelva si esto se corta.
        borradores.borrar(datos["id"])
    web = _leer_web(cliente["wp_url"], auth, datos["keyword"])
    if not guardado:
        trabajo = {**_redactar(datos, cliente, web), "firma": firma}
        guardado = borradores.guardar(datos["id"], trabajo)
    try:
        _terminar(trabajo, datos, cliente, auth, web)
    except ErrorExplicado as e:
        if e.temporal and not guardado:  # sin copia en disco, reintentarlo sería pagarlo otra vez
            raise ErrorExplicado(str(e)) from e
        raise


def _motivo(e):
    """Texto de un fallo que se puede enseñar. El de una excepción ajena puede llevar URLs con tokens."""
    return str(e) if isinstance(e, ErrorExplicado) else f"Error: {type(e).__name__}. Detalle en el log del servidor"


def _traza(e):
    """Lo que va detrás en el log: nada si el mensaje ya lo cuenta todo."""
    return None if isinstance(e, ErrorExplicado) and not e.__cause__ else e


def _marcar(fila, estado, nota=None):
    """Cambia la fila en Notion. False si no se ha podido: no es motivo para parar."""
    try:
        notion.notion_update_article(fila["id"], estado, nota=nota)
        return True
    except Exception as e:
        log.warning("No pude marcar %s en Notion: %s.", estado, _motivo(e))
        return False


def _a_revisar(fila, nota):
    # Si la fila no se deja marcar, volverá en cada ejecución: con un aviso al día basta.
    avisar = telegram.avisar_telegram if _marcar(fila, notion.REVISAR, nota) else telegram.avisar_una_vez
    avisar(f"{notion.REVISAR}: {notion.notion_titulo(fila)}\n\n{nota}")


def _apuntar_fallo(fila, e):
    """Deja el fallo en el log, en Notion y en Telegram."""
    motivo, temporal = _motivo(e), getattr(e, "temporal", False)
    log.error("Error en %s: %s", fila["id"], motivo, exc_info=_traza(e))
    # Una fila en Revisar solo llega aquí a mano (--articulo): el cron no tiene que cogerla.
    if temporal and notion.notion_estado(fila) != notion.REVISAR:
        nota = f"{motivo}. Lo intento otra vez en la próxima ejecución."
        _marcar(fila, notion.PENDIENTE, nota)
        telegram.avisar_una_vez(f"No he podido terminar un artículo. {nota}")
    elif temporal or getattr(e, "detiene", False):
        _a_revisar(fila, f"{motivo}. Para intentarlo otra vez, ponlo en Pendiente.")
    else:
        _a_revisar(fila, f"{motivo}.")


def _rescatar_atascados():
    """Filas que una ejecución dejó a medias: se apagó la máquina, la mató el sistema..."""
    for fila in notion.notion_get_atascados():
        if borradores.existe(fila["id"]):
            log.warning("%s se quedó a medias: lo retomo desde lo guardado.", fila["id"])
            _marcar(fila, notion.PENDIENTE)
            continue
        nota = (
            "La ejecución que lo estaba generando se cortó a mitad. Mira si dejó un borrador en WordPress "
            "y vuelve a ponerlo en Pendiente."
        )
        log.warning("%s se quedó a medias.", fila["id"])
        _a_revisar(fila, nota)


def comprobar_configuracion():
    """Credenciales de WordPress, si no falta nada. Si falta, ErrorConfiguracion con todo junto."""
    problemas = config.problemas()
    wp_creds = {}
    try:
        wp_creds = wordpress.load_wp_credentials()
    except ErrorConfiguracion as e:
        problemas.append(str(e))
    if problemas:
        raise ErrorConfiguracion("\n".join(problemas))
    return wp_creds


def procesar(articulo=None, limite=None, regenerar=False):
    """Genera los artículos pendientes, o solo `articulo`. Devuelve False si algo ha fallado."""
    wp_creds = comprobar_configuracion()
    if not bloqueo.acquire_lock():
        return True
    for aviso in config.avisos:
        log.warning(aviso)
    retirada = costes.aviso_retirada(config.AI_MODEL)
    if retirada:
        log.warning(retirada)
        telegram.avisar_una_vez(retirada, horas=24 * 7)
    borradores.limpiar()
    try:
        if articulo:
            pendientes = [notion.notion_get_articulo(articulo)]
        else:
            _rescatar_atascados()
            pendientes = notion.notion_get_pending_articles()
    except Exception as e:
        motivo = _motivo(e)
        log.error("No puedo leer los artículos: %s", motivo, exc_info=_traza(e))
        if not articulo:  # a mano ya se ve en pantalla
            telegram.avisar_una_vez(f"El agente no puede leer los artículos de Notion: {motivo}")
        return False
    if not pendientes:
        log.info("Sin artículos pendientes.")
    todo_bien, hechos = True, 0
    for article_raw in pendientes:
        if hechos == limite:
            break
        antes = costes.actual
        try:
            procesar_articulo(article_raw, wp_creds, regenerar)
        except Exception as e:
            todo_bien = False
            _apuntar_fallo(article_raw, e)
            if getattr(e, "detiene", False):
                log.error("No es cosa del artículo: dejo los demás para la próxima ejecución.")
                break
            if getattr(e, "temporal", False) and costes.actual is antes:
                continue  # no ha llegado a gastar: con --limite 1 y una web caída, los demás no se quedan esperando
        hechos += 1
    return todo_bien
