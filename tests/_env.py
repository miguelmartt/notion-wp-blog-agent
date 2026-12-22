"""Offline test environment for the blog_agent package.

- Dummy env vars (always overridden: tests never see real secrets).
- Stubs for python-dotenv / openai when they are not installed, and for
  fcntl on non-POSIX dev machines (the agent itself targets Linux).
- Network guard: any real DNS lookup or socket connection raises.
- ``ba``: the whole package behind one name (see ``_Package``).

Import it before blog_agent: ``from _env import ba``.
"""

import importlib
import os
import pkgutil
import socket
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TELEGRAM_TOKEN = "123456789:AAH-test_token-value"
OPENAI_KEY = "sk-test-0123456789abcdef"

os.environ.update(
    {
        "NOTION_TOKEN": "secret_testtesttesttesttesttest1234",
        "NOTION_ARTICULOS_DB_ID": "db-test",
        "OPENAI_API_KEY": OPENAI_KEY,
        "OPENAI_MODEL": "gpt-test",
        "SERPER_API_KEY": "serper-test-key-0123456789",
        "TELEGRAM_BOT_TOKEN": TELEGRAM_TOKEN,
        "TELEGRAM_CHAT_ID": "42",
        "WP_CREDENTIALS_FILE": str(ROOT / "tests" / "missing-wp-credentials.json"),
        "DRY_RUN": "false",
        "AUTHOR_MAP_JSON": '{"client.example": "Client Author"}',
    }
)


def _stub(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module


try:
    import dotenv  # noqa: F401
except ImportError:
    _stub("dotenv", load_dotenv=lambda *a, **k: False)

try:
    import openai  # noqa: F401
except ImportError:

    class _OpenAI:
        def __init__(self, *args, **kwargs):
            def _blocked(*a, **k):
                raise RuntimeError("OpenAI is not reachable from tests")

            self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=_blocked))

    _stub("openai", OpenAI=_OpenAI)

try:
    import fcntl  # noqa: F401

    HAS_FCNTL = True
except ImportError:
    HAS_FCNTL = False

    def _flock(*args, **kwargs):
        raise OSError("fcntl.flock is not available on this platform")

    _stub("fcntl", LOCK_EX=2, LOCK_NB=4, LOCK_UN=8, flock=_flock)


def _no_network(*args, **kwargs):
    raise RuntimeError("network access attempted during tests")


socket.getaddrinfo = _no_network
socket.socket.connect = _no_network
socket.socket.connect_ex = _no_network

import blog_agent  # noqa: E402

MODULES = [
    importlib.import_module(f"blog_agent.{info.name}")
    for info in pkgutil.iter_modules(blog_agent.__path__)
    if info.name != "__main__"
]


class _Package:
    """The package seen as a single module, so tests don't care who owns a name.

    Reading ``ba.X`` finds X in the module that defines it. Setting it (mock.patch
    included) sets it in every module that has it, imported copies too.
    """

    __file__ = str(ROOT / "blog_automation.py")

    def __init__(self):
        self.__dict__["_removed"] = {}

    @staticmethod
    def _owners(name):
        return [module for module in MODULES if name in vars(module)]

    def __getattr__(self, name):
        for module in self._owners(name):
            return getattr(module, name)
        raise AttributeError(f"no module of blog_agent defines {name!r}")

    def __setattr__(self, name, value):
        owners = self._owners(name) or self._removed.pop(name, [])
        if not owners:
            raise AttributeError(f"no module of blog_agent defines {name!r}")
        for module in owners:
            setattr(module, name, value)

    def __delattr__(self, name):  # mock.patch restores with delattr + setattr
        self._removed[name] = self._owners(name)
        for module in self._removed[name]:
            delattr(module, name)


ba = _Package()

__all__ = ["ba", "HAS_FCNTL", "OPENAI_KEY", "TELEGRAM_TOKEN"]
