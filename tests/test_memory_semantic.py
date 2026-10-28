"""Semantic recall — keyword search and vector search, fused.

The behaviour being bought here is one specific failure: asking "what graphics
card do I have" when the memory says "RTX 3080 eGPU on PCIe x2". Those share no
word, so BM25 cannot connect them however it is tuned. Most of these tests are
that case and its consequences.

No model is involved. The embedder is a function mapping words onto three
hand-made axes, which is enough to have a *meaning* distinct from the words
used to express it — exactly the property under test.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from kai.memory import Kind, Memory
from kai.memory.store import Store, pack_vector, unpack_vector

AXES: dict[str, tuple[str, ...]] = {
    "hardware": ("gpu", "graphics", "card", "rtx", "3080", "pcie", "egpu", "vram"),
    "coffee": ("coffee", "espresso", "beans", "roast", "cortado", "drink"),
    "travel": ("flight", "airport", "trip", "hotel", "train"),
}


def fake_embed(texts: Sequence[str]) -> list[list[float]]:
    """A tiny stand-in for an embedding model: three topics, no vocabulary."""
    vectors = []
    for text in texts:
        lowered = text.lower()
        vectors.append(
            [float(sum(word in lowered for word in words)) for words in AXES.values()]
        )
    return vectors


@pytest.fixture
def semantic_memory():
    store = Memory(Store(":memory:"), embedder=fake_embed, embed_model="fake-embed")
    yield store
    store.close()


@pytest.fixture
def lexical_memory():
    """The same memory with no embedder — today's behaviour, for comparison."""
    store = Memory.in_memory()
    yield store
    store.close()


# --- serialisation ------------------------------------------------------


def test_vectors_survive_a_round_trip() -> None:
    vector = [0.5, -0.25, 0.125]
    assert list(unpack_vector(pack_vector(vector))) == vector


def test_vectors_are_stored_little_endian() -> None:
    """A single-file database whose backup story is `cp` must decode the same
    way wherever the file is opened."""
    assert pack_vector([1.0]) == b"\x00\x00\x80\x3f"


# --- the feature --------------------------------------------------------


def test_memory_reports_whether_recall_is_semantic(
    semantic_memory, lexical_memory
) -> None:
    assert semantic_memory.semantic is True
    assert lexical_memory.semantic is False


def test_keyword_search_cannot_find_a_paraphrase(lexical_memory) -> None:
    """The gap this feature exists to close, demonstrated first."""
    lexical_memory.store("RTX 3080 eGPU on a PCIe x2 link", kind=Kind.FACT)
    found = lexical_memory.search("what graphics card do I have")
    assert found == []


def test_meaning_finds_what_words_cannot(semantic_memory) -> None:
    """Same memory, same question, with vectors in play."""
    semantic_memory.store("RTX 3080 eGPU on a PCIe x2 link", kind=Kind.FACT)
    semantic_memory.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)

    recalled = semantic_memory.context_for("what graphics card do I have", limit=2)
    assert "RTX 3080" in recalled[0].content


def test_exact_terms_still_win(semantic_memory) -> None:
    """Vectors must not cost the thing keyword search was already good at."""
    semantic_memory.store("The deploy key lives at ~/.ssh/kai_deploy")
    semantic_memory.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)

    recalled = semantic_memory.context_for("kai_deploy", limit=2)
    assert "kai_deploy" in recalled[0].content


def test_the_wrong_topic_is_not_recalled_first(semantic_memory) -> None:
    semantic_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    semantic_memory.store("Flight to Tokyo leaves from the airport at six")

    recalled = semantic_memory.context_for("which hotel and trip did I book", limit=1)
    assert "Flight to Tokyo" in recalled[0].content


# --- writing ------------------------------------------------------------


def test_storing_a_memory_embeds_it(semantic_memory) -> None:
    record = semantic_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    stored = dict(semantic_memory._store.vectors(semantic_memory._vector_space))
    assert record.id in stored


def test_nothing_is_embedded_without_an_embedder(lexical_memory) -> None:
    lexical_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    assert lexical_memory._store.vectors("") == []


# --- backfill -----------------------------------------------------------


def test_index_embeds_memories_written_before_embeddings_existed() -> None:
    """Turning embeddings on is a backfill, not a migration: the memories are
    already there, they simply have no vectors."""
    store = Store(":memory:")
    before = Memory(store)
    before.store("RTX 3080 eGPU on a PCIe x2 link")
    before.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)

    after = Memory(store, embedder=fake_embed, embed_model="fake-embed")
    assert after.index() == 2
    assert "RTX 3080" in after.context_for("what graphics card", limit=1)[0].content
    store.close()


