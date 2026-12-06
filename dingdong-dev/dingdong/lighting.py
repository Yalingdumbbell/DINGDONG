"""Interaction colours shared by the dialogue and H60 serial owner."""
from pathlib import Path
import os
import tempfile
import time
import warnings


IDLE = (255, 192, 80)
CORRECT = (155, 255, 170)
TRACKING = (255, 105, 20)
COLOURS = {"idle": IDLE, "correct": CORRECT, "tracking": TRACKING}
STATE_TTL = 2.0


class LightState:
    def __init__(self, path):
        self.path = Path(path)
        self.last = None
        self.next_refresh = 0.0
        self.retry_after = 0.0

    def publish(self, state, now):
        if now < self.retry_after or (state == self.last and now < self.next_refresh):
            return
        try:
            self._write(state)
        except OSError as exc:
            self.retry_after = now + 5.0
            warnings.warn(f"Unable to publish H60 lighting state: {exc}", RuntimeWarning)
            return
        self.last = state
        self.next_refresh = now + 0.5

    def _write(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".rgb-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="ascii") as output:
                output.write(state + "\n")
            os.replace(temporary, self.path)
        finally:
            Path(temporary).unlink(missing_ok=True)


def read_colour(path):
    try:
        with Path(path).open(encoding="ascii") as stream:
            if time.time() - os.fstat(stream.fileno()).st_mtime <= STATE_TTL:
                return COLOURS.get(stream.read(32).strip(), IDLE)
    except (OSError, UnicodeError):
        pass
    return IDLE
