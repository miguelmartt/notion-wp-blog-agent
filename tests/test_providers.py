"""AI providers through their real libraries, with a fake HTTP server underneath."""

import json
import unittest
from unittest import mock

from _env import ba

SCHEMA = ba.ESQUEMA_REVISION
ANSWER = {"ok": True, "html_corregido": "<p>x</p>", "nota": ""}

try:
    import httpx
    import openai
except ImportError:
    openai = None
try:
    import anthropic

    try:
        import httpx2 as anthropic_http  # the library that anthropic 2.x uses
    except ImportError:
        import httpx as anthropic_http
except ImportError:
    anthropic = None


class ProviderTestCase(unittest.TestCase):
    """``answers`` are (status, body); the requests that arrive are kept in ``self.sent``."""

    settings = {}

    def ask(self, answers, **settings):
        self.sent, answers = [], list(answers)

        def server(request):
            self.sent.append(json.loads(request.content) if request.content else request.url.path)
            return self.respond(*answers.pop(0))

        settings = {**self.settings, "AI_MAX_TOKENS": 4000, "_no_admite": set(), **self.client(server), **settings}
        with mock.patch.multiple(ba, **{k: v for k, v in settings.items() if k != "call"}):
            self.spent = ba.empezar()
            with self.assertLogs(ba.log, "INFO") as logs:
                ba.log.info("start")
                try:
                    return settings.get("call", lambda: ba.pedir_json("sys", "user", SCHEMA, temperatura=0.3))()
                finally:
                    self.log = "\n".join(logs.output)

    def assert_explained(self, answers, reason, stops, **settings):
        with self.assertRaisesRegex(ba.ErrorExplicado, reason) as raised:
            self.ask(answers, **settings)
        self.assertEqual(raised.exception.detiene, stops)
        # The account or the service: nothing was generated, so the next run may try again for free.
        self.assertEqual(raised.exception.temporal, stops)


