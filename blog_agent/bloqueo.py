"""Una sola ejecución a la vez."""

import fcntl
import os

from . import config
from .secretos import log

_lock_fd = None


def acquire_lock():
    """Evita dos ejecuciones solapadas de cron.

    flock sobre un fichero junto al script: el kernel suelta el lock cuando el
    proceso termina, también si revienta (no quedan locks huérfanos).
    """
    global _lock_fd
    fd = os.open(config.LOCK_FILE, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        log.warning("Otra ejecución en curso (lock %s), salgo.", config.LOCK_FILE)
        return False
    except Exception:
        os.close(fd)
        raise
    _lock_fd = fd  # abierto hasta que acabe el proceso
    return True
