from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

import numpy as np

from .settings import Settings

log = logging.getLogger(__name__)

OnText = Callable[[str], None]


class WhisperEngine:
    """mlx-whisper wrapper. Lazy loads model on first transcribe call.

    A worker thread consumes audio chunks from `audio_queue`, runs transcribe,
    and forwards the resulting text to on_text. The dynamic prompt builder is
    invoked on every chunk to bias decoding toward upcoming script lines.
    """

    def __init__(
        self,
        settings: Settings,
        on_text: OnText,
        prompt_provider: Callable[[], str] | None = None,
    ) -> None:
        self.settings = settings
        self.on_text = on_text
        self.prompt_provider = prompt_provider or (lambda: "")
        self.audio_queue: queue.Queue[np.ndarray | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._mlx_whisper = None

    def _ensure_loaded(self) -> None:
        if self._mlx_whisper is not None:
            return
        import mlx_whisper  # heavy import — defer until first chunk
        self._mlx_whisper = mlx_whisper
        log.info("mlx-whisper module loaded; model=%s", self.settings.model)

    def _transcribe(self, audio: np.ndarray) -> str:
        self._ensure_loaded()
        prompt = self.prompt_provider() or None
        try:
            result = self._mlx_whisper.transcribe(
                audio,
                path_or_hf_repo=self.settings.model,
                language=self.settings.language,
                initial_prompt=prompt,
                condition_on_previous_text=True,
                fp16=True,
                verbose=None,
                # Scalar temperature disables the multi-temperature fallback
                # ladder. mlx-whisper is greedy-only (no beam search), so we
                # leave beam_size unset.
                temperature=self.settings.temperature,
            )
        except Exception:
            log.exception("mlx-whisper transcribe failed")
            return ""
        return (result.get("text") or "").strip()

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                chunk = self.audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if chunk is None:
                break
            if chunk.size < self.settings.sample_rate // 4:
                # skip <250ms slivers
                continue
            text = self._transcribe(chunk)
            if text:
                try:
                    self.on_text(text)
                except Exception:
                    log.exception("on_text handler raised")

    def submit(self, chunk: np.ndarray) -> None:
        self.audio_queue.put(chunk)

    def start(self) -> None:
        if self._worker is not None:
            return
        self._stop.clear()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True, name="asr-worker")
        self._worker.start()

    def stop(self) -> None:
        self._stop.set()
        self.audio_queue.put(None)
        if self._worker is not None:
            self._worker.join(timeout=2.0)
            self._worker = None

    def warmup(self) -> None:
        """Load the model now (off the main thread) to avoid cold-start latency
        on the first real chunk."""
        threading.Thread(target=self._ensure_loaded, daemon=True, name="asr-warmup").start()