@unittest.skipUnless(openai, "openai is not installed")
class OpenAITests(ProviderTestCase):
    settings = {"AI_PROVIDER": "openai", "AI_NOMBRE": "OpenAI", "AI_VAR_CLAVE": "OPENAI_API_KEY",
                "AI_VAR_MODELO": "OPENAI_MODEL", "AI_MODEL": "gpt-5.4"}

    def client(self, server):
        http = httpx.Client(transport=httpx.MockTransport(server))
        return {"openai_client": openai.OpenAI(api_key="sk-test", http_client=http, max_retries=0)}

    def respond(self, status, body):
        return httpx.Response(status, json=body)

    def good(self, content=None, finish="stop", usage=None, **message):
        content = json.dumps(ANSWER) if content is None else content
        return 200, {
            "id": "c", "object": "chat.completion", "created": 1, "model": "gpt-5.4",
            "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content, **message}}],
            "usage": usage or {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200},
        }

    def bad(self, status=400, param=None, message="", code=None):
        return status, {"error": {"message": message, "type": "invalid_request_error", "param": param, "code": code}}

    def test_request_and_answer(self):
        self.assertEqual(self.ask([self.good()]), ANSWER)
        (sent,) = self.sent
        self.assertEqual(sent["model"], "gpt-5.4")
        self.assertEqual(sent["temperature"], 0.3)
        self.assertEqual(sent["max_completion_tokens"], 4000)
        self.assertNotIn("reasoning_effort", sent)
        self.assertEqual(sent["response_format"]["json_schema"]["schema"], SCHEMA)
        self.assertIs(sent["response_format"]["json_schema"]["strict"], True)

    def test_options_the_model_rejects_are_dropped_and_remembered(self):
        rejected = [
            self.bad(param="temperature", message="Unsupported value: 'temperature' does not support 0.3 with this model."),
            self.bad(param="response_format", message="Invalid parameter: 'json_schema' is not supported with this model."),
        ]
        self.ask([*rejected, self.good(), self.good()],
                 call=lambda: [ba.pedir_json("s", "u", SCHEMA, temperatura=0.3) for _ in range(2)])
        self.assertEqual(len(self.sent), 4)
        for sent in self.sent[2:]:
            self.assertNotIn("temperature", sent)
            self.assertEqual(sent["response_format"], {"type": "json_object"})

    def test_an_unrelated_400_is_not_retried(self):
        self.assert_explained([self.bad(message="Something else")], r"no acepta la petición \(400\)", False)
        self.assertEqual(len(self.sent), 1)

    def test_effort_is_only_sent_when_asked(self):
        self.ask([self.good()], AI_EFFORT="low")
        self.assertEqual(self.sent[0]["reasoning_effort"], "low")

    def test_a_truncated_or_broken_answer_is_asked_again_with_more_room(self):
        for first in (self.good('{"ok": true, "html', finish="length"), self.good('{"ok": tru'), self.good("")):
            with self.subTest(first=first[1]["choices"][0]):
                self.assertEqual(self.ask([first, self.good()]), ANSWER)
                self.assertEqual([s["max_completion_tokens"] for s in self.sent], [4000, 32000])
                self.assertEqual(self.spent.salida, 400)  # both were paid for
        self.assert_explained([self.good("nope")] * 2, "respuesta válida", False)

    def test_refusals_are_not_repeated(self):
        self.assert_explained([self.good("", refusal="I can't")], "se ha negado", False)
        self.assert_explained([self.good("", finish="content_filter")], "filtro de contenido", False)

    def test_account_problems_stop_the_run_and_say_what_to_fix(self):
        for answer, reason in (
            (self.bad(401, message="Incorrect API key provided: sk-proj-abc"), "OPENAI_API_KEY"),
            (self.bad(403, message="Project does not have access"), "permiso"),
            (self.bad(404, message="The model does not exist"), "OPENAI_MODEL"),
            (self.bad(429, message="You exceeded your current quota", code="insufficient_quota"), "saldo"),
            (self.bad(429, message="Rate limit reached"), "límite de peticiones"),
            (self.bad(500, message="x"), "está fallando"),
        ):
            with self.subTest(reason=reason):
                self.assert_explained([answer], reason, True)

    def test_connection_problems(self):
        # A timeout may have been billed: that one is not repeated on its own.
        for failure, free in ((httpx.ConnectError("x"), True), (httpx.ReadTimeout("x"), False)):
            with self.subTest(failure=failure):
                with self.assertRaisesRegex(ba.ErrorExplicado, "OpenAI no responde") as raised:
                    self.ask([], **self.client(mock.Mock(side_effect=failure)))
                self.assertTrue(raised.exception.detiene)
                self.assertEqual(raised.exception.temporal, free)

    def test_a_failure_after_a_paid_attempt_is_not_repeated_on_its_own(self):
        with self.assertRaisesRegex(ba.ErrorExplicado, "está fallando") as raised:
            self.ask([self.good("nope"), self.bad(500)])
        self.assertTrue(raised.exception.detiene)
        self.assertFalse(raised.exception.temporal)

    def test_cached_tokens_are_counted_apart(self):
        usage = {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200,
                 "prompt_tokens_details": {"cached_tokens": 600}}
        self.ask([self.good(usage=usage)])
        self.assertEqual((self.spent.entrada, self.spent.cache, self.spent.salida), (400, 600, 200))

    def test_gemini_bills_its_thinking_outside_completion_tokens(self):
        usage = {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1900}
        self.ask([self.good(usage=usage)], AI_PROVIDER="gemini", AI_MODEL="gemini-3.8-flash")
        self.assertEqual(self.spent.salida, 900)
        self.assertNotIn("temperature", self.sent[0])

    def test_gemini_uses_its_own_address(self):
        with mock.patch.multiple(ba, openai_client=None, AI_PROVIDER="gemini", AI_API_KEY="k"):
            self.assertEqual(ba._cliente_openai().base_url.host, "generativelanguage.googleapis.com")
        with mock.patch.multiple(ba, openai_client=None, AI_PROVIDER="openai", AI_API_KEY="k"):
            self.assertEqual(ba._cliente_openai().base_url.host, "api.openai.com")

    def test_openai_can_point_to_another_server(self):
        with mock.patch.dict("os.environ", OPENAI_BASE_URL="http://localhost:11434/v1"), \
                mock.patch.multiple(ba, openai_client=None, AI_PROVIDER="openai", AI_API_KEY="k"):
            self.assertEqual(ba._cliente_openai().base_url.host, "localhost")

    def test_checking_the_model_spends_nothing(self):
        model = {"id": "gpt-5.4", "object": "model", "created": 1, "owned_by": "x"}
        self.ask([(200, model)], call=ba.comprobar_modelo)
        self.assertEqual(self.sent, ["/v1/models/gpt-5.4"])
        self.assert_explained([self.bad(404)], "OPENAI_MODEL", True, call=ba.comprobar_modelo)


