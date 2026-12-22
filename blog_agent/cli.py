"""Línea de comandos. Sin argumentos hace lo de siempre: generar los pendientes."""

import argparse
import sys

from . import __version__, config, costes
from .errores import ErrorConfiguracion
from .secretos import redactar_secretos

_ORDENES = """órdenes:
  procesar    genera los artículos pendientes (es lo que hace si no dices nada)
  comprobar   revisa la configuración y las conexiones, sin gastar ni escribir nada
  demo        enseña el resultado con datos de ejemplo: sin credenciales y sin red
  costes      lo gastado en IA, por mes y cliente

código de salida: 0 si todo ha ido bien, 1 si algo ha fallado, 2 si falta configuración"""


def _positivo(texto):
    if not texto.isdecimal() or int(texto) < 1:
        raise argparse.ArgumentTypeError("tiene que ser un número de 1 en adelante")
    return int(texto)


def _no_vacio(texto):
    """`--articulo "$X"` con X sin valor no puede acabar procesando todos."""
    if not texto.strip():
        raise argparse.ArgumentTypeError("está vacío")
    return texto


def _parser():
    parser = argparse.ArgumentParser(
        prog="blog_automation.py",
        description="Artículos pendientes de Notion → borradores en WordPress. Nunca publica.",
        epilog=_ORDENES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "orden", nargs="?", default="procesar", choices=["procesar", "comprobar", "demo", "costes"],
        metavar="orden", help="qué hacer (abajo)",
    )
    parser.add_argument(
        "--articulo", type=_no_vacio, metavar="ENLACE", help="procesa solo ese artículo: su enlace de Notion o su id"
    )
    parser.add_argument("--limite", type=_positivo, metavar="N", help="como mucho N artículos en esta ejecución")
    parser.add_argument("--dry-run", action="store_true", help="simula aunque .env diga DRY_RUN=false")
    parser.add_argument("--regenerar", action="store_true", help="no usa el borrador guardado: vuelve a pagar")
    parser.add_argument("--version", action="version", version=f"notion-wp-blog-agent {__version__}")
    return parser


def main(argv=None):
    """Devuelve el código de salida."""
    for salida in (sys.stdout, sys.stderr):
        if hasattr(salida, "reconfigure"):  # consolas que no tienen todos los caracteres
            salida.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    if args.dry_run:
        config.DRY_RUN = True
    if args.orden == "costes":
        print(costes.resumen())
        return 0
    try:
        if args.orden == "demo":
            from . import demo

            demo.ejecutar()
            return 0
        if args.orden == "comprobar":
            from . import comprobar

            return 0 if comprobar.ejecutar() else 1
        from . import flujo

        return 0 if flujo.procesar(args.articulo, args.limite, args.regenerar) else 1
    except ErrorConfiguracion as e:
        print(redactar_secretos(e), file=sys.stderr)
        print("Para revisarlo todo: python blog_automation.py comprobar", file=sys.stderr)
        return 2
