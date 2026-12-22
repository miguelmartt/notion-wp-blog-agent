"""Nothing paid is lost and nothing is created twice, wherever the run breaks."""

import json
import unittest
from pathlib import Path
from unittest import mock

import requests
from _doubles import NEVER_SENT, SITE, ProgramTestCase, Response

from _env import DATA_DIR, ba


class DryRunTests(ProgramTestCase):
    def test_dry_run_leaves_a_preview_and_touches_nothing_in_wordpress(self):
        self.net.draft.update(titulo="Dormir & soñar", excerpt="Paz & calma")
        self.assertEqual(self.run_program("--dry-run"), 0)
        self.assertEqual([m for m, url, _ in self.net.calls if SITE in url and m not in ("GET", "HEAD")], [])
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIsNone(self.net.link())
        self.assertIn("Simulación", self.net.note())
        (preview,) = (Path(DATA_DIR) / "borradores").glob("*.html")
        self.assertIn(str(preview), self.net.note())
        page = preview.read_text(encoding="utf-8")
        self.assertIn("<h1>Dormir &amp; soñar</h1>", page)
        self.assertIn("<dd>Paz &amp; calma</dd>", page)
        self.assertIn("nuestro centro", page)
        self.assertIn("default-src 'none'", page)

    def test_the_same_draft_is_uploaded_later_without_paying_again(self):
        self.run_program("--dry-run")
        self.assertEqual(len(self.net.ai_requests), 2)
        self.net.add_row()  # back to Pendiente
        self.run_program()
        self.assertEqual(len(self.net.ai_requests), 2)
        self.assertEqual(self.net.count("POST", "serper"), 1)
        self.assertEqual(self.net.status(), "Generado")
        self.assertEqual(len(self.net.drafts()), 1)
        self.assertEqual(self.saved(), {})

    def test_regenerar_or_a_different_assignment_write_it_again(self):
        self.run_program("--dry-run")
        self.net.add_row()
        self.run_program("--dry-run", "--regenerar")
        self.assertEqual(len(self.net.ai_requests), 4)
        self.net.add_row(keyword="dormir bien")
        self.run_program("--dry-run")
        self.assertEqual(len(self.net.ai_requests), 6)

    def test_regenerar_is_remembered_if_the_ai_fails(self):
        self.run_program("--dry-run")
        draft, self.net.draft = self.net.draft, ba.ErrorExplicado("x", detiene=True, temporal=True)
        self.net.add_row()
        self.run_program("--regenerar")
        self.net.draft = {**draft, "titulo": "Nuevo"}
        self.run_program()
        self.assertEqual(self.net.drafts()[0]["sent"]["title"], "Nuevo")

    def test_an_older_draft_on_disk_does_not_pass_for_the_work_of_a_dead_run(self):
        self.run_program("--dry-run")
        self.net.add_row(keyword="otra cosa")
        with mock.patch.object(ba, "generar_borrador", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_program()
        self.net.rows["page-1"]["last_edited_time"] = self.net._stamp(3)
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Revisar")  # it would be paid for again every two hours

    def test_a_simulated_article_does_not_use_up_the_quota(self):
        self.net.clients["client-1"]["Cupo/mes"]["number"] = 1
        self.run_program("--dry-run")
        self.net.add_row("page-2")
        self.run_program("--articulo", "page-2")
        self.assertEqual(self.net.status("page-2"), "Generado")


class UploadTests(ProgramTestCase):
    def test_wordpress_down_at_upload_keeps_the_paid_draft_for_the_next_run(self):
        self.net.break_("POST", "/wp/v2/posts", 503)
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status(), "Pendiente")
        self.assertEqual(self.saved(), {".json": 1})
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(len(self.net.ai_requests), 2)  # paid once
        self.assertEqual(len(self.net.drafts()), 1)
        self.assertEqual(self.net.status(), "Generado")

    def test_a_slow_wordpress_never_gets_the_draft_twice(self):
        self.net.break_("POST", "/wp/v2/posts", requests.ReadTimeout("60 s"))
        self.assertEqual(self.run_program(), 1)
        (sent,) = [body for method, url, body in self.net.calls if method == "POST" and url.endswith("/wp/v2/posts")]
        self.net._write("posts", sent)  # WordPress finishes once nobody is waiting
        self.net.posts[-1]["status"] = "publish"  # and somebody publishes it
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(len(self.net.posts), 2)
        self.assertEqual(self.net.status(), "Generado")

    def test_a_draft_created_without_confirmation_is_found_instead_of_repeated(self):
        self.net.break_("POST", "/wp/v2/posts", "created, then cut")
        self.assertEqual(self.run_program(), 0)
        (post,) = self.net.drafts()
        self.assertIn(f"post={post['id']}", self.net.link())
        self.assertEqual(post["meta"]["_yoast_wpseo_title"], self.net.draft["meta_titulo"])

    def test_created_but_wordpress_died_right_after_is_found_in_the_next_run(self):
        self.net.break_("POST", "/wp/v2/posts", "created, then cut")
        with mock.patch.object(ba, "wp_buscar_borrador", side_effect=ba.ErrorExplicado("down", temporal=True)):
            self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status(), "Pendiente")
        self.assertEqual(self.run_program(), 0)
        (post,) = self.net.drafts()
        self.assertEqual(post["meta"]["_yoast_wpseo_title"], self.net.draft["meta_titulo"])
        self.assertEqual(len(self.net.ai_requests), 2)

    def test_a_created_answer_mixed_with_php_warnings_is_not_repeated(self):
        real = self.net._write

        def noisy(route, data):
            response = real(route, data)
            response._data = None if route == "posts" else response._data
            return response

        self.net._write = noisy
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(len(self.net.drafts()), 1)

    def test_rejected_yoast_meta_does_not_create_a_second_draft(self):
        # WordPress inserts the post before looking at meta: retrying the creation duplicates it.
        self.net.break_("POST", "/wp/v2/posts/", Response(403, {"code": "rest_cannot_update"}))
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(len(self.net.drafts()), 1)
        self.assertIn("Meta Yoast no guardado", self.net.note())

    def test_an_author_that_is_not_allowed_falls_back_to_the_account(self):
        self.net.break_("POST", "/wp/v2/posts", Response(403, {"code": "rest_cannot_edit_others"}))
        self.assertEqual(self.run_program(), 0)
        (post,) = self.net.drafts()
        self.assertNotIn("author", post["sent"])

    def test_a_rejected_draft_is_explained_and_kept(self):
        self.net.break_("POST", "/wp/v2/posts", *[Response(400, {"code": "rest_invalid_param"})] * 2)
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("rechaza el borrador (400)", self.net.note())
        self.assertEqual(self.saved(), {".json": 1})

    def test_without_a_copy_on_disk_a_failed_upload_is_not_retried_alone(self):
        # Going back to Pendiente would mean paying for the article again every hour.
        self.net.break_("POST", "/wp/v2/posts", 503, 503)
        with mock.patch.object(ba, "guardar", return_value=False):
            self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status(), "Revisar")


