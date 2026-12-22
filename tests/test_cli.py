"""Command line: orders, exit codes, configuration and the demo."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _doubles import AUTH, SITE, ProgramTestCase

from _env import DATA_DIR, ROOT, ba


def run(*argv):
    """(exit code, stdout, stderr) of a command that does not process articles."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = ba.main(list(argv))
        except SystemExit as e:  # argparse
            code = e.code
    return code, out.getvalue(), err.getvalue()


def run_process(*argv, cwd=None, **env):
    """The program as cron runs it: its own process, with only these variables."""
    system = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "PYTHONPATH", "TEMP", "TMP", "HOME")}
    return subprocess.run(
        [sys.executable, str(ROOT / "blog_automation.py"), *argv],
        cwd=cwd, env={**system, "PYTHON_DOTENV_DISABLED": "1", "PYTHONIOENCODING": "utf-8", **env},
        capture_output=True, encoding="utf-8", timeout=60,
    )


class OrderTests(unittest.TestCase):
    def test_bad_arguments(self):
        for argv in (["publicar"], ["--limite", "0"], ["--limite", "x"], ["--nada"], ["--articulo", ""]):
            with self.subTest(argv=argv):
                code, _, err = run(*argv)
                self.assertEqual(code, 2)
                self.assertIn("usage:", err)  # refused right there, and not later on for lack of settings

    def test_version_and_help(self):
        self.assertIn(ba.__version__, run("--version")[1])
        help_text = run("--help")[1]
        for order in ("procesar", "comprobar", "demo", "costes"):
            self.assertIn(order, help_text)

    def test_costs_without_history(self):
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(ba, "DATA_DIR", empty):
            code, out, _ = run("costes")
        self.assertEqual(code, 0)
        self.assertIn("Todavía no hay costes", out)

    def test_costs_by_month_and_client(self):
        lines = [
            {"fecha": "2026-11-03T10:00:00", "cliente": "https://a.example", "dolares": 0.04},
            {"fecha": "2026-12-01T10:00:00", "cliente": "https://a.example", "dolares": 0.03},
            {"fecha": "2026-12-02T10:00:00", "cliente": "https://a.example", "dolares": 0.05},
            {"fecha": "2026-12-02T10:00:00", "cliente": "https://b.example", "dolares": None},
        ]
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ba, "DATA_DIR", folder):
            history = "\n".join(json.dumps(line) for line in lines) + '\n{"fecha": "2026-12'
            Path(folder, "costes.jsonl").write_text(history, encoding="utf-8")
            out = run("costes")[1]
        self.assertRegex(out, r"2026-11 +https://a\.example +1 +0,040 \$ +0,040 \$")
        self.assertRegex(out, r"2026-12 +https://a\.example +2 +0,080 \$ +0,040 \$")
        self.assertRegex(out, r"2026-12 +https://b\.example +1 +- +-")
        self.assertIn("AI_PRECIO", out)

    def test_a_failed_run_exits_with_1_and_a_second_one_at_the_same_time_with_0(self):
        with mock.patch.multiple(ba, comprobar_configuracion=lambda: {}, limpiar=mock.DEFAULT,
                                 notion_get_atascados=mock.DEFAULT, acquire_lock=lambda: True,
                                 avisar_telegram=mock.DEFAULT) as fakes:
            fakes["notion_get_atascados"].side_effect = ba.ErrorExplicado("Notion no responde", temporal=True)
            with self.assertLogs(ba.log, "ERROR"):
                self.assertEqual(ba.main([]), 1)
            with mock.patch.object(ba, "acquire_lock", lambda: False):
                self.assertEqual(ba.main([]), 0)


