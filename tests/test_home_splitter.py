"""The page's sentence splitter, run in Node: it is JavaScript, and a Python
port would test the port.

Every case is fed twice - whole, and one character at a time the way a reply
streams - and must split the same both ways. Skipped where there is no `node`
(Venus has none); CI's runners do.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")

HARNESS = """
const run = (chunks) => {
  const out = [];
  const s = sentences((x) => out.push(x));
  for (const c of chunks) s.push(c);
  s.flush();
  return out;
};
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(cases.map((t) => [run([t]), run([...t])])));
"""

CASES = [
    # The first chunk breaks at a clause once four words precede it...
    (
        "Well, the weather in San Diego is lovely today, and tomorrow looks "
        "the same. Bring a jacket tonight though.",
        [
            "Well, the weather in San Diego is lovely today,",
            "and tomorrow looks the same.",
            "Bring a jacket tonight though.",
        ],
    ),
    (
        "The plan is simple; we leave at noon.",
        ["The plan is simple;", "we leave at noon."],
    ),
    ("Here is the thing—it works now.", ["Here is the thing—", "it works now."]),
    # ...and only the first: later commas wait for the sentence.
    (
        "I looked into it, and here is what I found, in short. Second part, "
        "with a comma, stays whole.",
        [
            "I looked into it,",
            "and here is what I found, in short.",
            "Second part, with a comma, stays whole.",
        ],
    ),
    # Short acknowledgements do not break at their comma.
    ("Sure, I can help with that.", ["Sure, I can help with that."]),
    ("Sure, I can help", ["Sure, I can help"]),
    ("Hi there, friend.", ["Hi there, friend."]),
    ("Yes.", ["Yes."]),
    # A held short line counts towards the four words.
    (
        "Sure. I can set that up for you, and it will run nightly.",
        ["Sure. I can set that up for you,", "and it will run nightly."],
    ),
    # Commas inside numbers and code spans are not clauses.
    (
        "The total came to 1,250 dollars and 30 cents, which is fine.",
        ["The total came to 1,250 dollars and 30 cents,", "which is fine."],
    ),
    (
        "Run `foo(a, b, c)` in the shell, then check the log.",
        ["Run `foo(a, b, c)` in the shell,", "then check the log."],
    ),
    (
        "Version 3.5 is out, and it is faster.",
        ["Version 3.5 is out,", "and it is faster."],
    ),
    # Japanese: 、 opens the first clause; 。 still ends a sentence.
    (
        "今日はとても良い天気ですね、散歩に行きましょう。",
        [
            "今日はとても良い天気ですね、",
            "散歩に行きましょう。",
        ],
    ),
]


def _splitter() -> str:
    start = _JS.index("function sentences(emit) {")
    end = _JS.index("// Procedural mouth movement")
    return _JS[start:end]


def test_the_splitter_breaks_where_it_should() -> None:
    assert NODE is not None
    result = subprocess.run(
        [NODE, "-e", _splitter() + HARNESS],
        input=json.dumps([text for text, _ in CASES]),
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    got = json.loads(result.stdout)
    for (text, want), (whole, streamed) in zip(CASES, got, strict=True):
        assert whole == want, text
        assert streamed == want, f"streamed: {text}"