class NotionTests(ProgramTestCase):
    def test_notion_down_after_the_upload(self):
        # En curso is written; everything after the upload fails, the error path included.
        down = [requests.ReadTimeout("x")] * 8
        self.net.break_("PATCH", "/pages/page-1", Response(200, {}), *down)
        self.net.rows["page-1"]["properties"]["Estado"]["select"]["name"] = "Pendiente"
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(len(self.net.drafts()), 1)
        # Two hours later the row is still En curso and Notion is back.
        self.net.add_row(status="En curso", edited=3)
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Generado")
        self.assertIn(f"post={self.net.drafts()[0]['id']}", self.net.link())
        self.assertEqual(len(self.net.drafts()), 1)
        self.assertEqual(len(self.net.ai_requests), 2)
        self.assertEqual(self.saved(), {})

    def test_a_draft_already_in_wordpress_is_reported_even_if_everything_else_has_changed(self):
        self.net.break_("PATCH", "/pages/page-1", Response(200, {}), *[503] * 4)
        self.assertEqual(self.run_program(), 1)
        self.assertIn(f"post={self.net.drafts()[0]['id']}", self.net.note())  # at least, where it is
        self.net.add_row(keyword="otra cosa")
        self.net.clients["client-1"]["Cupo/mes"]["number"] = 0
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Generado")
        self.assertEqual(len(self.net.drafts()), 1)

    def test_a_row_left_half_way_without_a_copy_goes_to_revisar(self):
        self.net.add_row(status="En curso", edited=3)
        self.net.add_row("recent", status="En curso", edited=1)
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("se cortó a mitad", self.net.note())
        self.assertEqual(self.net.status("recent"), "En curso")
        self.assertEqual(len(self.net.telegram), 1)

    def test_a_row_that_cannot_be_written_warns_once_a_day(self):
        for quota in (10, 0):  # one is going to be generated and the other one set aside
            with self.subTest(quota=quota):
                self.setUp()
                self.net.clients["client-1"]["Cupo/mes"]["number"] = quota
                self.net.break_("PATCH", "/pages/", *[Response(403, {})] * 99)
                for _ in range(3):
                    self.run_program()
                self.assertEqual(len(self.net.telegram), 1)
                self.assertEqual(self.net.ai_requests, [])

    def test_a_blip_reading_the_queue_is_retried(self):
        self.net.break_("POST", "/databases/", 502, requests.ConnectionError("reset"))
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status(), "Generado")

    def test_notion_down_warns_once_a_day_and_fails(self):
        for _ in range(3):
            self.net.break_("POST", "/databases/", *[500] * 4)
            self.assertEqual(self.run_program(), 1)
        self.assertEqual(len(self.net.telegram), 1)
        self.assertIn("Notion", self.net.telegram[0])

    def test_revoked_token(self):
        self.net.break_("POST", "/databases/", *[401] * 4)
        self.assertEqual(self.run_program(), 1)
        self.assertIn("NOTION_TOKEN", self.net.telegram[0])


