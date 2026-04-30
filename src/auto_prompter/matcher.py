from __future__ import annotations

from typing import Callable

from rapidfuzz import fuzz

from .script import Script

OnAdvance = Callable[[int], None]


class ScriptMatcher:
    def __init__(
        self,
        script: Script,
        threshold: int,
        on_advance: OnAdvance | None = None,
    ) -> None:
        if not script.lines:
            raise ValueError("Script must contain at least one line.")
        self.script = script
        self.threshold = threshold
        self.on_advance = on_advance or (lambda _idx: None)
        self.idx = 0
        self.buffer = ""

    @property
    def total(self) -> int:
        return len(self.script.lines)

    @property
    def current_text(self) -> str:
        return self.script.lines[self.idx].text

    def set_threshold(self, value: int) -> None:
        self.threshold = max(0, min(100, value))

    def update(self, partial_text: str) -> None:
        text = (partial_text or "").strip()
        if not text:
            return
        self.buffer = (self.buffer + " " + text).strip()
        max_len = int(len(self.current_text) * 1.5) + 50
        if len(self.buffer) > max_len:
            self.buffer = self.buffer[-max_len:]

        line_len = len(self.current_text)
        if len(self.buffer) < int(line_len * 0.8):
            return

        score = fuzz.partial_ratio(self.buffer.lower(), self.current_text.lower())
        if score >= self.threshold:
            self.advance()

    def advance(self) -> None:
        if self.idx + 1 >= self.total:
            return
        self.idx += 1
        self.buffer = ""
        self.on_advance(self.idx)

    def back(self) -> None:
        if self.idx == 0:
            return
        self.idx -= 1
        self.buffer = ""
        self.on_advance(self.idx)

    def goto(self, idx: int) -> None:
        clamped = max(0, min(idx, self.total - 1))
        if clamped == self.idx:
            return
        self.idx = clamped
        self.buffer = ""
        self.on_advance(self.idx)

    def reset(self) -> None:
        self.idx = 0
        self.buffer = ""
        self.on_advance(self.idx)

    def context_lines(self, look_ahead: int = 2) -> list[str]:
        end = min(self.idx + 1 + look_ahead, self.total)
        return [self.script.lines[i].text for i in range(self.idx, end)]