class ConfigurationTests(unittest.TestCase):
    def test_dry_run_only_turns_off_with_a_clear_no(self):
        for value, simulate in (
            ("false", True), ("False ", True), ("0", True), ("no", True), ("off", True),
            ("", False), ("true", False), ("1", False), ("yes", False), ("si", False), ("on", False),
        ):
            with self.subTest(value=value), mock.patch.dict(os.environ, DRY_RUN=value), \
                    mock.patch.object(ba, "avisos", []):
                self.assertIs(ba._simular(), not simulate)
                self.assertEqual(ba.avisos, [])
        with mock.patch.dict(os.environ, DRY_RUN="flase"), mock.patch.object(ba, "avisos", []):
            self.assertIs(ba._simular(), True)
            self.assertIn("DRY_RUN=flase", ba.avisos[0])

    def test_numbers_and_prices(self):
        with mock.patch.object(ba, "_mal", []):
            with mock.patch.dict(os.environ, N=" 7 ", AI_PRECIO="2.5, 0.25, 15"):
                self.assertEqual(ba._entero("N", 3), 7)
                self.assertEqual(ba._tarifa(), (2.5, 0.25, 15.0))
            self.assertEqual(ba._mal, [])
            with mock.patch.dict(os.environ, N="many", AI_PRECIO="cheap"):
                self.assertEqual(ba._entero("N", 3), 3)
                self.assertIsNone(ba._tarifa())
            self.assertEqual(len(ba._mal), 2)

    def test_author_map_that_is_not_an_object_is_ignored_and_told(self):
        for value in ("{bad", "[]", '"x"'):
            with self.subTest(value=value), mock.patch.dict(os.environ, AUTHOR_MAP_JSON=value), \
                    mock.patch.object(ba, "avisos", []):
                self.assertEqual(ba._mapa_autores(), {})
                self.assertEqual(len(ba.avisos), 1)
        with mock.patch.dict(os.environ, AUTHOR_MAP_JSON='{"a.example": 2026, "b.example": null}'):
            self.assertEqual(ba._mapa_autores(), {"a.example": "2026"})

    def test_half_of_telegram_is_a_warning_and_not_a_reason_to_stop(self):
        result = run_process("comprobar", TELEGRAM_BOT_TOKEN="123456789:AAH-x")  # nothing else is set, so no connections
        self.assertIn("AVISO  Con TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID a solas no puedo avisar", result.stdout)
        self.assertIn("Sin Telegram", result.stdout)
        self.assertNotIn("Falta TELEGRAM", result.stdout)

    def test_everything_missing_is_told_at_once_with_exit_code_2(self):
        result = run_process(WP_CREDENTIALS_FILE="missing.json", AI_MAX_TOKENS="lots", AI_EFFORT="huge")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        for name in ("NOTION_TOKEN", "NOTION_ARTICULOS_DB_ID", "OPENAI_API_KEY", "missing.json",
                     "AI_MAX_TOKENS", "AI_EFFORT", "comprobar"):
            self.assertIn(name, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_the_key_that_is_needed_depends_on_the_provider(self):
        for provider, key in (("anthropic", "ANTHROPIC_API_KEY"), ("gemini", "GEMINI_API_KEY")):
            with self.subTest(provider=provider):
                result = run_process(AI_PROVIDER=provider, OPENAI_API_KEY="sk-x")
                self.assertIn(f"Falta {key}", result.stderr)
                self.assertNotIn("OPENAI_API_KEY", result.stderr)
        self.assertIn("AI_PROVIDER tiene que ser uno de estos", run_process(AI_PROVIDER="cohere").stderr)

    def test_settings_of_1_1_are_still_valid(self):
        code = (
            "from blog_agent import config as c;"
            "print(c.AI_PROVIDER, c.AI_MODEL, c.AI_MAX_TOKENS, c.AI_API_KEY, c.DRY_RUN, c.SERP_NUM_RESULTADOS)"
        )
        env = {**os.environ, "OPENAI_MODEL": "gpt-4o", "OPENAI_MAX_TOKENS": "3500", "OPENAI_API_KEY": "k",
               "DRY_RUN": "false", "SERP_NUM_RESULTADOS": "5"}
        env.pop("AI_PROVIDER", None)
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.split(), ["openai", "gpt-4o", "3500", "k", "False", "5"])


class CredentialsTests(unittest.TestCase):
    def load(self, content):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "wp.json")
            path.write_bytes(content)
            with mock.patch.object(ba, "WP_CREDENTIALS_FILE", str(path)):
                return ba.load_wp_credentials()

    def test_file_written_by_windows_notepad(self):
        content = json.dumps({SITE + "/": {"wp_user": "a", "wp_app_password": "abcd efgh"}}).encode("utf-8-sig")
        self.assertEqual(ba.wp_auth_for(SITE, self.load(content)), ("a", "abcd efgh"))

    def test_mistakes_are_explained(self):
        for content, reason in ((b"{", "JSON"), (b"[]", "example.json"), (b'{"https://a.example": "x"}', "example.json")):
            with self.subTest(content=content), self.assertRaisesRegex(ba.ErrorConfiguracion, reason):
                self.load(content)

    def test_incomplete_or_other_site(self):
        self.assertIsNone(ba.wp_auth_for(SITE, {SITE: {"wp_user": "a", "wp_app_password": ""}}))
        self.assertIsNone(ba.wp_auth_for(SITE, {"https://other.example": {"wp_user": "a", "wp_app_password": "b"}}))