class QueueTests(ProgramTestCase):
    """An article that keeps failing does not keep the others waiting."""

    def test_the_one_that_has_just_failed_goes_last(self):
        self.net.add_row(edited=1)
        self.net.add_row("cursed", keyword="cursed", edited=5)
        real = self.net.ai

        def ai(**request):
            if "cursed" in str(request["messages"]):
                raise ba.ErrorExplicado("x", detiene=True, temporal=True)
            return real(**request)

        with mock.patch.object(self.net, "ai", ai):
            self.run_program()
            self.assertEqual(self.net.status(), "Pendiente")
            self.run_program()
        self.assertEqual([self.net.status(p) for p in ("page-1", "cursed")], ["Generado", "Pendiente"])

    def test_the_limit_counts_what_is_paid_and_not_every_attempt(self):
        self.net.add_row("first", edited=5)
        self.net.add_row("third", created=-1)
        self.net.break_("GET", "/wp/v2/posts", *[503] * 4)  # down only for the first one
        self.assertEqual(self.run_program("--limite", "1"), 1)
        statuses = [self.net.status(p) for p in ("first", "page-1", "third")]
        self.assertEqual(statuses, ["Pendiente", "Generado", "Pendiente"])
        self.net.break_("POST", "/wp/v2/posts", 503)
        self.run_program("--limite", "1")
        self.assertEqual(len(self.net.ai_requests), 4)  # paid, although it could not be uploaded

    def test_trying_by_hand_a_row_set_aside_does_not_put_it_in_the_queue(self):
        self.net.add_row(status="Revisar")
        self.net.draft = ba.ErrorExplicado("OpenAI está fallando ahora (503)", detiene=True, temporal=True)
        self.assertEqual(self.run_program("--articulo", "page-1"), 1)
        self.assertEqual(self.net.status(), "Revisar")
        self.assertIn("ponlo en Pendiente", self.net.note())


class AiFailureTests(ProgramTestCase):
    def setUp(self):
        super().setUp()
        self.net.add_row("page-2", created=-1)

    def test_a_problem_with_the_account_keeps_the_queue_and_warns_once(self):
        draft, self.net.draft = self.net.draft, ba.ErrorExplicado("No queda saldo en OpenAI", detiene=True, temporal=True)
        for _ in range(3):  # three hourly runs without credit
            self.assertEqual(self.run_program(), 1)
        self.assertEqual({p for p, _ in self.net.history}, {"page-1"})  # stops at the first one
        self.assertEqual([self.net.status(p) for p in ("page-1", "page-2")], ["Pendiente"] * 2)
        self.assertIn("No queda saldo", self.net.note("page-1"))
        self.assertEqual(len(self.net.telegram), 1)
        self.net.draft = draft
        self.assertEqual(self.run_program(), 0)
        self.assertEqual([self.net.status(p) for p in ("page-1", "page-2")], ["Generado"] * 2)

    def test_a_problem_with_one_article_does_not_stop_the_rest(self):
        self.net.draft = [ba.ErrorExplicado("bloqueado"), dict(self.net.draft)]
        self.assertEqual(self.run_program(), 1)
        self.assertEqual(self.net.status("page-1"), "Revisar")
        self.assertEqual(self.net.telegram[0], "Revisar: Dormir\n\nbloqueado.")
        self.assertEqual(self.net.status("page-2"), "Generado")

    def test_an_unexpected_error_in_the_editor_does_not_lose_the_paid_article(self):
        self.net.review = [ValueError("x"), {"ok": True, "html_corregido": None, "nota": ""}]
        self.assertEqual(self.run_program(), 0)
        self.assertEqual(self.net.status("page-1"), "Revisar")
        self.assertEqual(len(self.net.drafts()), 2)

    def test_an_unexpected_error_only_shows_its_type(self):
        self.net.draft = [ValueError("https://x.example/?token=SuperSecret1"), dict(self.net.draft)]
        self.run_program()
        self.assertIn("ValueError", self.net.note("page-1"))
        for message in (self.net.note("page-1"), *self.net.telegram):
            self.assertNotIn("x.example", message)


