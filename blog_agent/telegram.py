"""Avisos por Telegram (opcionales)."""

import json
import os
import time

from . import config, red
from .secretos import log, redactar_secretos


def avisar_telegram(texto):
    """Manda un aviso. Nunca lanza: devuelve True/False.

    El token va en la URL (/bot<TOKEN>/) y requests lo repite en el texto de sus
    excepciones, así que de un fallo solo se loguea el tipo.
    """
    if not config.TELEGRAM_BOT_TOKEN:
        return False
    try:
        r = red.pedir(
            "post",
            f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
            repetible=False,
            json={"chat_id": config.TELEGRAM_CHAT_ID, "text": redactar_secretos(texto)[:4000]},
            timeout=15,
        )
    except Exception as e:
        log.warning("No pude avisar por Telegram (%s).", type(e).__name__)
        return False
    if r.status_code != 200:
        log.warning("Telegram respondió %s.", r.status_code)
        return False
    return True


def avisar_una_vez(texto, horas=24):
    """Para fallos que darían el mismo aviso en cada ejecución: como mucho uno al día.

    `horas` llega hasta una semana, que es lo que se recuerda un aviso.
    """
    texto = redactar_secretos(texto)
    fichero = os.path.join(config.DATA_DIR, ".avisos.json")
    ahora = time.time()
    try:
        with open(fichero, encoding="utf-8") as f:
            recientes = {t: cuando for t, cuando in json.load(f).items() if ahora - cuando < 7 * 86400}
    except (OSError, ValueError, AttributeError, TypeError):
        recientes = {}
    if ahora - recientes.get(texto, 0) < horas * 3600:
        return
    if avisar_telegram(texto):
        recientes[texto] = ahora
        try:
            with open(fichero, "w", encoding="utf-8") as f:
                json.dump(recientes, f, ensure_ascii=False)
        except OSError as e:
            log.warning("No pude apuntar el aviso en %s (%s).", fichero, type(e).__name__)
