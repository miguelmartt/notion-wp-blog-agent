"""Lo que cuesta cada artículo, a partir de los tokens que devuelve la propia API."""

import json
import os
import re
from collections import defaultdict
from datetime import date, datetime

from . import config
from .secretos import log

# Dólares por millón de tokens: entrada, entrada en caché y salida. Precio de lista de
# cada proveedor el 2026-12-22, sin impuestos. Si el tuyo es otro, usa AI_PRECIO.
PRECIOS = {
    "gpt-6.3-astra": (8, 0.40, 40),
    "gpt-6.2-astra": (8, 0.40, 40),
    "gpt-6-astra": (10, 1, 50),
    "gpt-6.2-sol": (2, 0.10, 10),
    "gpt-6.1-sol": (2, 0.10, 10),
    "gpt-6-sol": (2, 0.20, 10),
    "gpt-6.1-terra": (1, 0.05, 5),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-5.6-sol": (5, 0.50, 30),
    "gpt-5.6-terra": (2, 0.20, 12),
    "gpt-5.6-luna": (0.20, 0.02, 1.20),
    "gpt-5.5": (5, 0.50, 30),
    "gpt-5.4": (2.50, 0.25, 15),
    "gpt-5.4-mini": (0.75, 0.075, 4.50),
    "gpt-5.4-nano": (0.20, 0.02, 1.25),
    "gpt-5.2": (1.75, 0.175, 14),
    "gpt-5.1": (1.25, 0.125, 10),
    "gpt-4.1": (2, 0.50, 8),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
    "gpt-4o": (2.50, 1.25, 10),
    "gpt-4o-mini": (0.15, 0.075, 0.60),
    "claude-opus-5-6": (4, 0.20, 20),
    "claude-opus-5-5": (4, 0.20, 20),
    "claude-opus-5": (5, 0.50, 25),
    "claude-sonnet-5-6": (2, 0.10, 10),
    "claude-sonnet-5-5": (2, 0.10, 10),
    "claude-sonnet-5": (2, 0.20, 10),
    "claude-sonnet-4-6": (3, 0.30, 15),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "claude-haiku-4-5": (1, 0.10, 5),
    "claude-fable-5-2": (8, 0.20, 40),
    "gemini-4-carbon": (4, 0.20, 20),
    "gemini-4-neon": (3, 0.15, 15),
    "gemini-4-hydrogen": (1.50, 0.075, 7.50),
    "gemini-3.8-flash": (0.75, 0.075, 3.75),
    "gemini-3.6-flash": (0.75, 0.075, 3.75),
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50),
    "gemini-3.1-flash-lite": (0.25, 0.025, 1.50),
}
# Cambios ya anunciados: desde qué día valen.
PRECIOS_NUEVOS = {
    "gemini-3.8-flash": ("2027-01-01", (1.50, 0.15, 7.50)),
    "gemini-3.6-flash": ("2027-01-01", (1.50, 0.15, 7.50)),
}
# Modelos con fecha de apagado anunciada por su proveedor (consultado el 2026-12-22).
RETIRADAS = {
    "gpt-5": "2026-12-11",
    "gpt-4o": "2027-01-14",
    "gpt-4o-mini": "2027-01-14",
    "gpt-4.1": "2027-01-14",
    "gpt-4.1-mini": "2027-01-14",
    "gpt-5.1": "2027-04-01",
    "gpt-5.4-nano": "2027-04-01",
}


def _sin_fecha(modelo):
    """gpt-5.4-2026-03-05 y claude-haiku-4-5-20251001 son el mismo modelo que sin la fecha."""
    return re.sub(r"-(\d{4}-\d{2}-\d{2}|\d{8})$", "", str(modelo or "").lower())


def precio(modelo):
    """(entrada, caché, salida) en dólares por millón de tokens, o None si no se sabe."""
    if config.AI_PRECIO:
        return config.AI_PRECIO
    modelo = _sin_fecha(modelo)
    desde, nuevo = PRECIOS_NUEVOS.get(modelo, ("9999", None))
    return nuevo if date.today().isoformat() >= desde else PRECIOS.get(modelo)


