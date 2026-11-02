"""Settings describes reported capability without claiming live generation."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_capability_summary_is_truthful_and_private():
    source = (
        "function capabilityStatusText(status, checkedAt)"
        + _JS.split("function capabilityStatusText(status, checkedAt)", 1)[1].split(
            "\nasync function refreshStatus()", 1
        )[0]
    )
    harness = r"""
const assert = require('node:assert/strict');
const base = {brain_available:true,voice_available:true,memories:64,
  nodes_present:1,nodes:2,voice_health:{degraded:true,reason:'private detail'}};
const degraded = capabilityStatusText(base,'now');
assert.match(degraded,/Chat service reported available/);
assert.match(degraded,/Voice fallback active/);
assert.match(degraded,/Compute inventory 1\/2 reported/);
assert.match(degraded,/not a generation check/);
assert(!degraded.includes('private detail'));
const missing = capabilityStatusText(
  {brain_available:false,voice_available:false},'now');
assert.match(missing,/Chat service unavailable/);
assert.match(missing,/Voice unavailable/);
assert.match(missing,/Saved memory status unknown/);
assert.match(missing,/Compute inventory unknown/);
"""
    result = subprocess.run(
        [shutil.which("node"), "-e", source + harness],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
