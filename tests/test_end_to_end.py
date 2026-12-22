"""The whole program, from the command line to the draft, against an in-memory internet."""

import unittest
from unittest import mock

import requests
from _doubles import BODY, DRAFT, SITE, ProgramTestCase, text

from _env import OPENAI_KEY, TELEGRAM_TOKEN, ba


class ArticleTests(ProgramTestCase):
    def test_clean_article(self):
        self.assertEqual(self.run_program(), 0)
        self.assertEqual([status for _, status in self.net.history], ["En curso", "Generado"])
        (post,) = self.net.drafts()
        self.assertEqual(post["sent"]["status"], "draft")
        self.assertEqual(post["sent"]["title"], "Cómo dormir mejor")
        self.assertIn('<a href="https://client.example/">nuestro centro</a>', post["sent"]["content"])
        self.assertEqual(post["sent"]["tags"], [9])
        self.assertEqual(post["sent"]["categories"], [3])
        self.assertEqual(post["sent"]["author"], 5)  # exact match only, "Client Author Jr" ignored
        self.assertEqual(post["meta"]["_yoast_wpseo_title"], DRAFT["meta_titulo"])
        self.assertEqual(post["meta"]["_yoast_wpseo_metadesc"], DRAFT["meta_descripcion"])
        self.assertEqual(self.net.link(), f"{SITE}/wp-admin/post.php?post={post['id']}&action=edit")
        self.assertEqual(set(self.net.tags), {"Sueño"})  # never creates tags
        self.assertIn("insomnio", self.net.note())
        self.assertNotIn("saneado", self.net.note())
        self.assertNotIn("Revisa:", self.net.note())
        self.assertEqual(len(self.net.telegram), 1)
        self.assertEqual(self.saved(), {})  # nothing left behind once Notion has the link

    def test_h1_is_dropped_without_counting_as_an_incident(self):
        self.net.draft["html"] = "<h1>Repeated title</h1>" + BODY
        self.run_program()
        self.assertEqual(self.net.status(), "Generado")
        self.assertNotIn("Repeated title", self.net.drafts()[0]["sent"]["content"])

    def test_injected_article_is_sanitized_and_sent_to_revisar(self):
        self.net.draft.update(
            titulo='Dormir <img src=x onerror="alert(1)">mejor',
            excerpt="<script>alert(1)</script>Extracto",
            meta_descripcion='"><svg onload=alert(1)>',
            html=BODY
            + '<script>alert(1)</script><iframe src="https://evil.example"></iframe><img src=x onerror="fetch(`//evil.example`)">'
            + '<p><a href="https://evil.example/">aquí</a> <a href="javascript:alert(1)">y aquí</a></p>',
        )
        self.run_program()
        self.assertEqual([status for _, status in self.net.history], ["En curso", "Revisar"])
        (post,) = self.net.drafts()
        sent = post["sent"]
        for value in (sent["content"], sent["title"], sent["excerpt"], *post["meta"].values()):
            for needle in ("<script", "<iframe", "<img", "<svg", "evil.example", "javascript:"):
                self.assertNotIn(needle, value.lower())
        self.assertEqual(sent["title"], "Dormir mejor")
        self.assertEqual(sent["excerpt"], "Extracto")
        self.assertIn("aquí", sent["content"])
        self.assertIn("saneado", self.net.note())
        self.assertIn("script", self.net.note())
        self.assertIn("Revisar", self.net.telegram[0])
        for message in [*self.net.telegram, self.net.note(), self.log]:
            self.assertNotIn(TELEGRAM_TOKEN, message)
            self.assertNotIn(OPENAI_KEY, message)

    def test_en_curso_is_written_before_any_paid_call(self):
        self.run_program()
        kinds = [(method, url) for method, url, _ in self.net.calls]
        paid = [i for i, (method, url) in enumerate(kinds) if method == "AI" or "serper" in url]
        first_update = next(i for i, (method, _) in enumerate(kinds) if method == "PATCH")
        self.assertEqual(self.net.history[0], ("page-1", "En curso"))
        self.assertEqual(len(paid), 3)  # one search, writer and editor
        self.assertLess(first_update, min(paid))

    def test_the_row_untouched_for_longest_goes_first_and_the_limit_is_respected(self):
        self.net.add_row("old", created=50)  # a tie with page-1: Notion only gives the minute
        self.net.add_row("older", created=90)
        self.net.add_row("waiting", created=40, edited=40)
        self.run_program("--limite", "2")
        self.assertEqual([page for page, status in self.net.history if status == "En curso"], ["waiting", "older"])
        self.assertEqual([self.net.status(page) for page in ("page-1", "old")], ["Pendiente"] * 2)

    def test_one_article_by_link(self):
        page = "0123456789abcdef0123456789abcdef"
        self.net.add_row(page, status="Revisar")
        self.assertEqual(self.run_program("--articulo", f"https://www.notion.so/w/Dormir-{page}?pvs=4"), 0)
        self.assertEqual(self.net.status(page), "Generado")
        self.assertEqual(self.net.status("page-1"), "Pendiente")

    def test_an_article_that_already_has_a_draft_is_refused(self):
        self.net.add_row("done", status="Generado", link=f"{SITE}/wp-admin/post.php?post=5")
        self.assertEqual(self.run_program("--articulo", "done"), 1)
        self.assertIn("ya tiene borrador", self.log)
        self.assertEqual(self.net.history, [])

    def test_nothing_pending(self):
        self.net.rows["page-1"]["properties"]["Estado"]["select"] = {"name": "Generado"}
        self.assertEqual(self.run_program(), 0)
        self.assertIn("Sin artículos pendientes.", self.log)