def aviso_retirada(modelo):
    """Frase si el proveedor ha anunciado que apaga ese modelo; vacío si no."""
    cuando = RETIRADAS.get(_sin_fecha(modelo))
    if not cuando:
        return ""
    verbo = "dejó" if cuando <= date.today().isoformat() else "deja"
    return f"{modelo} {verbo} de funcionar el {cuando}: elige otro en {config.AI_VAR_MODELO}"


class Gasto:
    """Tokens y dólares de un artículo: suma todas las llamadas a la IA."""

    def __init__(self):
        self.modelo = ""
        self.entrada = self.cache = self.salida = 0
        self.dolares = 0.0  # None si no se conoce el precio

    def sumar(self, modelo, entrada, cache, salida):
        """`entrada` sin lo que ha salido de la caché; `salida` con lo que el modelo ha pensado."""
        self.modelo = modelo
        self.entrada += entrada
        self.cache += cache
        self.salida += salida
        tarifa = precio(modelo)
        if tarifa is None or self.dolares is None:
            self.dolares = None
        else:
            self.dolares += (entrada * tarifa[0] + cache * tarifa[1] + salida * tarifa[2]) / 1e6

    def __str__(self):
        tokens = self.entrada + self.cache + self.salida
        if not tokens:
            return ""
        cuanto = f"{miles(tokens)} tokens" if self.dolares is None else dinero(self.dolares)
        return f"{cuanto} ({self.modelo})"


def dinero(dolares):
    decimales = 2 if dolares >= 1 else 3
    return "menos de 0,001 $" if 0 < dolares < 0.0005 else f"{dolares:.{decimales}f} $".replace(".", ",")


def miles(n):
    return f"{n:,}".replace(",", ".")


actual = Gasto()


def empezar():
    global actual
    actual = Gasto()
    return actual


def _fichero():
    return os.path.join(config.DATA_DIR, "costes.jsonl")


def apuntar(cliente, articulo, gasto):
    """Añade el artículo al historial que resume la orden `costes`."""
    if not (gasto.entrada or gasto.cache or gasto.salida):
        return
    linea = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "cliente": cliente,
        "articulo": articulo,
        "modelo": gasto.modelo,
        "entrada": gasto.entrada,
        "cache": gasto.cache,
        "salida": gasto.salida,
        "dolares": None if gasto.dolares is None else round(gasto.dolares, 6),
    }
    try:
        with open(_fichero(), "a", encoding="utf-8") as f:
            f.write(json.dumps(linea, ensure_ascii=False) + "\n")
    except OSError as e:
        log.warning("No pude apuntar el coste en %s (%s).", _fichero(), type(e).__name__)


def resumen():
    """Texto con lo gastado por mes y cliente."""
    totales = defaultdict(lambda: [0, 0.0, 0])  # artículos, dólares, artículos sin precio
    try:
        with open(_fichero(), encoding="utf-8") as f:
            for linea in f:
                try:
                    d = json.loads(linea)
                    fila = totales[d["fecha"][:7], d["cliente"]]
                    fila[0] += 1
                    fila[1] += d["dolares"] or 0
                    fila[2] += d["dolares"] is None
                except (ValueError, KeyError, TypeError):
                    continue  # línea a medias: se apagó la máquina al escribirla
    except FileNotFoundError:
        pass
    if not totales:
        return "Todavía no hay costes apuntados: se guardan al generar cada artículo."
    ancho = max(len(cliente) for _, cliente in totales)
    lineas = [f"{'Mes':<9}{'Cliente':<{ancho + 2}}{'Artículos':>9}{'IA':>12}{'Por artículo':>15}"]
    for (mes, cliente), (articulos, dolares, sin_precio) in sorted(totales.items()):
        con_precio = articulos - sin_precio
        media = dinero(dolares / con_precio) if con_precio else "-"
        total = dinero(dolares) if con_precio else "-"
        lineas.append(f"{mes:<9}{cliente:<{ancho + 2}}{articulos:>9}{total:>12}{media:>15}")
    if any(fila[2] for fila in totales.values()):
        lineas.append("Hay artículos sin precio conocido: pon el de tu modelo en AI_PRECIO.")
    return "\n".join(lineas)
