"""The companion proposes only clearly user-directed future follow-ups."""

import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS


def test_conversation_suggestion_needs_explicit_tomorrow_request():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    function = _JS.split("function suggestFromConversation(text, sourceId) {", 1)[
        1
    ].split("\n}\n", 1)[0]
    script = (
        "const assert=require('node:assert/strict');\n"
        "let suggestion=null; const renderSuggestion=()=>{};\n"
        "const document={getElementById:()=>({textContent:''})};\n"
        "function suggestFromConversation(text, sourceId) {"
        + function
        + "\n}\n"
        "suggestFromConversation('I worry about the camera',12);"
        "assert.equal(suggestion,null);\n"
        "suggestFromConversation('We should revisit the camera tomorrow.',null);"
        "assert.equal(suggestion,null);\n"
        "suggestFromConversation('We should revisit the camera tomorrow.',12);"
        "assert.equal(suggestion.topic,'the camera');"
        "assert.equal(suggestion.conversation_id,12);"
        "assert(Date.parse(suggestion.due_at)>Date.now());\n"
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