class BeforeSpendingTests(ProgramTestCase):
    """Whatever would make the article useless is found before paying for it."""

    def assert_nothing_spent(self):
        self.assertEqual(self.net.ai_requests, [])
        self.assertEqual(self.net.count("POST", "serper"), 0)
        self.assertEqual(self.net.drafts(), [])

    def assert_set_aside(self, reason):
        self.run_program()
        self.assertEqual(self.net.history, [("page-1", "Revisar")])
        self.assertIn(reason, self.net.note())
        self.assertIn(reason, self.net.telegram[0])
        self.assert_nothing_spent()

    def test_missing_client(self):
        self.net.add_row(client=None)
        self.assert_set_aside("Falta enlazar el Cliente")

    def test_missing_keyword(self):
        self.net.add_row(keyword="")
        self.assert_set_aside("Falta Keyword")

    def test_client_url_must_be_https(self):
        self.net.clients["client-1"]["Cliente"]["title"][0]["plain_text"] = "http://client.example"
        self.assert_set_aside("tiene que ser https://")

    def test_missing_credentials(self):
        self.net.clients["client-1"]["Cliente"]["title"][0]["plain_text"] = "https://other-client.example"
        self.assert_set_aside("Faltan credenciales WordPress")

    def test_quota_reached(self):
        self.net.clients["client-1"]["Cupo/mes"]["number"] = 1
        self.net.add_row("done", status="Generado", link="https://client.example/x")
        self.assert_set_aside("Cupo mensual alcanzado (1/1)")

    def test_a_quota_of_zero_means_no_articles(self):
        self.net.clients["client-1"]["Cupo/mes"]["number"] = 0
        self.assert_set_aside("Cupo mensual alcanzado (0/0)")

    def test_rows_without_a_draft_do_not_use_up_the_quota(self):
        self.net.clients["client-1"]["Cupo/mes"]["number"] = 1
        self.net.add_row("failed", status="Revisar")
        self.net.add_row("last-month", status="Generado", link="https://client.example/x", created=24 * 40)
        self.run_program()
        self.assertEqual(self.net.status(), "Generado")

    def test_no_quota_means_no_limit(self):
        self.net.clients["client-1"]["Cupo/mes"]["number"] = None
        self.run_program()
        self.assertEqual(self.net.status(), "Generado")

    def test_quota_that_cannot_be_checked_stops_before_generating(self):
        with mock.patch.object(ba, "notion_count_usados_mes", side_effect=RuntimeError("notion down")):
            self.assert_set_aside("cupo")

    def test_a_revoked_password_is_found_before_paying(self):
        self.net.break_("GET", "/wp/v2/posts", *[401] * 9)
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.history, [("page-1", "Revisar")])
        self.assertIn("contraseña de aplicación", self.net.note())
        self.assert_nothing_spent()

    def test_a_bad_certificate_is_explained(self):
        self.net.break_("GET", "/wp/v2/posts", requests.exceptions.SSLError("[SSL: CERTIFICATE_VERIFY_FAILED]"))
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("El certificado https de client.example no es válido", self.net.note())
        self.assert_nothing_spent()

    def test_a_missing_column_stops_the_run_with_one_alert_a_day(self):
        for column in ("Nota", "Enlace al borrador"):  # they are not needed until the end
            with self.subTest(column=column):
                self.setUp()
                del self.net.rows["page-1"]["properties"][column]
                for _ in range(3):
                    self.assertEqual(self.run_program(), 1)
                (alert,) = self.net.telegram
                self.assertIn(f"Falta la propiedad «{column}»", alert)
                self.assert_nothing_spent()

    def test_a_site_that_is_down_leaves_the_article_in_the_queue(self):
        self.net.break_("GET", "/wp/v2/posts", *[503] * 9)
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status(), "Pendiente")
        self.assertIn("próxima ejecución", self.net.note())
        self.assert_nothing_spent()
        # Next run, still down: no second alert the same day. Then it comes back.
        self.net.break_("GET", "/wp/v2/posts", *[503] * 3)
        self.run_program()
        self.assertEqual(len(self.net.telegram), 1)
        self.net._failures.clear()
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Generado")


