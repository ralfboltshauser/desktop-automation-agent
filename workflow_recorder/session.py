from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pynput import mouse

from workflow_recorder.audio import AudioRecorder
from workflow_recorder.screenshot import capture_click_region


@dataclass
class ClickEvent:
    index: int
    t_offset_ms: int
    x: int
    y: int
    button: str
    image: str


class RecordingSession:
    """Coordinates mic capture, global clicks, and filesystem layout for one run."""

    def __init__(
        self,
        root_dir: Path,
        overlay_bounds: Callable[[], tuple[int, int, int, int] | None],
    ) -> None:
        self.root_dir = root_dir
        self._overlay_bounds = overlay_bounds
        self._lock = threading.Lock()
        self._started_at: float | None = None
        self._audio: AudioRecorder | None = None
        self._mouse_listener: mouse.Listener | None = None
        self._click_events: list[ClickEvent] = []
        self._next_index = 1
        self._session_dir: Path | None = None

    @property
    def session_dir(self) -> Path | None:
        return self._session_dir

    def _inside_overlay(self, x: int, y: int) -> bool:
        bounds = self._overlay_bounds()
        if not bounds:
            return False
        ox, oy, ow, oh = bounds
        return ox <= x < ox + ow and oy <= y < oy + oh

    def _on_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        if not pressed or self._started_at is None or self._session_dir is None:
            return
        if self._inside_overlay(x, y):
            return
        if button != mouse.Button.left:
            return
        with self._lock:
            idx = self._next_index
            self._next_index += 1
            t_off = int((time.perf_counter() - self._started_at) * 1000)
        rel = f"screenshots/{idx:04d}_t{t_off}ms.png"
        out = self._session_dir / rel
        try:
            capture_click_region(x, y, out)
        except Exception:
            return
        ev = ClickEvent(
            index=idx,
            t_offset_ms=t_off,
            x=x,
            y=y,
            button=str(button),
            image=rel,
        )
        with self._lock:
            self._click_events.append(ev)
            meta_path = self._session_dir / "events.jsonl"
            with meta_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(ev)) + "\n")

    def start(self) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self._session_dir = (self.root_dir / stamp).resolve()
        self._session_dir.mkdir(parents=True, exist_ok=True)
        (self._session_dir / "screenshots").mkdir(exist_ok=True)
        (self._session_dir / "events.jsonl").write_text("", encoding="utf-8")
        self._click_events = []
        self._next_index = 1
        self._started_at = time.perf_counter()
        self._audio = AudioRecorder()
        self._audio.start()
        self._mouse_listener = mouse.Listener(on_click=self._on_click)
        self._mouse_listener.start()
        return self._session_dir

    def stop(self) -> dict[str, Any]:
        if self._mouse_listener:
            self._mouse_listener.stop()
            self._mouse_listener.join(timeout=3)
            self._mouse_listener = None
        audio_path = None
        if self._session_dir and self._audio:
            audio_path = self._audio.stop(self._session_dir / "audio.wav")
            self._audio = None
        self._started_at = None
        events: list[ClickEvent]
        with self._lock:
            events = list(self._click_events)
        return {
            "session_dir": str(self._session_dir) if self._session_dir else None,
            "audio_path": str(audio_path) if audio_path else None,
            "clicks": [asdict(e) for e in events],
        }
