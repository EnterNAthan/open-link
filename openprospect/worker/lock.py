"""One worker at a time. The OS releases the lock if the process dies."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class AlreadyRunning(Exception):
    pass


def _lock(descriptor: int) -> None:
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def worker_lock(path: Path) -> Iterator[None]:
    # Closing the file releases the lock on both systems.
    with open(path, "a") as handle:
        try:
            _lock(handle.fileno())
        except OSError as error:
            raise AlreadyRunning from error
        yield