@unittest.skipUnless(anthropic, "anthropic is not installed")
class AnthropicTests(ProviderTestCase):
    settings = {"AI_PROVIDER": "anthropic", "AI_NOMBRE": "Anthropic", "AI_VAR_CLAVE": "ANTHROPIC_API_KEY",
                "AI_VAR_MODELO": "ANTHROPIC_MODEL", "AI_MODEL": "claude-opus-5-6"}

    def client(self, server):
        http = anthropic_http.Client(transport=anthropic_http.MockTransport(server))
        return {"anthropic_client": anthropic.Anthropic(api_key="sk-ant-test", http_client=http, max_retries=0)}

    def respond(self, status, body):
        if isinstance(body, str):
            return anthropic_http.Response(status, text=body, headers={"content-type": "text/event-stream"})
        return anthropic_http.Response(status, json=body)

    def good(self, content=None, stop="end_turn"):
        content = json.dumps(ANSWER) if content is None else content
        events = [
            {"type": "message_start", "message": {
                "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
                "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 900, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
            {"type": "content_block_stop", "index": 0},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": content}},
            {"type": "content_block_stop", "index": 1},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 300}},
            {"type": "message_stop"},
        ]
        return 200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)

    def bad(self, status, kind, message):
        return status, {"type": "error", "error": {"type": kind, "message": message}, "request_id": "r"}

    def test_request_and_answer(self):
        self.assertEqual(self.ask([self.good()]), ANSWER)
        (sent,) = self.sent
        self.assertEqual(sent["system"], "sys")
        self.assertEqual(sent["max_tokens"], 4000)
        self.assertEqual(sent["output_config"], {"format": {"type": "json_schema", "schema": SCHEMA}})
        for name in ("temperature", "top_p", "top_k", "thinking"):
            self.assertNotIn(name, sent)
        self.assertEqual((self.spent.entrada, self.spent.salida), (900, 300))

    def test_effort(self):
        self.ask([self.good()], AI_EFFORT="high")
        self.assertEqual(self.sent[0]["output_config"]["effort"], "high")

    def test_answers_that_cannot_be_used_are_asked_again_once(self):
        for stop in ("max_tokens", "schema_enforcement_failed"):
            with self.subTest(stop=stop):
                self.assertEqual(self.ask([self.good('{"ok"', stop=stop), self.good()]), ANSWER)
                self.assertEqual([s["max_tokens"] for s in self.sent], [4000, 32000])

    def test_refusal(self):
        self.assert_explained([self.good("", stop="refusal")], "se ha negado", False)

    def test_account_problems(self):
        for answer, reason in (
            (self.bad(401, "authentication_error", "invalid x-api-key"), "ANTHROPIC_API_KEY"),
            (self.bad(400, "invalid_request_error", "Your credit balance is too low to access the API"), "saldo"),
            (self.bad(404, "not_found_error", "model: x"), "ANTHROPIC_MODEL"),
            (self.bad(429, "rate_limit_error", "x"), "límite de peticiones"),
            (self.bad(529, "overloaded_error", "x"), "está fallando"),
        ):
            with self.subTest(reason=reason):
                self.assert_explained([answer], reason, True)

    def test_checking_the_model_spends_nothing(self):
        model = {"id": "claude-opus-5-6", "type": "model", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"}
        self.ask([(200, model)], call=ba.comprobar_modelo)
        self.assertEqual(self.sent, ["/v1/models/claude-opus-5-6"])


class CostTests(unittest.TestCase):
    def test_price_of_dated_and_unknown_models(self):
        self.assertEqual(ba.precio("gpt-5.4-2026-03-05"), ba.PRECIOS["gpt-5.4"])
        self.assertEqual(ba.precio("claude-haiku-4-5-20251001"), ba.PRECIOS["claude-haiku-4-5"])
        self.assertIsNone(ba.precio("my-own-model"))
        with mock.patch.object(ba, "AI_PRECIO", (1.0, 0.5, 2.0)):
            self.assertEqual(ba.precio("my-own-model"), (1.0, 0.5, 2.0))

    def test_announced_price_changes_apply_from_their_day(self):
        for day, expected in (("2026-12-31", 0.75), ("2027-01-01", 1.50)):
            with self.subTest(day=day), mock.patch.object(ba, "date", mock.Mock(today=lambda d=day: ba.datetime.fromisoformat(d).date())):
                self.assertEqual(ba.precio("gemini-3.8-flash")[0], expected)

    def test_sum_and_format(self):
        spent = ba.Gasto()
        self.assertEqual(str(spent), "")
        spent.sumar("gpt-5.4", 10_000, 2_000, 4_000)
        self.assertAlmostEqual(spent.dolares, 0.025 + 0.0005 + 0.06)
        self.assertEqual(str(spent), "0,086 $ (gpt-5.4)")
        spent.sumar("mystery", 1_000, 0, 0)
        self.assertEqual(str(spent), "17.000 tokens (mystery)")
        self.assertEqual(ba.dinero(12.5), "12,50 $")
        self.assertEqual(ba.dinero(0.0001), "menos de 0,001 $")

    def test_retired_models_are_announced(self):
        with mock.patch.object(ba, "date", mock.Mock(today=lambda: ba.datetime(2026, 12, 22).date())):
            self.assertIn("deja de funcionar el 2027-01-14", ba.aviso_retirada("gpt-4o"))
            self.assertIn("dejó de funcionar", ba.aviso_retirada("gpt-5-2025-08-07"))
            self.assertEqual(ba.aviso_retirada("gpt-5.4"), "")


if __name__ == "__main__":
    unittest.main()
