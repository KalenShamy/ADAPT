"""Progress reporting for long runs: callers pass a callback that takes one message."""

import sys
import time
from collections.abc import Callable
from typing import TextIO

type ProgressCallback = Callable[[str], None]

SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60


def no_progress(message: str) -> None:
    pass


def format_elapsed(seconds: float) -> str:
    minutes, whole_seconds = divmod(int(seconds), SECONDS_PER_MINUTE)
    hours, minutes = divmod(minutes, MINUTES_PER_HOUR)
    if hours:
        return f"{hours}h{minutes:02d}m{whole_seconds:02d}s"
    return f"{minutes}m{whole_seconds:02d}s"


class StreamProgress:
    """Writes each message to a stream, flushed at once, with the time since this reporter was made."""

    def __init__(self, stream: TextIO | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.stream = stream if stream is not None else sys.stderr
        self.clock = clock
        self.started = clock()

    def __call__(self, message: str) -> None:
        print(f"{message} [{format_elapsed(self.clock() - self.started)}]", file=self.stream, flush=True)


def report_step(progress: ProgressCallback, stage: str, position: int, total: int, label: str) -> None:
    progress(f"[{stage}] {position}/{total} {label}")