def test_index_is_idempotent(semantic_memory) -> None:
    semantic_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    assert semantic_memory.index() == 0


def test_index_does_nothing_without_an_embedder(lexical_memory) -> None:
    lexical_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    assert lexical_memory.index() == 0


def test_index_is_bounded(semantic_memory) -> None:
    """A backfill at startup must not become an unbounded job."""
    plain = Memory(semantic_memory._store)
    for i in range(10):
        plain.store(f"memory number {i}")
    assert semantic_memory.index(limit=3) == 3


# --- degrading ----------------------------------------------------------


def _broken(texts):
    raise ConnectionError("ollama is down")


def test_a_failed_embedding_does_not_lose_the_memory() -> None:
    """Memory's job is not losing things. An enhancement to recall must not be
    able to take a write down with it."""
    memory = Memory(Store(":memory:"), embedder=_broken, embed_model="fake-embed")
    record = memory.store("RTX 3080 eGPU on a PCIe x2 link")
    assert memory.get(record.id).content == "RTX 3080 eGPU on a PCIe x2 link"
    memory.close()


def test_recall_still_works_when_the_embedder_is_down() -> None:
    memory = Memory(Store(":memory:"), embedder=_broken, embed_model="fake-embed")
    memory.store("RTX 3080 eGPU on a PCIe x2 link")
    assert memory.context_for("RTX 3080", limit=1)[0].content.startswith("RTX")
    memory.close()


def test_memories_missed_while_the_model_was_down_are_picked_up_later() -> None:
    store = Store(":memory:")
    down = Memory(store, embedder=_broken, embed_model="fake-embed")
    down.store("RTX 3080 eGPU on a PCIe x2 link")

    up = Memory(store, embedder=fake_embed, embed_model="fake-embed")
    assert up.index() == 1
    store.close()


# --- staleness ----------------------------------------------------------


def test_editing_a_memory_invalidates_its_vector(semantic_memory) -> None:
    """Otherwise recall keeps matching words the memory no longer contains —
    which would look like Kai remembering something you had corrected."""
    record = semantic_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    with semantic_memory._store._write() as connection:
        connection.execute(
            "UPDATE memories SET content = ? WHERE id = ?",
            ("I drink my espresso as a cortado", record.id),
        )
    assert semantic_memory._store.vectors("fake-embed") == []


def test_forgetting_a_memory_removes_its_vector(semantic_memory) -> None:
    record = semantic_memory.store("RTX 3080 eGPU on a PCIe x2 link")
    semantic_memory.forget(record.id)
    assert semantic_memory._store.vectors("fake-embed") == []


def test_vectors_from_another_model_are_ignored_not_compared() -> None:
    """A similarity between two different embedding spaces is a meaningless
    number that would still sort."""
    store = Store(":memory:")
    old = Memory(store, embedder=fake_embed, embed_model="old-model")
    old.store("RTX 3080 eGPU on a PCIe x2 link")

    new = Memory(store, embedder=fake_embed, embed_model="new-model")
    assert new._store.vectors("new-model") == []
    # And the memory counts as unembedded under the new model, so a backfill
    # repairs it rather than leaving it permanently invisible.
    assert new.index() == 1
    store.close()


# --- the two things fusion exposed --------------------------------------


def test_common_words_do_not_match_everything(lexical_memory) -> None:
    """FTS5 has no stopword list, so `I` used to match any memory containing
    it — mild noise alone, but under fusion it arrives at rank 1 and outvotes
    a real semantic hit."""
    lexical_memory.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)
    assert lexical_memory.search("what do I have") == []


def test_a_question_of_only_common_words_finds_nothing_by_keyword(
    lexical_memory,
) -> None:
    """No lexical signal means no lexical answer. `context_for` still has
    meaning and importance to fall back on."""
    lexical_memory.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)
    assert lexical_memory.search("I") == []


def test_such_a_question_is_still_answered_from_importance(lexical_memory) -> None:
    """A vague question must not receive an unrelated coffee preference."""
    lexical_memory.store(
        "I drink my espresso as a cortado", kind=Kind.PREFERENCE, importance=5
    )
    assert lexical_memory.context_for("what do I have", limit=2) == []


