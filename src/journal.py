"""Activity records that survive a crash of the program or of the operating system.

Author: Oliver Pecka, school project, AI used for assistance
"""

import datetime
import os
from pathlib import Path

RUNS_FOLDER = Path(__file__).resolve().parent.parent / "runs"


class Journal:
    """One file with one writer. Every thread and process has its own, so no lock is needed."""

    def __init__(self, folder, name):
        self.path = folder / f"{name}.log"

    def write(self, event):
        """Add one line with the time, the writer and the event.

        flush moves the text from Python to the operating system and fsync from the
        operating system to the disk. Without them the last lines would be lost in a crash.
        """
        time = datetime.datetime.now().isoformat(sep=" ", timespec="milliseconds")
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(f"{time} | {self.path.stem} | pid {os.getpid()} | {event}\n")
            file.flush()
            os.fsync(file.fileno())


def read_run(folder):
    """Lines from all journals of one run in the order in which they happened.

    Every line starts with its time, so sorting the text also sorts the events.
    """
    lines = []
    for path in folder.glob("*.log"):
        lines += path.read_text(encoding="utf-8", errors="replace").splitlines()
    return sorted(lines)
