"""An in-memory internet: Notion, WordPress, Google (Serper), Telegram, the web and the AI.

It keeps state like the real services do (a created draft can be found later, a row
remembers its status), so main() runs end to end with nothing else faked. Every
request is recorded in ``net.calls``; ``net.break_`` makes the next ones fail.
"""

import functools
import json
import shutil
import socket
import tempfile
import types
import unittest
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import requests

from _env import DATA_DIR, ba

SITE = "https://client.example"
AUTH = ("bot", "abcd efgh ijkl mnop qrst uvwx")
SOURCE = b"<nav>menu</nav><p>" + b"Datos sobre dormir mejor. " * 40 + b"</p>"
BODY = "<p>" + "palabra " * 1100 + '</p><p>Y en <a href="https://client.example/">nuestro centro</a>.</p>'
DRAFT = {
    "titulo": "Cómo dormir mejor",
    "meta_titulo": "Cómo dormir mejor esta noche",
    "meta_descripcion": "Consejos prácticos para dormir mejor.",
    "slug": "dormir-mejor",
    "categoria_sugerida": "Salud",
    "excerpt": "Consejos prácticos.",
    "tags": ["sueño", "insomnio"],
    "html": BODY,
}
NEVER_SENT = requests.ConnectionError(mock.Mock(reason=ba.NewConnectionError(None, "refused")))


class Response:
    def __init__(self, status=200, data=None, headers=None, body=b""):
        self.status_code = status
        self._data = data
        self._body = body
        self.text = json.dumps(data) if data is not None else body.decode("utf-8", "replace")
        self.headers = requests.structures.CaseInsensitiveDict(headers or {})

    def json(self):
        if self._data is None:
            raise ValueError("not JSON")
        return json.loads(json.dumps(self._data))

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")

    def iter_content(self, chunk_size=1):
        yield self._body

    def close(self):
        pass


def text(value):
    return {"type": "rich_text", "rich_text": [{"plain_text": value, "href": None}] if value else []}


def ai_response(content, finish="stop", tokens_in=1000, tokens_out=500):
    if not isinstance(content, str):
        content = json.dumps(content)
    return types.SimpleNamespace(
        choices=[types.SimpleNamespace(
            message=types.SimpleNamespace(content=content, refusal=None), finish_reason=finish
        )],
        usage=types.SimpleNamespace(
            prompt_tokens=tokens_in, completion_tokens=tokens_out, total_tokens=tokens_in + tokens_out,
            prompt_tokens_details=types.SimpleNamespace(cached_tokens=0),
        ),
    )