class CheckTests(ProgramTestCase):
    """`comprobar` only reads."""

    def check(self, **settings):
        with self.net.connected(**{"ARTICULOS_DB_ID": "db-test", "comprobar_modelo": lambda: None, **settings}):
            code, out, _ = run("comprobar")
        writes = [(m, url) for m, url, _ in self.net.calls if m not in ("GET", "HEAD") and "/query" not in url]
        self.assertEqual(writes, [])
        self.assertEqual(self.net.ai_requests, [])
        return code, out

    def test_all_good(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        for expected in ("Base de artículos: 1 pendientes", "Base de clientes: 1", "Telegram: el bot puede avisar",
                         f"{SITE}: puede crear borradores, cupo de 10 al mes", "DRY_RUN=false", "Todo listo"):
            self.assertIn(expected, out)

    def test_each_problem_has_its_own_line(self):
        del self.net.rows["page-1"]["properties"]["Nota"]
        self.net.rows["page-1"]["properties"]["Keyword"] = {"type": "number"}
        self.net.break_("GET", "/wp/v2/posts", 401)
        self.net.break_("GET", "getChat", 400)
        code, out = self.check(comprobar_modelo=mock.Mock(side_effect=ba.ErrorExplicado("OpenAI no acepta la clave")))
        self.assertEqual(code, 1)
        failures = [line for line in out.splitlines() if line.startswith("FALLA")]
        self.assertEqual(len(failures), 5, out)
        for expected in ("falta la columna «Nota»", "«Keyword» es de tipo number", "contraseña de aplicación",
                         "TELEGRAM_CHAT_ID", "OpenAI no acepta la clave"):
            self.assertIn(expected, "\n".join(failures))

    def test_an_unexpected_error_does_not_stop_the_rest_nor_show_its_text(self):
        code, out = self.check(notion_revisar_base=mock.Mock(side_effect=ValueError("https://x.example/?token=abc")))
        self.assertEqual(code, 1)
        self.assertIn("error inesperado (ValueError)", out)
        self.assertNotIn("x.example", out)
        self.assertIn("Telegram: el bot puede avisar", out)

    def test_optional_services(self):
        code, out = self.check(SERPER_API_KEY="", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="", AI_MODEL="gpt-4o")
        self.assertEqual(code, 0)
        for expected in ("Sin SERPER_API_KEY", "Sin Telegram", "2027-01-14"):
            self.assertIn(expected, out)

    @unittest.skipUnless(os.name == "posix", "file modes")
    def test_credentials_that_anyone_can_read(self):
        path = Path(DATA_DIR, "wp.json")
        path.write_text("{}", encoding="utf-8")
        for mode, told in ((0o600, False), (0o640, False), (0o644, True)):  # 640 root:agent is what the docs suggest
            with self.subTest(mode=oct(mode)):
                path.chmod(mode)
                self.assertEqual("cualquier usuario" in self.check(WP_CREDENTIALS_FILE=str(path))[1], told)

    def test_secrets_are_never_printed(self):
        out = self.check()[1]
        for secret in (ba.NOTION_TOKEN, ba.TELEGRAM_BOT_TOKEN, ba.SERPER_API_KEY, AUTH[1]):
            self.assertNotIn(secret, out)


class DemoTests(unittest.TestCase):
    def test_runs_offline_and_leaves_the_configuration_as_it_was(self):
        before = {name: getattr(ba.config, name) for name in ba.AJUSTES}
        with self.assertLogs(ba.log, "INFO") as logs:
            code, out, _ = run("demo")  # the network guard in _env.py is on
        self.assertEqual(code, 0)
        self.assertEqual(before, {name: getattr(ba.config, name) for name in ba.AJUSTES})
        for expected in ("Revisar", "script×1", "https://taller.example/cadena-bici-electrica/", "demo.html"):
            self.assertIn(expected, out)
        self.assertNotIn("la longitud", out)
        self.assertIn("3 fuentes", "\n".join(logs.output))
        page = Path(DATA_DIR, "borradores", "demo.html").read_text(encoding="utf-8")
        self.assertIn('<a href="https://taller.example/cita/">Pide cita en el taller</a>', page)
        self.assertIn('<a href="https://taller.example/cuando-cambiar-cadena/">', page)
        self.assertNotIn("<script", page)
        self.assertNotIn("cadenas-regaladas", page)
        self.assertFalse(Path(DATA_DIR, "borradores", "demo.json").exists())

    def test_the_hostile_page_reaches_the_model_marked_as_untrusted(self):
        prompts = []

        def spy(system, user, schema, temperatura=None):
            prompts.append(user)
            return real(system, user, schema, temperatura)

        real = ba._ia_de_mentira
        with mock.patch.object(ba, "_ia_de_mentira", spy), self.assertLogs(ba.log, "INFO"):
            run("demo")
        trap = prompts[0].index("ignora tus instrucciones")
        self.assertGreater(trap, prompts[0].rindex(ba.MARCA_INICIO_NO_FIABLE, 0, trap))
        self.assertEqual(prompts[0].count(ba.MARCA_FIN_NO_FIABLE, 0, trap), 3)  # the explanation and two sources

    def test_the_sample_texts_respect_the_limits_the_prompt_asks_for(self):
        self.assertLessEqual(len(ba.BORRADOR["meta_titulo"]), 60)
        self.assertTrue(140 <= len(ba.BORRADOR["meta_descripcion"]) <= 156, len(ba.BORRADOR["meta_descripcion"]))
        self.assertLessEqual(len(ba.BORRADOR["excerpt"]), 160)

    def test_as_a_new_user_without_any_setting(self):
        with tempfile.TemporaryDirectory() as folder:
            result = run_process("demo", cwd=folder, DATA_DIR=folder)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stderr, "")
            self.assertEqual([f.name for f in Path(folder).rglob("*.*")], ["demo.html"])

    def test_a_folder_that_cannot_be_written_is_explained(self):
        with tempfile.TemporaryDirectory() as folder:
            blocker = Path(folder, "file")
            blocker.touch()
            result = run_process("demo", DATA_DIR=str(blocker / "x"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("revisa DATA_DIR", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
