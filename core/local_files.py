"""Atomic publication of local scanner and report files on Windows."""

import os
import time


def replace_file(source, target):
    """Retry briefly when Windows readers deny deletion of the destination."""
    delays = (0.02, 0.05, 0.1, 0.2, 0.4)
    for delay in delays:
        try:
            os.replace(source, target)
            return
        except PermissionError as error:
            if getattr(error, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)
    os.replace(source, target)
