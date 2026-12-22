"""Configuración: todo por variables de entorno (o .env), nada escrito en el código."""

import json
import os

from dotenv import load_dotenv

from .secretos import registrar_secreto

load_dotenv()

# Carpeta del proyecto (la de blog_automation.py), no la del paquete.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NOTION_TOKEN = os.environ["NOTION_TOKEN"]
NOTION_VERSION = "2022-06-28"
ARTICULOS_DB_ID = os.environ["NOTION_ARTICULOS_DB_ID"]

OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
OPENAI_MAX_TOKENS = int(os.environ.get("OPENAI_MAX_TOKENS", "3500"))

SERPER_API_KEY = os.environ.get("SERPER_API_KEY", "")
SERP_NUM_RESULTADOS = int(os.environ.get("SERP_NUM_RESULTADOS", "3"))

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

WP_CREDENTIALS_FILE = os.environ.get("WP_CREDENTIALS_FILE", "wp_credentials.json")
# Lock junto al script, no en /tmp (predecible y escribible por cualquier usuario).
LOCK_FILE = os.path.join(BASE_DIR, ".blog_automation.lock")
DRY_RUN = os.environ.get("DRY_RUN", "true").lower() in ("1", "true", "yes")

for _secreto in (NOTION_TOKEN, OPENAI_API_KEY, SERPER_API_KEY, TELEGRAM_BOT_TOKEN):
    registrar_secreto(_secreto)

# Estado intermedio: el artículo ya se está generando (no lo vuelve a coger el cron).
ESTADO_EN_CURSO = "En curso"

# Mapa opcional dominio -> nombre de autor WP. Ej:
# AUTHOR_MAP_JSON='{"example.com":"Example Author"}'
try:
    AUTHOR_MAP = json.loads(os.environ.get("AUTHOR_MAP_JSON", "{}"))
except json.JSONDecodeError:
    AUTHOR_MAP = {}
