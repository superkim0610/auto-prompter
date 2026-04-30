from __future__ import annotations

import json
import logging
import threading
from typing import Any

from .asr import WhisperEngine
from .audio import AudioCapture
from .matcher import ScriptMatcher
from .script import ScriptValidationError, parse_script
from .settings import Settings

log = logging.getLogger(__name__)


class JsApi:
    """Bridge exposed to the pywebview frontend as `window.pywebview.api`.

    Methods called from JavaScript run synchronously in pywebview's bridge
    thread; they return immediately and JS receives the value via a Promise.
    Background audio/ASR threads push UI updates by calling
    `window.evaluate_js(...)` without a callback (fire-and-forget) — this is
    the documented safe pattern for cross-thread JS pushes (issue #906).
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.window = None
        self.matcher: ScriptMatcher | None = None
        self.audio: AudioCapture | None = None
        self.asr: WhisperEngine | None = None
        self._lock = threading.Lock()
        self._running = False

    def bind_window(self, window) -> None:
        self.window = window

    # ---------- Python → JS push helpers ----------

    def _push_js(self, js: str) -> None:
        if self.window is None:
            return
        try:
            self.window.evaluate_js(js)
        except Exception:
            log.exception("evaluate_js failed: %s", js[:120])

    def _push_line(self, idx: int) -> None:
        self._push_js(f"window.setLineIndex && window.setLineIndex({idx});")

    def _push_status(self, status: str) -> None:
        self._push_js(f"window.setStatus && window.setStatus({json.dumps(status)});")

    def _push_error(self, msg: str) -> None:
        self._push_js(f"window.setError && window.setError({json.dumps(msg)});")

    def _push_vad_state(self, active: bool) -> None:
        self._push_js(
            f"window.setVadState && window.setVadState({'true' if active else 'false'});"
        )

    def _push_live_text(self, text: str) -> None:
        self._push_js(f"window.setLiveText && window.setLiveText({json.dumps(text)});")

    # ---------- Pipeline wiring ----------

    def _build_prompt(self) -> str:
        if self.matcher is None:
            return ""
        return " ".join(self.matcher.context_lines(look_ahead=2))

    def _on_asr_text(self, text: str) -> None:
        self._push_live_text(text)
        if self.matcher is None:
            return
        self.matcher.update(text)

    def _on_advance(self, idx: int) -> None:
        self._push_line(idx)

    def _on_audio_chunk(self, chunk) -> None:
        if self.asr is not None:
            self.asr.submit(chunk)

    # ---------- JS-callable methods ----------

    def load_script(self, json_text: str) -> dict[str, Any]:
        try:
            script = parse_script(json_text)
        except ScriptValidationError as e:
            return {"ok": False, "error": str(e)}

        with self._lock:
            self.matcher = ScriptMatcher(
                script, threshold=self.settings.threshold, on_advance=self._on_advance
            )
        return {"ok": True, "script": script.to_frontend_dict(), "idx": 0}

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._running:
                return {"ok": True, "running": True}
            if self.matcher is None:
                return {"ok": False, "error": "Load a script first."}
            try:
                self.asr = WhisperEngine(
                    self.settings,
                    on_text=self._on_asr_text,
                    prompt_provider=self._build_prompt,
                )
                self.asr.start()
                self.asr.warmup()

                self.audio = AudioCapture(
                    self.settings,
                    on_chunk=self._on_audio_chunk,
                    on_vad_state=self._push_vad_state,
                )
                self.audio.start()
                self._running = True
            except Exception as e:
                log.exception("start failed")
                self._teardown()
                return {"ok": False, "error": f"Failed to start: {e}"}

        self._push_status("listening")
        return {"ok": True, "running": True}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._teardown()
        self._push_status("ready")
        return {"ok": True, "running": False}

    def _teardown(self) -> None:
        if self.audio is not None:
            try:
                self.audio.stop()
            except Exception:
                log.exception("audio.stop failed")
            self.audio = None
        if self.asr is not None:
            try:
                self.asr.stop()
            except Exception:
                log.exception("asr.stop failed")
            self.asr = None
        self._running = False

    def next_line(self) -> dict[str, Any]:
        if self.matcher is None:
            return {"ok": False, "error": "no script"}
        self.matcher.advance()
        return {"ok": True, "idx": self.matcher.idx}

    def prev_line(self) -> dict[str, Any]:
        if self.matcher is None:
            return {"ok": False, "error": "no script"}
        self.matcher.back()
        return {"ok": True, "idx": self.matcher.idx}

    def goto(self, idx: int) -> dict[str, Any]:
        if self.matcher is None:
            return {"ok": False, "error": "no script"}
        self.matcher.goto(int(idx))
        return {"ok": True, "idx": self.matcher.idx}

    def reset(self) -> dict[str, Any]:
        if self.matcher is None:
            return {"ok": False, "error": "no script"}
        self.matcher.reset()
        return {"ok": True, "idx": 0}

    def set_threshold(self, value: int) -> dict[str, Any]:
        v = int(value)
        self.settings.threshold = max(0, min(100, v))
        if self.matcher is not None:
            self.matcher.set_threshold(self.settings.threshold)
        return {"ok": True, "threshold": self.settings.threshold}

    def get_state(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "idx": self.matcher.idx if self.matcher else 0,
            "total": self.matcher.total if self.matcher else 0,
            "threshold": self.settings.threshold,
        }
