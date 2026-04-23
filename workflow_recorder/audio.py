from __future__ import annotations

import threading
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd


class AudioRecorder:
    """Captures mono PCM from the default microphone until stopped."""

    def __init__(self, sample_rate: int = 16_000, blocksize: int = 1024) -> None:
        self.sample_rate = sample_rate
        self.blocksize = blocksize
        self._chunks: list[np.ndarray] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_error: Exception | None = None

    def _run(self) -> None:
        self._chunks = []
        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                blocksize=self.blocksize,
            ) as stream:
                while not self._stop.is_set():
                    data, overflowed = stream.read(self.blocksize)
                    if overflowed:
                        pass
                    if data.size:
                        self._chunks.append(data.copy())
        except Exception as exc:  # pragma: no cover - hardware dependent
            self._last_error = exc

    def start(self) -> None:
        self._last_error = None
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self, out_path: Path) -> Path | None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=8)
        if self._last_error:
            raise self._last_error
        if not self._chunks:
            return None
        audio = np.concatenate(self._chunks, axis=0)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio.tobytes())
        return out_path
