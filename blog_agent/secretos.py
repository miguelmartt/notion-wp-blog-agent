"""Redacción de secretos (logs, Notion y Telegram) y configuración del log."""

import logging
import re
import sys

_SECRETOS = set()
_PATRONES_SECRETOS = (
    # URL de la API de Telegram: https://api.telegram.org/bot<TOKEN>/...
    (re.compile(r"bot\d+:[\w-]+"), "bot<redactado>"),
    (re.compile(r"(?i)\bbearer\s+[\w.~+/=-]+"), "Bearer <redactado>"),
    (re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/=]{8,}"), "Basic <redactado>"),
    # Claves de OpenAI y Anthropic (sk-..., sk-ant-...), de Google (AIza...) y
    # tokens de Notion (secret_..., ntn_...).
    (re.compile(r"\bsk-[\w-]{8,}"), "sk-<redactado>"),
    (re.compile(r"\bAIza[\w-]{20,}"), "AIza<redactado>"),
    (re.compile(r"\b(?:secret|ntn)_[A-Za-z0-9]{16,}"), "<redactado>"),
    # api_key=..., "X-API-KEY": "...", token: ..., password=...
    (
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|token|password|app_password|secret)"
            r"(\W{0,3}[:=]\W{0,3})[^\s\"'&,;}]+"
        ),
        r"\1\2<redactado>",
    ),
)


def registrar_secreto(valor):
    """Añade un valor concreto (token, clave, contraseña) a la lista de redacción."""
    valor = str(valor or "").strip()
    if len(valor) >= 8:
        _SECRETOS.add(valor)


def redactar_secretos(texto):
    """Quita tokens y claves de un texto antes de loguearlo o mandarlo a Notion/Telegram."""
    texto = "" if texto is None else str(texto)
    for secreto in sorted(_SECRETOS, key=len, reverse=True):
        texto = texto.replace(secreto, "<redactado>")
    for patron, reemplazo in _PATRONES_SECRETOS:
        texto = patron.sub(reemplazo, texto)
    return texto


class FormateadorRedactado(logging.Formatter):
    """Formatter que pasa cada línea (traza incluida) por redactar_secretos."""

    def format(self, record):
        return redactar_secretos(super().format(record))


_log_handler = logging.StreamHandler(sys.stdout)
_log_handler.setFormatter(FormateadorRedactado("%(asctime)s %(levelname)s %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_log_handler])
log = logging.getLogger("blog automation")
