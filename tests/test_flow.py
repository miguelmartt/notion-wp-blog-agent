"""WordPress and Notion helpers, one by one."""

import unittest
from unittest import mock

from _doubles import AUTH, DRAFT, SITE, Internet, Response

from _env import ba


class PublishTests(unittest.TestCase):
    def test_wp_publish_draft_sanitizes_even_if_called_with_raw_input(self):
        net = Internet()
        raw = {**DRAFT, "html": "<p onclick=x>hola</p><script>alert(1)</script>", "titulo": "<b>T</b>"}
        with net.connected():
            link, meta_ok = ba.wp_publish_draft(SITE, AUTH, raw)
        (post,) = net.drafts()
        self.assertEqual(post["sent"]["content"], "<p>hola</p>")
        self.assertEqual(post["sent"]["title"], "T")
        self.assertEqual(post["sent"]["status"], "draft")
        self.assertTrue(meta_ok)
        self.assertEqual(link, f"{SITE}/wp-admin/post.php?post={post['id']}&action=edit")

    def test_dry_run_never_posts_even_if_called_directly(self):
        net = Internet()
        with net.connected(DRY_RUN=True):
            link, _ = ba.wp_publish_draft(SITE, AUTH, DRAFT)
        self.assertIsNone(link)
        self.assertEqual(net.calls, [])


class AccessTests(unittest.TestCase):
    def reason(self, response):
        with mock.patch.object(ba.requests, "get", return_value=response) as get:
            try:
                ba.wp_comprobar_acceso(SITE, AUTH)
                return None
            except ba.ErrorExplicado as e:
                return str(e)
            finally:
                self.assertIs(get.call_args.kwargs["allow_redirects"], False)

    def forbidden_status(self, status):
        return Response(400, {"code": "rest_invalid_param", "data": {"details": {"status": {"data": {"status": status}}}}})

    def test_each_problem_says_what_to_fix(self):
        self.assertIsNone(self.reason(Response(data=[])))
        for response, expected in (
            (Response(301, headers={"Location": "https://www.client.example/wp-json/wp/v2/posts?status=draft"}),
             "redirige a https://www.client.example: usa esa"),
            (Response(401, {"code": "incorrect_password"}), "contraseña de aplicación"),
            (self.forbidden_status(401), "Authorization"),
            (self.forbidden_status(403), "rol Autor"),
            (Response(403, body=b"<html>blocked"), "bloquea la API REST"),
            (Response(404, {"code": "rest_no_route"}), "/wp-json"),
            (Response(200, body=b"<html>home"), "/wp-json"),
            (Response(418, {}), "418"),
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.reason(response))


class TaxonomyTests(unittest.TestCase):
    def test_tags_are_never_created(self):
        net = Internet()
        net.tags = {"Sueño": 4, "Sueño profundo": 5, "I+D &amp; más": 6}
        with net.connected():
            found, new = ba.wp_resolve_tags(SITE, AUTH, ["sueño", "<b>insomnio</b>", "", "sueño", "i+d & más"])
        self.assertEqual(found, [4, 6])
        self.assertEqual(new, ["insomnio"])
        self.assertEqual(net.count("POST", SITE), 0)

    def test_known_tags_are_not_searched_again(self):
        net = Internet()
        with net.connected():
            self.assertEqual(ba.wp_resolve_tags(SITE, AUTH, ["SUEÑO"], {"Sueño": 9}), ([9], []))
        self.assertEqual(net.calls, [])

    def test_author_requires_an_exact_unique_name(self):
        for users, expected in (
            ([{"id": 5, "name": "Client Author"}], 5),
            ([{"id": 6, "name": "Client Author Jr"}, {"id": 7, "name": "client author"}], None),
            ([{"id": 8, "name": "Client Author"}, {"id": 9, "name": "Client Author"}], None),
            ([], None),
        ):
            with self.subTest(users=users):
                net = Internet()
                net.users = users
                with net.connected():
                    self.assertEqual(ba.wp_ensure_author(SITE, AUTH, "Client Author"), expected)

    def test_author_map_matches_the_host_not_a_substring(self):
        self.assertEqual(ba.get_desired_author("https://client.example"), "Client Author")
        self.assertEqual(ba.get_desired_author("https://www.client.example/blog"), "Client Author")
        self.assertEqual(ba.get_desired_author("https://blog.client.example"), "Client Author")
        self.assertIsNone(ba.get_desired_author("https://notclient.example"))
        self.assertIsNone(ba.get_desired_author("https://client.example.evil.example"))
        self.assertIsNone(ba.get_desired_author("not a url"))


