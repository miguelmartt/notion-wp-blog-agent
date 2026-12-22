"""Flujo principal: un artículo de principio a fin y el bucle sobre los pendientes."""

import html

from . import bloqueo, config, ia, notion, serp, telegram, wordpress
from .html_seguro import contar_palabras, resumen_saneado, sanear_borrador
from .secretos import log
from .urls import wp_url_valida


def procesar_articulo(article_raw, wp_creds):
    datos = notion.notion_article_fields(article_raw)

    if not datos["cliente_id"]:
        notion.notion_update_article(datos["id"], "Revisar")
        telegram.avisar_telegram(f"Artículo sin cliente enlazado: {datos['articulo'] or datos['keyword']}")
        return

    if not datos["keyword"]:
        notion.notion_update_article(datos["id"], "Revisar", nota="Falta Keyword en Notion")
        return

    cliente = notion.notion_client_fields(datos["cliente_id"])
    if not wp_url_valida(cliente["wp_url"]):
        notion.notion_update_article(
            datos["id"], "Revisar", nota="La URL del cliente en Notion tiene que ser https://dominio"
        )
        telegram.avisar_telegram(f"URL de cliente no válida (solo https): {cliente['wp_url']}")
        return

    auth = wordpress.wp_auth_for(cliente["wp_url"], wp_creds)
    if not auth:
        notion.notion_update_article(datos["id"], "Revisar")
        telegram.avisar_telegram(f"Faltan credenciales WordPress para {cliente['wp_url']}")
        return

    if cliente.get("cupo"):
        try:
            usados = notion.notion_count_usados_mes(datos["cliente_id"])
        except Exception as e:
            # Sin cupo comprobado no se gasta en Serper ni en OpenAI.
            log.warning("No pude comprobar cupo (%s), no genero.", type(e).__name__)
            notion.notion_update_article(
                datos["id"],
                "Revisar",
                nota="No se pudo comprobar el cupo mensual: no se ha generado nada. "
                "Vuelve a ponerlo en Pendiente para reintentar.",
            )
            telegram.avisar_telegram(f"{cliente['wp_url']}\nNo se pudo comprobar el cupo: {datos['keyword']}")
            return
        log.info("Cupo %s: %s/%s", cliente["wp_url"], usados, cliente["cupo"])
        if usados >= cliente["cupo"]:
            msg = f"Cupo mensual alcanzado ({usados}/{cliente['cupo']})"
            notion.notion_update_article(datos["id"], "Revisar", nota=msg)
            telegram.avisar_telegram(f"{cliente['wp_url']}\n{msg}: {datos['keyword']}")
            return

    # "En curso" ANTES de gastar en Serper/OpenAI: si algo revienta a mitad,
    # el cron no lo vuelve a coger cada hora (borradores duplicados).
    notion.notion_update_article(datos["id"], config.ESTADO_EN_CURSO)

    referencias = wordpress.wp_fetch_reference_posts(cliente["wp_url"])
    log.info("Investigando SERP para: %s...", datos["keyword"])
    investigacion = serp.investigar_serp(datos["keyword"], datos["enfoque"])
    log.info("SERP: %s fuentes.", len(investigacion))
    draft = ia.generar_borrador(
        datos["keyword"], datos["enfoque"], cliente["guia_estilo"],
        referencias, investigacion, home_url=cliente["wp_url"],
    )
    revision = ia.revisar_borrador(draft, cliente["guia_estilo"], datos["keyword"])
    draft["html"] = str(revision.get("html_corregido") or draft.get("html") or "")

    # El <h1> lo quita el saneado (antes de publicar), no una regex.
    home = cliente["wp_url"].rstrip("/") + "/"
    if home not in draft["html"]:
        draft["html"] += (
            f'<p>Si te reconoces en esto, <a href="{html.escape(home)}">pide ayuda con un plan serio en nuestro centro</a>.</p>'
        )

    try:
        relacionados = wordpress.wp_fetch_related(cliente["wp_url"], datos["keyword"])
        relacionados = [r for r in relacionados if draft.get("slug", "") not in r["url"]][:2]
        if relacionados:
            items = "".join(
                f'<li><a href="{html.escape(r["url"])}">{html.escape(r["titulo"])}</a></li>'
                for r in relacionados
            )
            draft["html"] += f"<h2>Leer también</h2><ul>{items}</ul>"
    except Exception as e:
        log.warning("Fallo enlaces internos: %s", e)

    try:
        draft["slug"] = wordpress.wp_unique_slug(cliente["wp_url"], draft.get("slug", "articulo"), auth)
    except Exception as e:
        log.warning("Fallo slug único: %s", e)

    categorias = wordpress.wp_fetch_categories(cliente["wp_url"], auth)
    cat_id = categorias.get(str(draft.get("categoria_sugerida", "")).lower())
    tag_ids, tags_nuevas = wordpress.wp_resolve_tags(cliente["wp_url"], auth, draft.get("tags"))
    author_id = wordpress.wp_ensure_author(cliente["wp_url"], auth, wordpress.get_desired_author(cliente["wp_url"]))

    # Saneado justo antes de publicar: el modelo ha leído webs de terceros.
    draft, informe = sanear_borrador(draft, cliente["wp_url"])
    saneado = resumen_saneado(informe)
    if saneado:
        log.warning("Saneado del borrador: %s", saneado)
    num_palabras = contar_palabras(draft["html"])
    log.info("Artículo final: ~%s palabras.", num_palabras)

    link, meta_ok = wordpress.wp_publish_draft(cliente["wp_url"], auth, draft, cat_id, tag_ids, author_id)

    texto_ok = revision.get("ok") and 1000 <= num_palabras <= 1400
    estado = "Generado" if texto_ok and not saneado else "Revisar"
    home_ok = home in draft["html"]
    h1_ok = "<h1" not in draft["html"].lower()
    nota = (
        f"[{num_palabras} palabras | {len(investigacion)} fuentes SERP | "
        f"H1 fuera:{'sí' if h1_ok else 'no'} | conv_home:{'sí' if home_ok else 'no'}]"
        f"{'' if meta_ok else ' Meta Yoast no guardado'}"
    )
    if saneado:
        nota += f" Saneado, revisa el HTML: {saneado}."
    if tags_nuevas:
        nota += " Tags sugeridas que no existen en WP (créalas a mano si encajan): " + ", ".join(tags_nuevas) + "."
    notion.notion_update_article(datos["id"], estado, link, nota.strip() or None)

    aviso = f"{cliente['wp_url']}\n{draft['titulo']}\n~{num_palabras} palabras\n{link}"
    if estado == "Revisar":
        aviso += f"\n\nRevisar: {nota}"
    telegram.avisar_telegram(aviso)


def main():
    if not bloqueo.acquire_lock():
        return
    wp_creds = wordpress.load_wp_credentials()
    pendientes = notion.notion_get_pending_articles()
    if not pendientes:
        log.info("Sin artículos pendientes.")
        return
    for article_raw in pendientes:
        page_id = article_raw["id"]
        try:
            procesar_articulo(article_raw, wp_creds)
        except Exception as e:
            # Ni Notion ni Telegram reciben str(e): puede llevar URLs con tokens.
            tipo = type(e).__name__
            log.exception("Error en %s (%s)", page_id, tipo)
            try:
                notion.notion_update_article(page_id, "Revisar", nota=f"Error: {tipo}. Detalle en el log del servidor.")
            except Exception as e2:
                log.warning("No pude marcar Revisar en Notion (%s).", type(e2).__name__)
            telegram.avisar_telegram(f"Error generando artículo ({tipo}). Detalle en el log del servidor.")