class SavedDraftTests(unittest.TestCase):
    def tearDown(self):
        ba.borrar("page-9")

    def test_only_the_owner_can_read_it_and_the_id_cannot_leave_the_folder(self):
        self.assertTrue(ba.guardar("../../page-9", {"firma": "f"}))
        path = Path(DATA_DIR) / "borradores" / "page-9.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"firma": "f"})
        if ba.os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_a_damaged_file_is_ignored(self):
        ba.guardar("page-9", {"firma": "f"})
        self.assertIsNotNone(ba.recuperar("page-9", "f"))
        self.assertIsNone(ba.recuperar("page-9", "other"))
        (Path(DATA_DIR) / "borradores" / "page-9.json").write_text('{"firma": "f"', encoding="utf-8")
        self.assertIsNone(ba.recuperar("page-9", "f"))

    def test_old_files_are_cleaned_up(self):
        ba.guardar("page-9", {"firma": "f"})
        ba.limpiar()
        self.assertTrue(ba.existe("page-9"))
        long_ago = ba.time.time() - 100 * 86400
        ba.os.utime(Path(DATA_DIR) / "borradores" / "page-9.json", (long_ago, long_ago))
        ba.limpiar()
        self.assertFalse(ba.existe("page-9"))


class RetryTests(unittest.TestCase):
    """red.pedir: what is repeated and what is not."""

    def ask(self, answers, repetible, method="post"):
        self.fake = mock.Mock(side_effect=answers)
        with mock.patch.object(ba.requests, method, self.fake), self.assertLogs(ba.log, "INFO"):
            ba.log.info("start")
            return ba.pedir(method, "https://api.example/x", repetible=repetible)

    def test_server_errors_and_cuts_are_retried_only_when_harmless(self):
        cut_halfway = requests.exceptions.ChunkedEncodingError("x")
        for failure in (Response(503), Response(409), requests.ReadTimeout("x"), requests.ConnectionError("reset"), cut_halfway):
            with self.subTest(failure=failure):
                self.assertEqual(self.ask([failure, Response(200)], repetible=True).status_code, 200)
        self.assertEqual(self.ask([Response(503)], repetible=False).status_code, 503)
        with self.assertRaises(requests.ReadTimeout):
            self.ask([requests.ReadTimeout("x")], repetible=False)

    def test_what_never_reached_the_server_is_always_retried(self):
        for failure in (Response(429), requests.ConnectTimeout("x"), NEVER_SENT):
            with self.subTest(failure=failure):
                self.assertEqual(self.ask([failure, Response(200)], repetible=False).status_code, 200)

    def test_it_gives_up(self):
        self.assertEqual(self.ask([Response(500)] * 9, repetible=True).status_code, 500)
        self.assertEqual(self.fake.call_count, 4)
        with self.assertRaises(requests.ConnectionError):
            self.ask([requests.ConnectionError("x")] * 9, repetible=True)
        self.assertEqual(self.fake.call_count, 4)

    def test_client_errors_and_tls_failures_are_final(self):
        self.assertEqual(self.ask([Response(404)], repetible=True).status_code, 404)
        with self.assertRaises(requests.exceptions.SSLError):
            self.ask([requests.exceptions.SSLError("[SSL: CERTIFICATE_VERIFY_FAILED]")], repetible=True)
        self.assertEqual(self.fake.call_count, 1)
        self.assertEqual(self.ask([requests.exceptions.SSLError("EOF"), Response(200)], repetible=True).status_code, 200)

    def test_it_waits_what_the_server_asks_for(self):
        in_40_s = ba.datetime.now(ba.timezone.utc) + ba.timedelta(seconds=40)
        cases = (
            (Response(429, headers={"Retry-After": "7"}), 7, 7),
            (Response(429, headers={"Retry-After": in_40_s.strftime("%a, %d %b %Y %H:%M:%S GMT")}), 38, 42),
            (Response(429, {"parameters": {"retry_after": 12}}), 12, 12),
            (Response(429, headers={"Retry-After": "soon"}), 0, 0),
        )
        for failure, least, most in cases:
            with self.subTest(least=least), mock.patch.object(ba.time, "sleep") as sleep:
                self.ask([failure, Response(200)], repetible=False)
                self.assertTrue(least <= sleep.call_args.args[0] <= most, sleep.call_args)
        self.assertEqual(self.ask([Response(429, headers={"Retry-After": "3600"})], repetible=True).status_code, 429)

    def test_the_log_never_carries_the_url(self):
        url = "https://api.telegram.org/bot123456:SECRET/sendMessage"
        with mock.patch.object(ba.requests, "post", side_effect=[Response(429), Response(200)]):
            with self.assertLogs(ba.log, "WARNING") as logs:
                ba.pedir("post", url, repetible=False)
        self.assertNotIn("SECRET", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
