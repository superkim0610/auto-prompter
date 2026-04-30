from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_VALID_ALIGN = {"left", "right", "center"}
_MAX_SPEAKERS = 3


class ScriptValidationError(ValueError):
    pass


@dataclass
class Speaker:
    key: str
    name: str
    color: str
    align: str


@dataclass
class Line:
    speaker: str
    text: str


@dataclass
class Script:
    speakers: dict[str, Speaker]
    lines: list[Line] = field(default_factory=list)

    def to_frontend_dict(self) -> dict[str, Any]:
        return {
            "speakers": {
                k: {"name": s.name, "color": s.color, "align": s.align}
                for k, s in self.speakers.items()
            },
            "lines": [{"speaker": ln.speaker, "text": ln.text} for ln in self.lines],
        }


def parse_script(json_text: str) -> Script:
    try:
        data = json.loads(json_text)
    except json.JSONDecodeError as e:
        raise ScriptValidationError(f"Invalid JSON: {e.msg} at line {e.lineno}") from e

    if not isinstance(data, dict):
        raise ScriptValidationError("Top-level JSON must be an object.")

    raw_speakers = data.get("speakers")
    if not isinstance(raw_speakers, dict) or not raw_speakers:
        raise ScriptValidationError("`speakers` must be a non-empty object.")
    if len(raw_speakers) > _MAX_SPEAKERS:
        raise ScriptValidationError(
            f"`speakers` must have at most {_MAX_SPEAKERS} entries."
        )

    speakers: dict[str, Speaker] = {}
    for key, sp in raw_speakers.items():
        if not isinstance(sp, dict):
            raise ScriptValidationError(f"Speaker `{key}` must be an object.")
        name = sp.get("name", key)
        color = sp.get("color", "#ffffff")
        align = sp.get("align", "left")
        if not isinstance(name, str) or not name.strip():
            raise ScriptValidationError(f"Speaker `{key}`: `name` must be a non-empty string.")
        if not isinstance(color, str) or not _HEX_COLOR.match(color):
            raise ScriptValidationError(
                f"Speaker `{key}`: `color` must be a hex color like `#4a9eff`."
            )
        if align not in _VALID_ALIGN:
            raise ScriptValidationError(
                f"Speaker `{key}`: `align` must be one of 'left', 'right', 'center'."
            )
        speakers[key] = Speaker(key=key, name=name.strip(), color=color, align=align)

    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ScriptValidationError("`lines` must be a non-empty array.")

    lines: list[Line] = []
    for i, raw in enumerate(raw_lines):
        if not isinstance(raw, dict):
            raise ScriptValidationError(f"Line #{i}: must be an object.")
        speaker = raw.get("speaker")
        text = raw.get("text")
        if speaker not in speakers:
            raise ScriptValidationError(
                f"Line #{i}: speaker `{speaker}` not declared in `speakers`."
            )
        if not isinstance(text, str) or not text.strip():
            raise ScriptValidationError(f"Line #{i}: `text` must be a non-empty string.")
        lines.append(Line(speaker=speaker, text=text.strip()))

    return Script(speakers=speakers, lines=lines)
