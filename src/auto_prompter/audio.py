from __future__ import annotations

import collections
import logging
import queue
import threading
from typing import Callable

import numpy as np
import sounddevice as sd
import webrtcvad

from .settings import Settings

log = logging.getLogger(__name__)

OnChunk = Callable[[np.ndarray], None]
OnVadState = Callable[[bool], None]


class AudioCapture:
    """Captures mono float32 audio at 16kHz, runs WebRTC VAD on 30ms frames,
    and emits utterance-level numpy chunks on the on_chunk callback.

    Pattern follows py-webrtcvad's example.py: a 300ms ring buffer of recent
    frames is maintained; an utterance starts when ≥90% of ring frames are
    voiced and ends when ≥90% are unvoiced.
    """

    def __init__(
        self,
        settings: Settings,
        on_chunk: OnChunk,
        on_vad_state: OnVadState | None = None,
    ) -> None:
        self.settings = settings
        self.on_chunk = on_chunk
        self.on_vad_state = on_vad_state or (lambda _active: None)
        self.vad = webrtcvad.Vad(settings.vad_aggressiveness)
        self.frame_samples = int(settings.sample_rate * settings.frame_ms / 1000)
        self.ring_size = max(1, settings.silence_ms_to_chunk // settings.frame_ms)
        self._raw_q: queue.Queue[np.ndarray] = queue.Queue()
        self._stop = threading.Event()
        self._stream: sd.InputStream | None = None
        self._worker: threading.Thread | None = None

    def _audio_callback(self, indata, frames, time_info, status):
        if status:
            log.debug("sounddevice status: %s", status)
        if self._stop.is_set():
            return
        self._raw_q.put(indata[:, 0].copy())

    def _process_loop(self) -> None:
        ring: collections.deque[tuple[np.ndarray, bool]] = collections.deque(maxlen=self.ring_size)
        triggered = False
        voiced_frames: list[np.ndarray] = []
        leftover = np.empty(0, dtype=np.float32)
        interim_every = max(1, self.settings.interim_chunk_ms // self.settings.frame_ms)
        frames_since_interim = 0

        while not self._stop.is_set():
            try:
                block = self._raw_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if leftover.size:
                block = np.concatenate([leftover, block])
                leftover = np.empty(0, dtype=np.float32)

            i = 0
            while i + self.frame_samples <= block.size:
                frame = block[i : i + self.frame_samples]
                i += self.frame_samples
                pcm16 = (np.clip(frame, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                try:
                    is_speech = self.vad.is_speech(pcm16, self.settings.sample_rate)
                except Exception as e:
                    log.warning("VAD error: %s", e)
                    is_speech = False

                if not triggered:
                    ring.append((frame, is_speech))
                    voiced_count = sum(1 for _, sp in ring if sp)
                    if voiced_count > 0.9 * ring.maxlen:
                        triggered = True
                        voiced_frames.extend(f for f, _ in ring)
                        ring.clear()
                        frames_since_interim = 0
                        try:
                            self.on_vad_state(True)
                        except Exception:
                            log.exception("on_vad_state handler raised")
                else:
                    voiced_frames.append(frame)
                    ring.append((frame, is_speech))
                    frames_since_interim += 1
                    unvoiced_count = sum(1 for _, sp in ring if not sp)
                    utterance_ended = unvoiced_count > 0.9 * ring.maxlen
                    interim_due = frames_since_interim >= interim_every

                    if utterance_ended:
                        chunk = np.concatenate(voiced_frames).astype(np.float32)
                        triggered = False
                        voiced_frames = []
                        ring.clear()
                        frames_since_interim = 0
                        try:
                            self.on_vad_state(False)
                        except Exception:
                            log.exception("on_vad_state handler raised")
                        try:
                            self.on_chunk(chunk)
                        except Exception:
                            log.exception("on_chunk handler raised")
                    elif interim_due:
                        # mid-utterance snapshot — emit cumulative voiced
                        # audio so the matcher can advance before the speaker
                        # has paused.
                        interim = np.concatenate(voiced_frames).astype(np.float32)
                        frames_since_interim = 0
                        try:
                            self.on_chunk(interim)
                        except Exception:
                            log.exception("on_chunk handler raised (interim)")

            if i < block.size:
                leftover = block[i:]

    def start(self) -> None:
        if self._stream is not None:
            return
        self._stop.clear()
        self._worker = threading.Thread(target=self._process_loop, daemon=True, name="vad-worker")
        self._worker.start()
        self._stream = sd.InputStream(
            samplerate=self.settings.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=self.frame_samples,
            callback=self._audio_callback,
        )
        self._stream.start()
        log.info("AudioCapture started (sr=%d, frame=%dms)",
                 self.settings.sample_rate, self.settings.frame_ms)

    def stop(self) -> None:
        self._stop.set()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                log.exception("error closing input stream")
            self._stream = None
        if self._worker is not None:
            self._worker.join(timeout=1.0)
            self._worker = None
        log.info("AudioCapture stopped")
