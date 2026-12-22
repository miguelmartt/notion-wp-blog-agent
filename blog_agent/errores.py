"""Errores con un mensaje que se puede enseñar."""


class ErrorExplicado(Exception):
    """Fallo cuyo texto escribimos nosotros: vale para Notion, Telegram y la consola.

    El de cualquier otra excepción puede llevar URLs con tokens, así que de esas
    solo se enseña el tipo.

    `detiene`: no es cosa del artículo (clave mala, sin saldo...). Los demás darían
    el mismo error, así que la ejecución se para.
    `temporal`: no hay que tocar el artículo y reintentarlo no cuesta. Vuelve a
    Pendiente y lo coge la siguiente ejecución.
    """

    def __init__(self, mensaje, detiene=False, temporal=False):
        super().__init__(mensaje)
        self.detiene = detiene
        self.temporal = temporal


class ErrorConfiguracion(ErrorExplicado):
    """Falta algo en .env o en wp_credentials.json: no se puede ni empezar."""
