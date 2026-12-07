from __future__ import annotations

import contextvars
import json
import sys
from pathlib import Path
from typing import Any


class ProgressReporter:
    """Emits single-line JSON progress events to stdout for GUI frontends."""

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled

    def _emit(self, payload: dict[str, Any]) -> None:
        if not self.enabled:
            return
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    def stage(self, stage: str, message: str) -> None:
        self._emit({"type": "stage", "stage": stage, "message": message})

    def progress(self, stage: str, current: int, total: int) -> None:
        percent = round((current / total) * 100.0, 2) if total > 0 else 0.0
        self._emit({
            "type": "progress",
            "stage": stage,
            "current": current,
            "total": total,
            "percent": min(100.0, max(0.0, percent)),
        })

    def done(self, output: Path | str | None = None, message: str = "Concluído") -> None:
        payload: dict[str, Any] = {"type": "done", "message": message}
        if output is not None:
            payload["output"] = str(output)
        self._emit(payload)

    def temp_file(self, path: Path | str) -> None:
        self._emit({"type": "temp_file", "path": str(path)})

    def error(self, message: str) -> None:
        self._emit({"type": "error", "message": message})


_ACTIVE_REPORTER: contextvars.ContextVar[ProgressReporter] = contextvars.ContextVar(
    "burn_progress_reporter",
    default=ProgressReporter(enabled=False),
)


def get_reporter() -> ProgressReporter:
    return _ACTIVE_REPORTER.get()


def set_reporter(reporter: ProgressReporter) -> contextvars.Token[ProgressReporter]:
    return _ACTIVE_REPORTER.set(reporter)