class Internet:
    def __init__(self):
        self.calls = []  # (METHOD, url, body or params)
        self._failures = []
        self.telegram = []
        self.now = datetime.now(timezone.utc)
        # Notion
        self.rows = {}
        self.history = []  # every (page, status) written
        self.clients = {"client-1": {
            "Cliente": {"type": "title", "title": [{"plain_text": SITE + "/"}]},
            "Cupo/mes": {"type": "number", "number": 10},
        }}
        self.blocks = {"client-1": [{"id": "b1", "type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Guía"}]}}]}
        # WordPress
        self.posts = [self._post(1, "Higiene del sueño", "higiene-del-sueno", "publish")]
        self.categories = {"Salud": 3, "Noticias &amp; más": 4}
        self.tags = {"Sueño": 9}
        self.users = [{"id": 5, "name": "Client Author"}, {"id": 6, "name": "Client Author Jr"}]
        self.registered_meta = True
        # Google, the web and the AI
        self.results = [{"title": "Source", "link": "https://news.example/a", "snippet": "s"}]
        self.pages = {"https://news.example/a": SOURCE}
        self.draft = dict(DRAFT)
        self.review = {"ok": True, "html_corregido": None, "nota": ""}  # None: the draft's own HTML
        self.ai_requests = []

    # --- set-up helpers ---

    def add_row(self, page_id="page-1", status="Pendiente", title="Dormir", keyword="dormir mejor", client="client-1",
                link=None, created=0, edited=0):
        self.rows[page_id] = {
            "id": page_id,
            "created_time": self._stamp(created),
            "last_edited_time": self._stamp(edited),
            "properties": {
                "Artículo": {"type": "title", "title": [{"plain_text": title}]},
                "Keyword": text(keyword),
                "Enfoque": text("práctico"),
                "Cliente": {"type": "relation", "relation": [{"id": client}] if client else []},
                "Estado": {"type": "select", "select": {"name": status}},
                "Enlace al borrador": {"type": "url", "url": link},
                "Nota": text(""),
            },
        }

    def _stamp(self, hours_ago):
        return (self.now - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def break_(self, method, fragment, *failures):
        """The next requests that match fail: with a status, a Response or an exception."""
        self._failures.append([method, fragment, list(failures)])

    # --- what tests look at ---

    def status(self, page_id="page-1"):
        return self.rows[page_id]["properties"]["Estado"]["select"]["name"]

    def note(self, page_id="page-1"):
        return "".join(t["plain_text"] for t in self.rows[page_id]["properties"]["Nota"]["rich_text"])

    def link(self, page_id="page-1"):
        return self.rows[page_id]["properties"]["Enlace al borrador"]["url"]

    def drafts(self):
        return [p for p in self.posts if p["status"] == "draft"]

    def count(self, method, fragment):
        return sum(m == method and fragment in url for m, url, _ in self.calls)

    # --- HTTP ---

    def request(self, method, url, params=None, json=None, **options):
        self.calls.append((method, url, params if json is None else json))
        for failure in self._failures:
            if failure[0] == method and failure[1] in url and failure[2]:
                what = failure[2].pop(0)
                if what == "created, then cut":  # the server did it, but the answer never arrived
                    self._wordpress(method, url, json, options)
                    raise requests.ReadTimeout("cut")
                if isinstance(what, Exception):
                    raise what
                return what if isinstance(what, Response) else Response(what, {"code": "broken", "message": "x"})
        if url.startswith("https://api.notion.com/v1/"):
            return self._notion(method, url.split("/v1/")[1], json)
        if url.startswith(SITE):
            return self._wordpress(method, url, json if json is not None else dict(params or {}), options)
        if url == "https://google.serper.dev/search":
            return Response(data={"organic": self.results[: json["num"]]})
        if url.startswith("https://api.telegram.org/bot"):
            if json:
                self.telegram.append(json["text"])
            return Response(data={"ok": True, "result": {}})
        raise AssertionError(f"unexpected {method} {url}")

    def _notion(self, method, path, body):
        kind, item, *rest = path.split("/")
        if kind == "databases" and method == "GET":
            sample = self.clients["client-1"] if item == "db-clients" else next(iter(self.rows.values()))["properties"]
            props = {name: {"type": value["type"]} for name, value in sample.items()}
            if "Cliente" in props and item != "db-clients":
                props["Cliente"]["relation"] = {"database_id": "db-clients"}
            return Response(data={"properties": props})
        if kind == "databases":
            if item == "db-clients":
                found = [{"id": i, "properties": p} for i, p in self.clients.items()]
            else:
                found = [r for r in self.rows.values() if self._matches(r, body.get("filter"))]
                found.sort(key=lambda r: [r[s["timestamp"]] for s in body.get("sorts", [])])
            start = int(body.get("start_cursor", 0))
            page, end = found[start : start + body["page_size"]], start + body["page_size"]
            return Response(data={"results": page, "has_more": end < len(found), "next_cursor": str(end)})
        if kind == "blocks":
            return Response(data={"results": self.blocks.get(item, []), "has_more": False})
        if kind == "pages" and method == "PATCH":
            row = self.rows[item]
            for name in body["properties"]:
                if name not in row["properties"]:
                    return Response(400, {"message": f"{name} is not a property that exists."})
            for name, value in body["properties"].items():
                for t in value.get("rich_text", []):
                    t["plain_text"] = t["text"]["content"]
                row["properties"][name].update(value)
                if name == "Estado":
                    self.history.append((item, value["select"]["name"]))
            row["last_edited_time"] = self._stamp(0)
            return Response(data=row)
        if kind == "pages" and item in self.clients:
            return Response(data={"id": item, "properties": self.clients[item]})
        if kind == "pages" and item in self.rows:
            return Response(data=self.rows[item])
        return Response(404, {"code": "object_not_found"})

    def _matches(self, row, condition):
        if not condition:
            return True
        if "and" in condition:
            return all(self._matches(row, c) for c in condition["and"])
        if condition.get("timestamp"):
            name = condition["timestamp"]
            (operator, limit), = condition[name].items()
            return row[name][:16] < limit if operator == "before" else row[name] >= limit
        value = row["properties"][condition["property"]]
        if "select" in condition:
            return (value["select"] or {}).get("name") == condition["select"]["equals"]
        return condition["relation"]["contains"] in [r["id"] for r in value["relation"]]

    def _post(self, post_id, title, slug, status, **extra):
        return {"id": post_id, "title": {"rendered": title, "raw": title}, "content": {"rendered": "<p>Texto</p>"},
                "slug": slug, "status": status, "link": f"{SITE}/{slug}/", "meta": {}, **extra}

    def _wordpress(self, method, url, data, options):
        if method == "HEAD":
            known = {p["link"].rstrip("/") for p in self.posts if p["status"] == "publish"} | {SITE}
            return Response(200 if url.rstrip("/") in known else 404)
        route = url.split("/wp-json/wp/v2/")[1]
        logged_in = options.get("auth") == AUTH
        if options.get("auth") and not logged_in:
            return Response(401, {"code": "incorrect_password"})
        if method == "POST":
            assert logged_in
            return self._write(route, data)
        if route == "posts":
            status = data.get("status", "publish")
            if status != "publish" and not logged_in:
                return Response(400, {"code": "rest_invalid_param", "data": {"details": {"status": {"data": {"status": 401}}}}})
            slugs = data["slug"].split(",") if "slug" in data else None
            words = data.get("search", "").lower().split()
            found = [
                p for p in self.posts
                if status in ("any", p["status"]) and (slugs is None or p["slug"] in slugs)
                and any(w[:4] in p["title"]["raw"].lower() for w in words or [""])
            ]
            return Response(data=found[: data.get("per_page", 10)])
        if route in ("categories", "tags"):
            terms = self.categories if route == "categories" else self.tags
            return Response(data=[
                {"id": i, "name": n} for n, i in terms.items() if data.get("search", "").lower() in n.lower()
            ])
        if route == "users":
            return Response(data=self.users)
        raise AssertionError(f"unexpected {method} {url}")

    def _write(self, route, data):
        keys = ("_yoast_wpseo_title", "_yoast_wpseo_metadesc")
        if route == "posts":
            assert data["status"] == "draft", "the agent must never publish"
            post = self._post(100 + len(self.posts), data["title"], data["slug"], "draft", sent=data)
            post["meta"] = {k: "" for k in keys} if self.registered_meta else []
            self.posts.append(post)
            return Response(201, post)
        post = next(p for p in self.posts if p["id"] == int(route.split("/")[1]))
        if self.registered_meta:
            post["meta"].update({k: v for k, v in data["meta"].items() if k in keys})
        return Response(200, post)

    # --- the pages Google finds ---

    def session(self):
        net = self

        class Session:
            trust_env = True

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def mount(self, prefix, adapter):
                assert isinstance(adapter, ba._AdaptadorPublico)

            def get(self, url, **kwargs):
                net.calls.append(("DOWNLOAD", url, None))
                if url not in net.pages:
                    return Response(404)
                return Response(headers={"Content-Type": "text/html"}, body=net.pages[url])

        return Session()

    @staticmethod
    def dns(host, port, *args, **kwargs):
        assert host.endswith(".example") and host != "client.example", host
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    # --- the AI ---

    def ai(self, **request):
        self.ai_requests.append(request)
        writer = "titulo" in json.dumps(request["response_format"])
        self.calls.append(("AI", "writer" if writer else "editor", None))
        answer = self.draft if writer else self.review
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, dict) and answer.get("html_corregido", "") is None:
            answer = {**answer, "html_corregido": self._last_html}
        if isinstance(answer, dict) and writer:
            self._last_html = answer["html"]
        return answer if isinstance(answer, types.SimpleNamespace) else ai_response(answer)

    _last_html = BODY

    # --- plugging it in ---

    def connected(self, **settings):
        """Context manager: the package talks to this internet. ``settings`` override config names."""
        stack = ExitStack()
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        credentials = folder / "wp_credentials.json"
        credentials.write_text(json.dumps({SITE: {"wp_user": AUTH[0], "wp_app_password": AUTH[1]}}), encoding="utf-8")
        client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=self.ai)))
        methods = {
            name: functools.partial(self.request, name.upper())
            for name in ("get", "post", "patch", "head")
        }
        stack.enter_context(mock.patch.multiple(ba.requests, Session=self.session, **methods))
        stack.enter_context(mock.patch.object(ba.socket, "getaddrinfo", self.dns))
        names = {"openai_client": client, "acquire_lock": lambda: True, "DRY_RUN": False,
                 "WP_CREDENTIALS_FILE": str(credentials), **settings}
        for name, value in names.items():
            stack.enter_context(mock.patch.object(ba, name, value))
        return stack


class ProgramTestCase(unittest.TestCase):
    """Runs the real program against a fresh Internet with one pending article."""

    def setUp(self):
        self.net = Internet()
        self.net.add_row()
        for leftover in Path(DATA_DIR).iterdir():
            shutil.rmtree(leftover) if leftover.is_dir() else leftover.unlink()

    def run_program(self, *argv, **settings):
        with self.net.connected(**settings), self.assertLogs(ba.log, level="INFO") as logs:
            ba.log.info("start")  # assertLogs needs at least one line
            code = ba.main(list(argv))
        self.log = "\n".join(logs.output)
        return code

    def saved(self):
        folder = Path(DATA_DIR) / "borradores"
        return Counter(f.suffix for f in folder.iterdir()) if folder.exists() else Counter()


__all__ = ["AUTH", "BODY", "DRAFT", "NEVER_SENT", "SITE", "Internet", "ProgramTestCase", "Response", "ai_response"]
