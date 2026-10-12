"""Offline configuration checks; never invoke the validator's machine probes."""

import runpy
from pathlib import Path

import pytest

aligned = runpy.run_path(
    str(Path(__file__).parents[1] / "deploy" / "validate-camera-workload.py")
)["vision_node_aligned"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("gaming-pc[vision-only]=ollama@http://pc:11434", True),
        ("gaming-pc [VISION-ONLY] = ollama@http://pc:11434/", True),
        ("gaming-pc=ollama@http://pc:11434", False),
        ("gaming-pc[chat]=ollama@http://pc:11434", False),
        ("gaming-pc[vision-only]=echo@http://pc:11434", False),
        ("gaming-pc[vision-only]=ollama@http://other:11434", False),
        ("gaming-pc[vision-only=ollama@http://pc:11434", False),
        (
            "gaming-pc=ollama@http://pc:11434,gaming-pc[vision-only]=ollama@http://pc:11434",
            False,
        ),
    ],
)
def test_only_an_explicit_aligned_vision_satellite_is_ready(raw, expected):
    assert aligned(raw, "http://pc:11434") is expected
