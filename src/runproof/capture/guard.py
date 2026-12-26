"""Keep recording failures away from the application."""

from __future__ import annotations

import sys
import threading
import time
import warnings


class RunProofWarning(RuntimeWarning):
    """A sanitized, rate-limited report that some evidence was not recorded."""


class Guard:
    """Convert internal failures to a warning at most once per ``interval`` seconds and kind."""

    def __init__(self, strict: bool, interval: float = 60.0) -> None:
        self.strict = strict
        self._interval = interval
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def report(self, action: str, exc: BaseException | None = None) -> None:
        """``action`` is a fixed phrase. Exception text is never included because it may hold user data."""
        now = time.monotonic()
        with self._lock:
            previous = self._last.get(action)
            if previous is not None and now - previous < self._interval:
                return
            self._last[action] = now
        suffix = f" ({type(exc).__name__})" if exc is not None else ""
        message = f"RunProof could not {action}{suffix}. The application is unaffected."
        try:
            warnings.warn(message, RunProofWarning, stacklevel=2)
        except RunProofWarning:
            # The application turned warnings into errors. Do not raise into its code path.
            print(message, file=sys.stderr)
