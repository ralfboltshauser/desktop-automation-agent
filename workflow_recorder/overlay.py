from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path


class RecorderOverlay:
    """Small always-on-top control strip."""

    def __init__(
        self,
        *,
        on_start: Callable[[], Path],
        on_stop: Callable[[], None],
    ) -> None:
        self._on_start = on_start
        self._on_stop = on_stop
        self._recording = False

        self.root = tk.Tk()
        self.root.title("Workflow recorder")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.configure(padx=10, pady=8)

        self.status = tk.StringVar(value="Idle — Start, narrate your work; each left-click saves a screenshot.")
        tk.Label(self.root, textvariable=self.status, wraplength=380, justify="left").pack(anchor="w")

        row = tk.Frame(self.root)
        row.pack(fill="x", pady=(8, 0))
        self.btn_start = tk.Button(row, text="Start recording", command=self._start)
        self.btn_start.pack(side="left", padx=(0, 6))
        self.btn_stop = tk.Button(row, text="Stop & analyze", command=self._stop, state="disabled")
        self.btn_stop.pack(side="left")

        self.root.update_idletasks()
        self.root.geometry("+40+40")

    def bounds(self) -> tuple[int, int, int, int] | None:
        self.root.update_idletasks()
        try:
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = self.root.winfo_width()
            h = self.root.winfo_height()
        except tk.TclError:
            return None
        if w <= 1 or h <= 1:
            return None
        return x, y, w, h

    def _start(self) -> None:
        if self._recording:
            return
        session_dir = self._on_start()
        self._recording = True
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.status.set(f"Recording… session: {session_dir.name}")
        self.root.update_idletasks()

    def _stop(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self.btn_stop.config(state="disabled")
        self.btn_start.config(state="disabled")
        self.status.set("Stopping… (Whisper + workflow model)")
        self.root.update_idletasks()
        self._on_stop()

    def run(self) -> None:
        self.root.mainloop()