class UrlTests(unittest.TestCase):
    def test_wp_url_must_be_https(self):
        self.assertTrue(ba.wp_url_valida("https://client.example"))
        self.assertTrue(ba.wp_url_valida("https://client.example/blog"))
        for bad in ("http://client.example", "https://u:p@client.example", "https://client.example?x=1",
                    "ftp://client.example", "client.example", "", None, "https://client.example:8080"):
            with self.subTest(url=bad):
                self.assertFalse(ba.wp_url_valida(bad))

    def test_same_page(self):
        home = "https://client.example"
        for url in ("https://client.example/", "https://www.client.example", "https://client.example/?a=1#top"):
            self.assertTrue(ba.misma_pagina(home, url), url)
        for url in ("https://client.example/a", "https://other.example/", "", "https://[bad"):
            self.assertFalse(ba.misma_pagina(home, url), url)

    def test_slugs(self):
        self.assertEqual(ba.slug_de("¿Cómo dormir MEJOR?"), "como-dormir-mejor")
        self.assertEqual(ba.slug_de(None), "")
        self.assertEqual(ba.slug_de("../wp-admin"), "wp-admin")
        long = ba.slug_de("palabra " * 30)
        self.assertLessEqual(len(long), 75)
        self.assertTrue(long.endswith("palabra"))
        self.assertEqual(len(ba.slug_de("x" * 200)), 75)

    def test_notion_ids(self):
        page, base = "0123456789abcdef0123456789abcdef", "f" * 32
        dashed = "01234567-89ab-cdef-0123-456789abcdef"
        for link in (page, dashed, page.upper(), f"https://www.notion.so/w/Un-titulo-{page}",
                     f"https://www.notion.so/w/{base}?v={'a' * 32}&p={page}&pm=s",
                     f"https://www.notion.so/{page}?pvs=4#{'b' * 32}"):
            with self.subTest(link=link):
                self.assertEqual(ba.id_notion(link), page)
        self.assertEqual(ba.id_notion("whatever"), "whatever")
        self.assertEqual(ba.id_notion(None), "")


class NotionErrorTests(unittest.TestCase):
    def test_each_problem_says_what_to_fix(self):
        for response, expected, stops in (
            (Response(401, {}), "NOTION_TOKEN", True),
            (Response(403, {}), "permiso", False),
            (Response(404, {}), "compártela", False),
            (Response(400, {"message": "Estado is expected to be status."}), "Estado is expected to be status", False),
        ):
            with self.subTest(expected=expected), mock.patch.object(ba.requests, "get", return_value=response):
                with self.assertRaisesRegex(ba.ErrorExplicado, expected) as raised:
                    ba.notion_get_page("x")
                self.assertEqual(raised.exception.detiene, stops)

    def test_a_missing_or_wrong_column_is_named(self):
        with self.assertRaisesRegex(ba.ErrorExplicado, "«Cliente» en la base Artículos"):
            ba.notion_article_fields({"id": "x", "properties": {}})
        with self.assertRaisesRegex(ba.ErrorExplicado, "«Cliente».*de tipo relation"):
            ba.notion_article_fields({"id": "x", "properties": {"Cliente": {"type": "rich_text", "rich_text": []}}})

    def test_queries_follow_every_page(self):
        net = Internet()
        for i in range(230):
            net.add_row(f"row-{i}", created=i)
        with net.connected():
            self.assertEqual(len(ba.notion_get_pending_articles()), 230)
        self.assertEqual(net.count("POST", "/databases/"), 3)


if __name__ == "__main__":
    unittest.main()
