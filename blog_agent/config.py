"""Configuración: todo por variables de entorno (o .env), nada escrito en el código.

Importar este módulo no falla aunque falte algo. `problemas()` lo dice todo de una
vez, y así `demo` y `comprobar` sirven antes de tener el .env completo.
"""

import json
import os

from dotenv import load_dotenv

from .secretos import registrar_secreto
from .urls import id_notion

load_dotenv()

_mal = []  # valores de .env que no se entienden
avisos = []  # se puede seguir, pero conviene saberlo


def _texto(nombre, defecto=""):
    return os.environ.get(nombre, "").strip() or defecto


def _entero(nombre, defecto, minimo=1):
    texto = _texto(nombre)
    if not texto:
        return defecto
    if texto.isdecimal() and int(texto) >= minimo:
        return int(texto)
    _mal.append(f"{nombre} tiene que ser un número entero, de {minimo} en adelante")
    return defecto


def _simular():
    """DRY_RUN solo se apaga con un «no» claro: ante la duda, no se toca WordPress."""
    texto = os.environ.get("DRY_RUN", "").strip().lower()
    if texto in ("false", "0", "no", "off"):
        return False
    if texto not in ("", "true", "1", "yes", "si", "sí", "on"):
        avisos.append(f"DRY_RUN={texto} no es true ni false: por si acaso, solo simulo.")
    return True


def _mapa_autores():
    texto = _texto("AUTHOR_MAP_JSON", "{}")
    try:
        mapa = json.loads(texto)
    except ValueError:
        mapa = None
    if isinstance(mapa, dict):
        return {str(web): str(autor) for web, autor in mapa.items() if autor}
    avisos.append("AUTHOR_MAP_JSON no es un objeto JSON válido: dejo el autor por defecto.")
    return {}


def _tarifa():
    """AI_PRECIO=2.5,0.25,15: dólares por millón de tokens de entrada, de caché y de salida."""
    texto = _texto("AI_PRECIO")
    if not texto:
        return None
    try:
        entrada, cache, salida = (float(n) for n in texto.split(","))
    except ValueError:
        _mal.append("AI_PRECIO son tres números separados por comas, como 2.5,0.25,15")
        return None
    return entrada, cache, salida


# Carpeta del proyecto (la de blog_automation.py), no la del paquete.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Lo que el agente escribe: lock, borradores guardados y costes. Aparte del código
# para que ese pueda ser de solo lectura para el usuario del cron.
DATA_DIR = os.path.normpath(os.path.join(BASE_DIR, _texto("DATA_DIR")))
# El lock no va en /tmp: es predecible y cualquier usuario puede escribir ahí.
LOCK_FILE = os.path.join(DATA_DIR, ".blog_automation.lock")

NOTION_TOKEN = _texto("NOTION_TOKEN")
NOTION_VERSION = "2022-06-28"
ARTICULOS_DB_ID = id_notion(_texto("NOTION_ARTICULOS_DB_ID"))

# nombre: (cómo se llama, variable de la clave, variable del modelo, modelo de serie)
PROVEEDORES = {
    "openai": ("OpenAI", "OPENAI_API_KEY", "OPENAI_MODEL", "gpt-5.4"),
    "anthropic": ("Anthropic", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "claude-opus-5-6"),
    "gemini": ("Gemini", "GEMINI_API_KEY", "GEMINI_MODEL", "gemini-3.8-flash"),
}
AI_PROVIDER = _texto("AI_PROVIDER", "openai").lower()
if AI_PROVIDER not in PROVEEDORES:
    _mal.append(f"AI_PROVIDER tiene que ser uno de estos: {', '.join(PROVEEDORES)}")
    AI_PROVIDER = "openai"
AI_NOMBRE, AI_VAR_CLAVE, AI_VAR_MODELO, _modelo_de_serie = PROVEEDORES[AI_PROVIDER]
AI_API_KEY = _texto(AI_VAR_CLAVE)
AI_MODEL = _texto(AI_VAR_MODELO, _modelo_de_serie)
# Tope de tokens de cada respuesta. En los modelos que razonan, lo que piensan también
# cuenta. OPENAI_MAX_TOKENS es el nombre que tenía hasta la 1.1.
AI_MAX_TOKENS = _entero("AI_MAX_TOKENS", _entero("OPENAI_MAX_TOKENS", 16000))
AI_EFFORT = _texto("AI_EFFORT").lower()  # vacío: el que traiga el modelo
ESFUERZOS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")  # cada modelo admite unos
if AI_EFFORT and AI_EFFORT not in ESFUERZOS:
    _mal.append(f"AI_EFFORT tiene que ser uno de estos: {', '.join(ESFUERZOS)}")
AI_PRECIO = _tarifa()  # manda sobre la tabla de costes.py

SERPER_API_KEY = _texto("SERPER_API_KEY")
SERP_NUM_RESULTADOS = _entero("SERP_NUM_RESULTADOS", 3, minimo=0)  # 0: sin investigar
SERP_PAIS = _texto("SERP_PAIS", "es")
SERP_IDIOMA = _texto("SERP_IDIOMA", "es")

TELEGRAM_BOT_TOKEN = _texto("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _texto("TELEGRAM_CHAT_ID")

WP_CREDENTIALS_FILE = _texto("WP_CREDENTIALS_FILE", "wp_credentials.json")
# Una ruta relativa vale desde la carpeta actual, como siempre, o desde la del proyecto.
if not os.path.exists(WP_CREDENTIALS_FILE):
    WP_CREDENTIALS_FILE = os.path.join(BASE_DIR, WP_CREDENTIALS_FILE)

DRY_RUN = _simular()

# Mapa opcional dominio -> nombre de autor WP. Ej:
# AUTHOR_MAP_JSON='{"example.com":"Example Author"}'
AUTHOR_MAP = _mapa_autores()

for _secreto in (
    NOTION_TOKEN, SERPER_API_KEY, TELEGRAM_BOT_TOKEN, *(_texto(p[1]) for p in PROVEEDORES.values())
):
    registrar_secreto(_secreto)

if bool(TELEGRAM_BOT_TOKEN) != bool(TELEGRAM_CHAT_ID):
    avisos.append("Con TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID a solas no puedo avisar: hacen falta los dos.")
    TELEGRAM_BOT_TOKEN = TELEGRAM_CHAT_ID = ""


def problemas():
    """Todo lo que impide trabajar, de una vez. Vacío si se puede empezar."""
    necesarias = {
        "NOTION_TOKEN": NOTION_TOKEN,
        "NOTION_ARTICULOS_DB_ID": ARTICULOS_DB_ID,
        AI_VAR_CLAVE: AI_API_KEY,
    }
    return [f"Falta {nombre} en .env" for nombre, valor in necesarias.items() if not valor] + _mal
