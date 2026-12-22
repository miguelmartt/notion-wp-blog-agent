"""Una sola ejecución a la vez."""

import os

from . import config
from .errores import ErrorConfiguracion
from .secretos import log

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

_lock_fd = None


def _reservar(fd):
    """True si el lock es nuestro, False si ya lo tiene otra ejecución."""
    try:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except (BlockingIOError, PermissionError):
        return False
    return True


def acquire_lock():
    """Evita dos ejecuciones solapadas de cron.

    El sistema suelta el lock cuando el proceso termina, también si revienta
    (no quedan locks huérfanos).
    """
    global _lock_fd
    try:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        fd = os.open(config.LOCK_FILE, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as e:
        raise ErrorConfiguracion(
            f"No puedo escribir en {config.DATA_DIR} ({type(e).__name__}): revisa DATA_DIR y sus permisos"
        ) from e
    try:
        libre = _reservar(fd)
    except Exception:
        os.close(fd)
        raise
    if not libre:
        os.close(fd)
        log.warning("Otra ejecución en curso (lock %s), salgo.", config.LOCK_FILE)
        return False
    _lock_fd = fd  # abierto hasta que acabe el proceso
    return True