class QualityTests(ProgramTestCase):
    """What the person reviewing gets, and why an article is marked Revisar."""

    def content(self):
        return self.net.drafts()[0]["sent"]["content"]

    def test_model_gets_real_links_categories_tags_and_date(self):
        self.run_program()
        prompt = self.net.ai_requests[0]["messages"][1]["content"]
        for expected in (f"Higiene del sueño: {SITE}/higiene-del-sueno/", "Salud, Noticias & más", "Sueño",
                         ba.date.today().isoformat(), "Datos sobre dormir mejor", "RANGO 1000-1250"):
            self.assertIn(expected, prompt)

    def test_invented_internal_links_are_removed(self):
        self.net.draft["html"] = BODY + (
            f'<p>Lee <a href="{SITE}/no-existe/">esta guía</a> y <a href="{SITE}/higiene-del-sueno/">esta otra</a>.</p>'
        )
        self.run_program()
        self.assertNotIn("no-existe", self.content())
        self.assertIn("Lee esta guía y", self.content())
        self.assertIn(f'<a href="{SITE}/higiene-del-sueno/">esta otra</a>', self.content())
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("páginas que no existen", self.net.note())
        self.assertEqual(self.net.count("HEAD", "higiene"), 0)  # known pages are not checked again

    def test_a_link_to_an_inner_page_does_not_count_as_the_home_link(self):
        self.net.draft["html"] = "<p>" + "palabra " * 1100 + f'<a href="{SITE}/higiene-del-sueno/">guía</a></p>'
        self.run_program()
        self.assertIn(f'<p>Si necesitas ayuda con esto, <a href="{SITE}/">habla con nosotros</a>.</p>', self.content())

    def test_call_to_action_comes_from_the_client(self):
        self.net.draft["html"] = "<p>" + "palabra " * 1100 + "</p>"
        self.net.clients["client-1"]["CTA"] = {"type": "rich_text", "rich_text": [
            {"plain_text": "¿Lo vemos? ", "href": None}, {"plain_text": "Pide cita", "href": f"{SITE}/cita/"},
            {"plain_text": " <hoy>", "href": None},
        ]}
        self.run_program()
        self.assertIn(f'<p>¿Lo vemos? <a href="{SITE}/cita/">Pide cita</a> &lt;hoy&gt;</p>', self.content())
        self.assertIn(f"1 siempre a {SITE}/cita/ a modo conversión", self.net.ai_requests[0]["messages"][1]["content"])

    def test_related_posts_are_real_and_not_repeated(self):
        self.net.posts.append(self.net._post(2, "Dormir <b>bien</b>", "dormir-bien", "publish"))
        self.net.draft["html"] = BODY + f'<p><a href="{SITE}/higiene-del-sueno/">higiene</a></p>'
        self.run_program()
        self.assertIn(f'<h2>Leer también</h2><ul><li><a href="{SITE}/dormir-bien/">Dormir bien</a></li></ul>', self.content())
        self.assertEqual(self.content().count("higiene-del-sueno"), 1)

    def test_categories_with_entities_match(self):
        self.net.draft["categoria_sugerida"] = "noticias & más"
        self.run_program()
        self.assertEqual(self.net.drafts()[0]["sent"]["categories"], [4])

    def test_unknown_category_is_told(self):
        self.net.draft["categoria_sugerida"] = "Inventada"
        self.run_program()
        self.assertNotIn("categories", self.net.drafts()[0]["sent"])
        self.assertIn("«Inventada» no existe", self.net.note())
        self.assertEqual(self.net.status(), "Generado")

    def test_slug_avoids_published_posts_and_drafts(self):
        self.net.posts.append(self.net._post(2, "x", "dormir-mejor", "publish"))
        self.net.posts.append(self.net._post(3, "x", "dormir-mejor-2", "draft"))
        self.run_program()
        self.assertEqual(self.net.posts[-1]["slug"], "dormir-mejor-3")

    def test_missing_or_dirty_slug_is_built_from_the_title(self):
        for slug, expected in ((None, "como-dormir-mejor"), ("Dormir MÁS & Mejor/", "dormir-mas-mejor")):
            with self.subTest(slug=slug):
                self.setUp()
                self.net.draft["slug"] = slug
                self.run_program()
                self.assertEqual(self.net.drafts()[0]["slug"], expected)

    def test_length_is_checked_against_what_was_asked(self):
        self.net.clients["client-1"]["Palabras"] = {"type": "number", "number": 2300}
        self.run_program()
        self.assertIn("RANGO 2000-2500", self.net.ai_requests[0]["messages"][1]["content"])
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("se pedían 2000-2500", self.net.note())
        self.assertEqual(ba.longitud(-3), ba.longitud(None))

    def test_editor_reasons_reach_the_note(self):
        self.net.review = {"ok": False, "html_corregido": None, "nota": "Revisa la cifra del <b>segundo</b> párrafo"}
        self.run_program()
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("y dice: «Revisa la cifra del segundo párrafo»", self.net.note())

    def test_a_broken_editor_does_not_lose_the_paid_article(self):
        for review, reason in (
            ({"ok": True, "html_corregido": "<p>Solo un trozo del artículo</p>", "nota": ""}, "incompleto"),
            (['{"ok": true, "html_corr', '{"ok": tru'], "JSON no está completo"),
        ):
            with self.subTest(reason=reason):
                self.setUp()
                self.net.review = review
                self.assertEqual(self.run_program(), 0)
                self.assertIn("nuestro centro", self.content())
                self.assertEqual(self.net.status(), "Revisar")
                self.assertIn(reason, self.net.note())

    def test_unreadable_sources_are_not_counted(self):
        self.net.results = [
            {"title": "Own", "link": f"{SITE}/x"}, {"title": "Gone", "link": "https://gone.example/a"},
            {"title": "Empty", "link": "https://empty.example/a"}, {"title": "Good", "link": "https://news.example/a"},
        ]
        self.net.pages["https://empty.example/a"] = b"<p>Activa JavaScript</p>"
        self.run_program()
        self.assertIn("1 fuentes de Google", self.net.note())
        self.assertEqual(self.net.count("DOWNLOAD", SITE), 0)
        self.assertNotIn("Activa JavaScript", self.net.ai_requests[0]["messages"][1]["content"])

    def test_an_article_without_research_is_flagged(self):
        self.net.pages.clear()
        self.run_program()
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("sin investigar", self.net.note())

    def test_research_is_optional(self):
        for settings in ({"SERPER_API_KEY": ""}, {"SERP_NUM_RESULTADOS": 0}):
            with self.subTest(settings=settings):
                self.setUp()
                self.run_program(**settings)
                self.assertEqual(self.net.status(), "Generado")
                self.assertEqual(self.net.count("POST", "serper"), 0)

    def test_meta_that_the_site_ignores_goes_to_the_note(self):
        self.net.registered_meta = False
        self.run_program()
        self.assertIn("Meta Yoast no guardado", self.net.note())
        self.assertIn(DRAFT["meta_descripcion"], self.net.note())
        self.assertEqual(self.net.count("POST", "/wp/v2/posts/"), 0)

    def test_real_cost_is_in_the_note_and_the_history(self):
        self.run_program(AI_MODEL="gpt-5.4")
        # Two calls of 1000 tokens in and 500 out: 2 × (0.0025 + 0.0075) dollars.
        self.assertIn("0,020 $ (gpt-5.4)", self.net.note())
        self.assertIn("0,020 $", ba.resumen())
        self.assertIn(SITE, ba.resumen())

    def test_nested_guide_reaches_the_model(self):
        self.net.blocks["client-1"] = [
            {"id": "h", "type": "heading_2", "heading_2": text("Tono")},
            {"id": "t", "type": "toggle", "toggle": text("Detalles"), "has_children": True},
            {"id": "p", "type": "child_page", "child_page": {"title": "Otra"}, "has_children": True},
            {"id": "tabla", "type": "table", "table": {}, "has_children": True},
        ]
        self.net.blocks["t"] = [{"id": "l", "type": "bulleted_list_item", "bulleted_list_item": text("Frases cortas")}]
        self.net.blocks["p"] = [{"id": "x", "type": "paragraph", "paragraph": text("No es la guía")}]
        self.net.blocks["tabla"] = [
            {"id": "f", "type": "table_row", "table_row": {"cells": [[{"plain_text": "sí"}], [{"plain_text": "tuteo"}]]}}
        ]
        self.run_program()
        prompt = self.net.ai_requests[0]["messages"][1]["content"]
        self.assertIn("## Tono\nDetalles\n  - Frases cortas\nsí | tuteo\n", prompt)
        self.assertNotIn("No es la guía", prompt)

    def test_a_part_of_the_guide_that_is_not_shared_is_skipped(self):
        synced = {"id": "synced", "type": "synced_block", "synced_block": {}, "has_children": True}
        self.net.blocks["client-1"].append(synced)
        self.net.break_("GET", "/blocks/synced/", 404)
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Generado")
        self.assertIn("Sigo sin una parte de la guía de estilo", self.log)

    def test_the_angle_is_optional(self):
        for column in (None, {"type": "select", "select": {"name": "práctico"}}):  # 1.1 carried on without it
            with self.subTest(column=column):
                self.setUp()
                self.net.rows["page-1"]["properties"]["Enfoque"] = column
                self.assertEqual(self.run_program(), 0)
                self.assertEqual(self.net.status(), "Generado")
                self.assertIn("Escribo sin enfoque", self.log)


if __name__ == "__main__":
    unittest.main()