def test_real_words_are_still_searched(lexical_memory) -> None:
    lexical_memory.store("The host has an RTX 3080", kind=Kind.FACT)
    assert lexical_memory.search("what is my RTX") != []


def test_unrelated_memories_are_not_semantic_results(semantic_memory) -> None:
    """Cosine similarity is defined for every pair, so an unfiltered vector
    search ranks the whole database — including memories with no relationship
    to the question, which then earn rank credit under fusion."""
    semantic_memory.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)
    assert semantic_memory._semantic_ids("which flight did I book", 10) == []


def test_greetings_do_not_run_semantic_memory_search() -> None:
    """Even a broad embedding must not turn small talk into saved context."""
    memory = Memory(Store(":memory:"),
                    embedder=lambda texts: [[1.0] for _ in texts],
                    embed_model="fake-embed")
    try:
        memory.store("RTX 3080 eGPU on a PCIe x2 link", kind=Kind.FACT)
        memory.store("I drink my espresso as a cortado", kind=Kind.PREFERENCE)
        for prompt in ("Hi Kai, how are you?", "Hey, what's up?", "Good evening!"):
            assert memory.context_for(prompt) == []
        assert memory.context_for("Hi Kai, what graphics card do I have?")
    finally:
        memory.close()


def test_related_memories_are_semantic_results(semantic_memory) -> None:
    record = semantic_memory.store("Flight to Tokyo leaves from the airport")
    assert semantic_memory._semantic_ids("which trip did I book", 10) == [record.id]


# -- task prompts -------------------------------------------------------------


def _recording_embedder():
    """An embedder that remembers exactly what text it was handed."""
    seen: list[str] = []

    def embed(texts: Sequence[str]) -> list[list[float]]:
        seen.extend(texts)
        return [[1.0, 0.0, 0.0] for _ in texts]

    return seen, embed


def test_an_asymmetric_model_gets_its_task_prompts() -> None:
    """A document is embedded as a document and a query as a query.

    Asymmetric models are trained on prefixed text. Getting this backwards is
    not an error anything can catch — the vectors come back the right shape and
    merely mean less — which is why the task is a required argument rather than
    a defaulted one.
    """
    seen, embed = _recording_embedder()
    memory = Memory(Store(":memory:"), embedder=embed, embed_model="embeddinggemma")
    memory.store("RTX 3080 eGPU on a PCIe x2 link")
    memory.context_for("what graphics card do I have")

    documents = [t for t in seen if t.startswith("title: none | text: ")]
    queries = [t for t in seen if t.startswith("task: search result | query: ")]
    assert documents and queries
    assert "RTX 3080" in documents[0]
    assert "what graphics card" in queries[0]
    memory.close()


def test_an_unlisted_model_is_left_alone() -> None:
    """No prompts is right for a symmetric model and neutral for an unknown
    one. Guessing a prefix would be worse than sending none."""
    seen, embed = _recording_embedder()
    memory = Memory(Store(":memory:"), embedder=embed, embed_model="something-new")
    memory.store("RTX 3080 eGPU on a PCIe x2 link")
    assert seen == ["RTX 3080 eGPU on a PCIe x2 link"]
    memory.close()


def test_the_prompt_scheme_is_part_of_the_vector_space() -> None:
    """The same model with and without prompts makes two different spaces.

    Comparing across them yields a meaningless number that would still sort, so
    the scheme belongs in the identity — which is also what makes a change to
    PROMPT_SCHEMES re-embed rather than silently degrade.
    """
    prompted = Memory(
        Store(":memory:"), embedder=fake_embed, embed_model="embeddinggemma"
    )
    raw = Memory(Store(":memory:"), embedder=fake_embed, embed_model="something-new")
    assert prompted._vector_space == "embeddinggemma#gemma"
    assert raw._vector_space == "something-new#raw"
    prompted.close()
    raw.close()


def test_changing_the_scheme_invalidates_stored_vectors() -> None:
    """Not a migration: the vectors simply stop matching and index() refills."""
    store = Store(":memory:")
    before = Memory(store, embedder=fake_embed, embed_model="something-new")
    record = before.store("RTX 3080 eGPU on a PCIe x2 link")
    assert dict(store.vectors(before._vector_space))

    after = Memory(store, embedder=fake_embed, embed_model="embeddinggemma")
    assert not dict(store.vectors(after._vector_space))
    assert [r.id for r in store.unvectorised(after._vector_space, 10)] == [record.id]
    assert after.index() == 1
    assert dict(store.vectors(after._vector_space))
    after.close()
