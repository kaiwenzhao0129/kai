"""Memory: storage, search, conversations, and the summariser boundary."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from kai.config import load_config
from kai.errors import MemoryNotFoundError
from kai.memory import Kind, Memory
from kai.memory.store import Store, _bound


@pytest.fixture
def memory():
    m = Memory.in_memory()
    yield m
    m.close()


# -- long-term ----------------------------------------------------------------


def test_store_and_get(memory) -> None:
    record = memory.store("The host has an RTX 3080", kind=Kind.FACT)
    assert memory.get(record.id).content == "The host has an RTX 3080"
    assert record.kind is Kind.FACT


def test_automatic_learning_preference_defaults_on_and_persists(tmp_path) -> None:
    path = tmp_path / "memory.db"
    memory = Memory(Store(path))
    assert memory.automatic_learning_enabled is True
    memory.set_automatic_learning_enabled(False)
    assert memory.automatic_learning_enabled is False
    memory.close()

    reopened = Memory(Store(path))
    assert reopened.automatic_learning_enabled is False
    reopened.set_automatic_learning_enabled(True)
    assert reopened.automatic_learning_enabled is True
    reopened.close()


def test_storing_the_same_thing_twice_does_not_duplicate(memory) -> None:
    """The main way a memory system becomes noise."""
    first = memory.store("Prefers concise answers", kind=Kind.PREFERENCE)
    second = memory.store("Prefers concise answers", kind=Kind.PREFERENCE)
    assert first.id == second.id
    assert memory.count() == 1


def test_reinserting_raises_importance_but_never_lowers_it(memory) -> None:
    memory.store("A fact", importance=4)
    again = memory.store("A fact", importance=1)
    assert again.importance == 4


def test_same_content_different_kind_is_a_different_memory(memory) -> None:
    memory.store("Uses Ubuntu", kind=Kind.FACT)
    memory.store("Uses Ubuntu", kind=Kind.PREFERENCE)
    assert memory.count() == 2


@pytest.mark.parametrize("content", ["", "  ", "ab"])
def test_trivial_content_is_refused(memory, content) -> None:
    with pytest.raises(ValueError, match="too short"):
        memory.store(content)


def test_importance_is_clamped(memory) -> None:
    assert memory.store("high", importance=99).importance == 5
    assert memory.store("low", importance=-5).importance == 1


def test_forget_deletes_permanently(memory) -> None:
    record = memory.store("Temporary thing")
    memory.forget(record.id)
    assert memory.count() == 0
    with pytest.raises(MemoryNotFoundError):
        memory.get(record.id)


def test_forgetting_twice_raises(memory) -> None:
    record = memory.store("Temporary thing")
    memory.forget(record.id)
    with pytest.raises(MemoryNotFoundError):
        memory.forget(record.id)


# -- search -------------------------------------------------------------------


def test_search_finds_by_keyword(memory) -> None:
    memory.store("The host has an RTX 3080 with 12GB VRAM", kind=Kind.FACT)
    memory.store("Prefers concise answers", kind=Kind.PREFERENCE)
    assert [r.content for r in memory.search("3080")] == [
        "The host has an RTX 3080 with 12GB VRAM"
    ]


def test_search_can_filter_by_kind(memory) -> None:
    memory.store("Kai runs locally", kind=Kind.FACT)
    memory.store("Kai should be concise", kind=Kind.PREFERENCE)
    results = memory.search("Kai", kind=Kind.PREFERENCE)
    assert [r.kind for r in results] == [Kind.PREFERENCE]


@pytest.mark.parametrize(
    "query",
    ["what's my GPU?", "a AND b", 'say "hello"', "*", "NEAR(x)", "col:value", "-"],
)
def test_search_never_breaks_on_fts_syntax(memory, query) -> None:
    """Raw user text reaches MATCH; FTS5 syntax must not error or misfire."""
    memory.store("The host has an RTX 3080", kind=Kind.FACT)
    memory.search(query)  # must not raise


def test_search_is_keyword_not_semantic(memory) -> None:
    """Documents a real limitation: 'GPU' does not match 'RTX 3080'.

    `search()` is keyword-only by design and stays that way. The gap is closed
    a level up, in `context_for()`, which fuses this with vector search when an
    embedding model is configured - see tests/test_memory_semantic.py.
    """
    memory.store("The host has an RTX 3080", kind=Kind.FACT)
    assert memory.search("GPU") == []


def test_empty_query_returns_nothing(memory) -> None:
    memory.store("something", kind=Kind.FACT)
    assert memory.search("   ") == []


def test_recall_orders_by_importance(memory) -> None:
    memory.store("minor detail", importance=1)
    memory.store("crucial preference", kind=Kind.PREFERENCE, importance=5)
    assert memory.recall(limit=1)[0].content == "crucial preference"


def test_context_includes_important_memories_that_did_not_match(memory) -> None:
    """Importance alone must not introduce an unrelated saved preference."""
    memory.store("Prefers concise answers", kind=Kind.PREFERENCE, importance=5)
    memory.store("The host has an RTX 3080", kind=Kind.FACT, importance=3)
    contents = [r.content for r in memory.context_for("tell me about the 3080")]
    assert "The host has an RTX 3080" in contents
    assert "Prefers concise answers" not in contents


def test_context_does_not_repeat_a_memory(memory) -> None:
    memory.store("Prefers concise answers", kind=Kind.PREFERENCE, importance=5)
    results = memory.context_for("concise")
    assert len({r.id for r in results}) == len(results)


# -- short-term ---------------------------------------------------------------


def test_conversation_turns_round_trip(memory) -> None:
    conversation = memory.start_conversation("test")
    memory.add_turn(conversation.id, "user", "hello")
    memory.add_turn(conversation.id, "assistant", "hi")
    assert [(t.role, t.content) for t in memory.history(conversation.id)] == [
        ("user", "hello"),
        ("assistant", "hi"),
    ]
    assert memory.conversation(conversation.id).turn_count == 2


def test_history_limit_keeps_newest_in_chronological_order(memory) -> None:
    """A model given a conversation backwards produces nonsense."""
    conversation = memory.start_conversation()
    for index in range(6):
        memory.add_turn(conversation.id, "user", f"message {index}")
    recent = memory.history(conversation.id, limit=3)
    assert [t.content for t in recent] == ["message 3", "message 4", "message 5"]


def test_turn_on_missing_conversation_raises(memory) -> None:
    with pytest.raises(MemoryNotFoundError):
        memory.add_turn(999, "user", "hi")


def test_deleting_a_conversation_removes_its_turns(memory) -> None:
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "hi")
    memory.delete_conversation(conversation.id)
    with pytest.raises(MemoryNotFoundError):
        memory.history(conversation.id)


# -- summarise ----------------------------------------------------------------


def test_summarize_uses_the_injected_summariser(memory) -> None:
    """Memory decides what to summarise; it never decides what it meant."""
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "how much VRAM?")
    memory.add_turn(conversation.id, "assistant", "12 GB")

    seen: list[str] = []

    def summariser(transcript: str) -> str:
        seen.append(transcript)
        return "Discussed VRAM: 12 GB."

    record = memory.summarize(conversation.id, summariser)
    assert record.kind is Kind.SUMMARY
    assert record.content == "Discussed VRAM: 12 GB."
    assert record.source == f"conversation:{conversation.id}"
    assert "user: how much VRAM?" in seen[0]
    assert "assistant: 12 GB" in seen[0]


def test_summarize_needs_no_model(memory) -> None:
    """The whole point of injecting the summariser."""
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "hi")
    assert memory.summarize(conversation.id, lambda text: "a summary").content == (
        "a summary"
    )


def test_summarize_rejects_empty_conversation(memory) -> None:
    conversation = memory.start_conversation()
    with pytest.raises(ValueError, match="no turns"):
        memory.summarize(conversation.id, lambda text: "x")


def test_summarize_rejects_empty_summary(memory) -> None:
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "hi")
    with pytest.raises(ValueError, match="returned nothing"):
        memory.summarize(conversation.id, lambda text: "   ")


# -- persistence --------------------------------------------------------------


def test_memory_survives_reopening(tmp_path) -> None:
    path = tmp_path / "memory.db"
    first = Memory.from_config(load_config(environ={"KAI_MEMORY_PATH": str(path)}))
    first.store("Persistent fact", kind=Kind.FACT)
    first.close()

    second = Memory.from_config(load_config(environ={"KAI_MEMORY_PATH": str(path)}))
    assert [r.content for r in second.recall()] == ["Persistent fact"]
    second.close()


def test_database_is_one_file_and_not_world_readable(tmp_path) -> None:
    """One file so backup is a cp; 0600 because memory is personal."""
    path = tmp_path / "memory.db"
    memory = Memory.from_config(load_config(environ={"KAI_MEMORY_PATH": str(path)}))
    memory.store("A fact")
    memory.close()
    assert path.is_file()
    assert path.stat().st_mode & 0o077 == 0


# -- time windows across zones ------------------------------------------------


def test_a_window_bound_is_normalised_to_the_stored_spelling() -> None:
    """Stored timestamps are UTC-spelled, so bounds must be too.

    The comparison is lexicographic - that is the whole reason timestamps are
    stored as ISO strings. Two spellings of the same instant do not compare:

        2026-08-25T00:00:00-07:00   a bound at local midnight
        2026-08-25T06:36:04+00:00   a turn seven hours *earlier*

    As strings, "00" < "06", so the earlier turn sorts later and falls outside
    a window it belongs in. The offsets make the two look comparable while
    guaranteeing they are not.
    """
    instant = datetime(2026, 8, 25, 7, 0, tzinfo=UTC)
    west = instant.astimezone(timezone(timedelta(hours=-7)))

    assert west.isoformat() == "2026-08-25T00:00:00-07:00"
    assert _bound(west) == _bound(instant) == "2026-08-25T07:00:00+00:00"


def test_a_naive_bound_is_read_as_utc() -> None:
    """Which is what a bare timestamp means everywhere else in this module."""
    assert _bound(datetime(2026, 8, 25, 7, 0)) == "2026-08-25T07:00:00+00:00"


def test_a_day_window_in_another_zone_still_finds_the_day() -> None:
    """The bug this guards, end to end.

    The diary builds its day windows at *local* midnight (`kai/diary`), which
    is how a seven-hour offset reached a comparison that assumed UTC. Every
    entry captured a window shifted by that offset - year-round, not only in
    the hours where it happened to show up as a failing test.
    """
    memory = Memory.in_memory()
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "what graphics card do I have")

    now = datetime.now(UTC)
    west = timezone(timedelta(hours=-7))
    start = (now - timedelta(hours=1)).astimezone(west)
    end = (now + timedelta(hours=1)).astimezone(west)

    assert start.utcoffset() == timedelta(hours=-7), "the window must be non-UTC"
    assert len(memory.turns_between(start, end)) == 1
    memory.close()


# -- searching what was said --------------------------------------------------


def test_turns_can_be_searched(memory: Memory) -> None:
    """The question `recall_conversations` could not answer: it could list and
    read, and not find."""
    first = memory.start_conversation()
    memory.add_turn(first.id, "user", "is the eGPU on a thunderbolt link?")
    memory.add_turn(first.id, "assistant", "USB4, not Thunderbolt 4.")
    second = memory.start_conversation()
    memory.add_turn(second.id, "user", "what should I have for lunch")

    found = memory.search_turns("egpu")

    assert [t.conversation_id for t in found] == [first.id]
    assert "eGPU" in found[0].content


def test_a_search_goes_through_the_same_escaping(memory: Memory) -> None:
    """User words reach MATCH, and FTS5 has its own syntax. A bare `AND` or a
    question mark must search for words rather than erroring."""
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "disks and backups?")

    assert memory.search_turns("disks and backups?")
    # An unbalanced quote is the classic way user text breaks a query language.
    # It must come back empty-handed rather than raising.
    assert memory.search_turns('"unbalanced') == []


def test_a_question_of_only_common_words_matches_nothing(memory: Memory) -> None:
    """Matching every turn containing "I" is noise by definition."""
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "what do I have")

    assert memory.search_turns("what do I have") == []


def test_an_empty_query_is_not_a_search(memory: Memory) -> None:
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "something")

    assert memory.search_turns("   ") == []


def test_deleting_a_conversation_takes_it_out_of_the_index(memory: Memory) -> None:
    """The guarantee the whole design leans on.

    A search index that outlived a deletion would quietly undo the only reason
    anybody deletes a conversation. The delete trigger has to fire on the
    foreign-key cascade, which is not obvious and is therefore asserted rather
    than assumed.
    """
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "the passphrase is vermilion")
    assert memory.search_turns("vermilion")

    memory.delete_conversation(conversation.id)

    assert memory.search_turns("vermilion") == []


def test_turns_written_before_the_index_are_still_found(tmp_path) -> None:
    """The migration, and why it is not optional.

    An empty vector table means "nothing embedded yet" and degrades to keyword
    search. An empty full-text index means "you said that and Kai cannot find
    it" - silently, and only for the messages that predate the index.
    """
    import sqlite3

    from kai.memory.store import Store

    path = tmp_path / "old.db"
    store = Store(path)
    conversation = store.create_conversation(None)
    store.add_turn(conversation, "user", "the eGPU runs at gen 4 x2")
    store.close()

    # Wind the database back to before the index existed, exactly as an
    # installation that predates this change looks on disk.
    raw = sqlite3.connect(path)
    raw.executescript(
        "DROP TRIGGER turns_ai; DROP TRIGGER turns_ad; DROP TABLE turns_fts;"
    )
    raw.execute("PRAGMA user_version = 2")
    raw.commit()
    raw.close()

    reopened = Store(path)
    try:
        assert reopened.search_turns('"egpu"', 10)
    finally:
        reopened.close()
