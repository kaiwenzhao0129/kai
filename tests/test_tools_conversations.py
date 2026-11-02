"""Looking back at what was actually said.

Found by asking, on the live deployment: "what did we talk about before?" got
*"I don't have access to our previous conversation"*. Kai holds three things
about the past — memories, the diary, and the transcripts — and could reach
only the first two.

The assertions that matter are about restraint: an index rather than a dump,
the current conversation excluded, and everything bounded.
"""

from __future__ import annotations

import logging

import pytest

from kai.backend.interface import current_conversation
from kai.errors import ToolInputError
from kai.memory import Memory
from kai.tools.base import Permission
from kai.tools.builtin.conversations import (
    MAX_LIMIT,
    MAX_TURNS,
    TURN_CHARS,
    RecallConversations,
    conversation_tools,
)


@pytest.fixture
def peopled(memory: Memory) -> Memory:
    first = memory.start_conversation()
    memory.add_turn(first.id, "user", "what is on the 1.8 TB disk?")
    memory.add_turn(first.id, "assistant", "Backups, since September.")
    second = memory.start_conversation()
    memory.add_turn(second.id, "user", "my sister is called Sam")
    memory.add_turn(second.id, "assistant", "Noted.")
    return memory


@pytest.fixture(autouse=True)
def _no_ambient_conversation():
    token = current_conversation.set(None)
    yield
    current_conversation.reset(token)


def test_it_is_a_read() -> None:
    assert RecallConversations.permission is Permission.READ


# -- the index ----------------------------------------------------------------


def test_no_arguments_lists_rather_than_dumps(peopled: Memory) -> None:
    """ "What did we talk about before" asks for a subject, not a recording."""
    result = RecallConversations(peopled).run({})

    assert result.data["count"] == 2
    assert "my sister is called Sam" in result.output
    assert "what is on the 1.8 TB disk?" in result.output
    # The opening line is the handle. The replies are not in the index.
    assert "Noted." not in result.output
    assert "Backups, since September." not in result.output


def test_the_index_is_newest_first(peopled: Memory) -> None:
    result = RecallConversations(peopled).run({})
    assert result.data["ids"] == sorted(result.data["ids"], reverse=True)


def test_an_empty_history_says_so(memory: Memory) -> None:
    result = RecallConversations(memory).run({})
    assert result.ok
    assert result.data == {"count": 0}
    assert "no earlier conversations" in result.output


def test_the_current_conversation_is_left_out(peopled: Memory) -> None:
    """Its turns are already in the prompt as history. Offering them back
    spends the window twice and lets "before" quietly mean "now"."""
    newest = peopled.conversations(limit=1)[0]
    current_conversation.set(newest.id)

    result = RecallConversations(peopled).run({})

    assert newest.id not in result.data["ids"]
    assert "my sister is called Sam" not in result.output


def test_excluding_the_current_one_does_not_shorten_the_list(memory: Memory) -> None:
    """One extra is fetched, so the caller still gets what it asked for."""
    made = [memory.start_conversation() for _ in range(4)]
    for conversation in made:
        memory.add_turn(conversation.id, "user", f"number {conversation.id}")
    current_conversation.set(made[-1].id)

    result = RecallConversations(memory).run({"limit": 3})

    assert result.data["count"] == 3
    assert made[-1].id not in result.data["ids"]


def test_the_index_is_bounded(peopled: Memory) -> None:
    for _ in range(MAX_LIMIT + 5):
        conversation = peopled.start_conversation()
        peopled.add_turn(conversation.id, "user", "hello")

    result = RecallConversations(peopled).run({"limit": 10_000})
    assert result.data["count"] <= MAX_LIMIT


# -- reading one --------------------------------------------------------------


def test_an_id_reads_the_messages(peopled: Memory) -> None:
    oldest = peopled.conversations(limit=9)[-1]
    result = RecallConversations(peopled).run({"id": oldest.id})

    assert result.data["found"] is True
    assert "what is on the 1.8 TB disk?" in result.output
    assert "Backups, since September." in result.output


def test_asking_for_the_current_one_says_you_already_have_it(peopled: Memory) -> None:
    newest = peopled.conversations(limit=1)[0]
    current_conversation.set(newest.id)

    result = RecallConversations(peopled).run({"id": newest.id})

    assert result.ok
    assert result.data["current"] is True
    assert "already in front of you" in result.output


def test_an_unknown_id_is_not_an_error(peopled: Memory) -> None:
    """Absence is an answer. A raised exception here would make the model
    apologise for a fault rather than say there is nothing there."""
    result = RecallConversations(peopled).run({"id": 99999})
    assert result.ok
    assert result.data["found"] is False


def test_a_non_numeric_id_is_refused(peopled: Memory) -> None:
    with pytest.raises(ToolInputError, match="must be a number"):
        RecallConversations(peopled).run({"id": "the one about disks"})


def test_a_long_conversation_is_bounded_both_ways(memory: Memory) -> None:
    """The case this exists for is also the case that could fill the window."""
    conversation = memory.start_conversation()
    for i in range(MAX_TURNS + 20):
        memory.add_turn(conversation.id, "user", f"{i} " + "word " * 400)

    result = RecallConversations(memory).run({"id": conversation.id})

    assert result.data["turns"] <= MAX_TURNS
    longest = max(len(line) for line in result.output.splitlines())
    assert longest <= TURN_CHARS + 20


# -- registration -------------------------------------------------------------


def test_no_memory_registers_no_tool() -> None:
    assert conversation_tools(None) == ()


def test_a_memory_registers_one(memory: Memory) -> None:
    tools = conversation_tools(memory)
    assert len(tools) == 1
    assert tools[0].name == "recall_conversations"


# -- searching ----------------------------------------------------------------


def test_a_query_searches_what_was_said(peopled: Memory) -> None:
    """The question the index alone could not answer."""
    result = RecallConversations(peopled).run({"query": "sister"})

    assert result.data["count"] == 1
    assert "my sister is called Sam" in result.output
    assert result.data["ids"]


def test_conversation_search_logs_count_without_query(peopled: Memory, caplog) -> None:
    with caplog.at_level(logging.INFO):
        result = RecallConversations(peopled).run({"query": "sister"})
    assert result.data["count"] == 1
    assert "sister" not in caplog.text


def test_a_search_returns_lines_not_transcripts(peopled: Memory) -> None:
    """The restraint that makes this safe to offer: the answer to "what did I
    say about X" is a sentence, not a recording."""
    result = RecallConversations(peopled).run({"query": "disk"})

    assert "what is on the 1.8 TB disk?" in result.output
    # The reply in that same conversation is not dragged along with it.
    assert "Backups, since September." not in result.output


def test_the_current_conversation_is_left_out_of_a_search_too(peopled: Memory) -> None:
    newest = peopled.conversations(limit=1)[0]
    current_conversation.set(newest.id)

    result = RecallConversations(peopled).run({"query": "sister"})

    assert result.data["count"] == 0


def test_finding_nothing_says_it_looked(peopled: Memory) -> None:
    """A model told only "no results" reports that it has no access to past
    conversations at all - the sentence this module exists to stop."""
    result = RecallConversations(peopled).run({"query": "helicopter"})

    assert result.ok
    assert result.data["count"] == 0
    assert "were searched" in result.output


def test_a_query_and_an_id_prefers_the_id(peopled: Memory) -> None:
    """Asking for one specific conversation is the more specific request."""
    oldest = peopled.conversations(limit=9)[-1]
    result = RecallConversations(peopled).run({"id": oldest.id, "query": "sister"})

    assert result.data["found"] is True
    assert "query" not in result.data
