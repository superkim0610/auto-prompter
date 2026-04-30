from __future__ import annotations

import pytest

from auto_prompter.matcher import ScriptMatcher
from auto_prompter.script import Line, Script, Speaker


def make_script(*texts: str) -> Script:
    speakers = {"A": Speaker(key="A", name="A", color="#ffffff", align="left")}
    lines = [Line(speaker="A", text=t) for t in texts]
    return Script(speakers=speakers, lines=lines)


def test_exact_match_advances_in_one_update():
    script = make_script("Hello, thanks for joining us today.", "Glad to be here.")
    advances: list[int] = []
    m = ScriptMatcher(script, threshold=75, on_advance=advances.append)

    m.update("Hello, thanks for joining us today.")

    assert m.idx == 1
    assert advances == [1]
    assert m.buffer == ""


def test_partial_below_threshold_does_not_advance():
    script = make_script(
        "The quick brown fox jumps over the lazy dog every single afternoon.",
        "Second line.",
    )
    m = ScriptMatcher(script, threshold=90)

    m.update("brown fox")  # very partial

    assert m.idx == 0


def test_accumulating_partials_eventually_matches():
    script = make_script("Tell me about your background and how you got into design.", "Sure.")
    advances: list[int] = []
    m = ScriptMatcher(script, threshold=80, on_advance=advances.append)

    m.update("tell me about your")
    assert m.idx == 0
    m.update("background and how you")
    assert m.idx == 0
    m.update("got into design")

    assert m.idx == 1
    assert advances == [1]


def test_threshold_change_is_respected():
    line = "Hello world this is a fairly long test sentence."
    script_strict = make_script(line, "next")
    m_strict = ScriptMatcher(script_strict, threshold=99)
    # One typo — high but not perfect partial_ratio
    m_strict.update("hello world this is a fairly long tezt sentence")
    assert m_strict.idx == 0

    script_lenient = make_script(line, "next")
    m_lenient = ScriptMatcher(script_lenient, threshold=80)
    m_lenient.update("hello world this is a fairly long tezt sentence")
    assert m_lenient.idx == 1


def test_length_gate_blocks_premature_advance_on_substring():
    # "brown fox" is exact substring of the line. Without a length gate,
    # partial_ratio would return 100. Length gate must block.
    script = make_script(
        "The quick brown fox jumps over the lazy dog every single afternoon.",
        "Second line.",
    )
    m = ScriptMatcher(script, threshold=70)
    m.update("brown fox")
    assert m.idx == 0


def test_advance_at_end_is_noop():
    script = make_script("only line")
    advances: list[int] = []
    m = ScriptMatcher(script, threshold=50, on_advance=advances.append)

    m.update("only line")

    assert m.idx == 0
    assert advances == []


def test_goto_manual_navigation():
    script = make_script("a", "b", "c", "d")
    advances: list[int] = []
    m = ScriptMatcher(script, threshold=75, on_advance=advances.append)

    m.goto(2)
    assert m.idx == 2
    assert advances == [2]

    m.goto(99)  # clamps to last
    assert m.idx == 3

    m.goto(-5)  # clamps to first
    assert m.idx == 0


def test_back_decrements_and_clamps():
    script = make_script("a", "b")
    m = ScriptMatcher(script, threshold=75)
    m.goto(1)
    m.back()
    assert m.idx == 0
    m.back()  # already at 0
    assert m.idx == 0


def test_buffer_is_cleared_on_advance():
    script = make_script("hello world", "next line text")
    m = ScriptMatcher(script, threshold=70)

    m.update("hello world")
    assert m.idx == 1
    assert m.buffer == ""


def test_empty_partial_text_ignored():
    script = make_script("hello", "world")
    m = ScriptMatcher(script, threshold=50)
    m.update("")
    m.update("   ")
    assert m.idx == 0


def test_buffer_truncates_when_too_long():
    script = make_script("short line.")
    m = ScriptMatcher(script, threshold=99)
    # Feed lots of unrelated text — buffer should not grow unbounded
    for _ in range(20):
        m.update("totally unrelated content that should not match the line")
    expected_max = int(len("short line.") * 1.5) + 50
    assert len(m.buffer) <= expected_max
    assert m.idx == 0


def test_empty_script_raises():
    with pytest.raises(ValueError):
        ScriptMatcher(Script(speakers={}, lines=[]), threshold=75)
