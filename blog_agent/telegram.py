"""Avisos por Telegram."""

import requests

from . import config
from .secretos import log, redactar_secretos


def avisar_telegram(texto):
    """Manda un aviso. Nunca lanza: devuelve True/False.

    El token va en la URL (/bot<TOKEN>/) y requests lo repite en el texto de sus
    excepciones, así que de un fallo solo se loguea el tipo.
    """
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        r = requests.post(
            url, json={"chat_id": config.TELEGRAM_CHAT_ID, "text": redactar_secretos(texto)[:4000]}, timeout=15
        )
    except Exception as e:
        log.warning("No pude avisar por Telegram (%s).", type(e).__name__)
        return False
    if r.status_code != 200:
        log.warning("Telegram respondió %s.", r.status_code)
        return False
    return True
