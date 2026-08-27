"""The knowledge graph.

Memory keeps what was said; this keeps what is true. Most of what follows is
about the difference: that a fact asserted twice is one fact, that every edge
knows where it came from, and that Kai declines to guess when a name is
ambiguous.
"""

from __future__ import annotations

import pytest

from kai.errors import EntityNotFoundError
from kai.knowledge import Kind, Knowledge, Source, normalise


@pytest.fixture
def graph():
    built = Knowledge.in_memory()
    yield built
    built.close()


@pytest.fixture
def homelab(graph):
    """The example from specs/15-knowledge.md, as a fixture."""
    graph.add(
        "Venus",
        Kind.MACHINE,
        aliases=["MS-01", "kaiwen-venus-series"],
        attributes={"vram": "12GB"},
        note="the always-on runtime",
    )
    graph.add("Gaming PC", Kind.MACHINE, aliases=["desktop-i5bam9i"])
    for subject, predicate, obj in [
        ("Venus", "contains", "RTX 3080"),
        ("Venus", "runs", "Ollama"),
        ("Ollama", "serves", "qwen3-14b"),
        ("Gaming PC", "contains", "RX 9070 XT"),
        ("Gaming PC", "runs", "LM Studio"),
    ]:
        graph.relate(subject, predicate, obj)
    return graph


# -- names -------------------------------------------------------------------


def test_names_are_matched_tolerantly():
    assert normalise("RX 9070 XT") == normalise("rx-9070-xt") == "rx 9070 xt"
    assert normalise("Gaming  PC") == "gaming pc"


def test_an_entity_is_found_by_any_of_its_aliases(homelab):
    assert homelab.one("MS-01").name == "Venus"
    assert homelab.one("kaiwen-venus-series").name == "Venus"
    assert homelab.one("venus").name == "Venus"


def test_an_ambiguous_name_returns_nothing_rather_than_guessing(graph):
    """A wrong edge is worse than a missing one - it reads back as true."""
    graph.add("Venus", Kind.MACHINE)
    graph.add("Venus", Kind.PLACE)
    assert graph.one("venus") is None
    assert len(graph.resolve("venus")) == 2


def test_merging_keeps_what_was_already_known(graph):
    """Learning a new alias must not discard existing attributes."""
    graph.add("Venus", Kind.MACHINE, attributes={"vram": "12GB"})
    merged = graph.add(
        "Venus", Kind.MACHINE, aliases=["MS-01"], attributes={"ram": "32GB"}
    )

    assert merged.attributes == {"vram": "12GB", "ram": "32GB"}
    assert "MS-01" in merged.aliases
    assert graph.size[0] == 1, "merged, not duplicated"


def test_the_same_name_under_two_kinds_is_two_things(graph):
    graph.add("Venus", Kind.MACHINE)
    graph.add("Venus", Kind.PLACE)
    assert graph.size[0] == 2


def test_an_unknown_entity_is_an_error(graph):
    with pytest.raises(EntityNotFoundError):
        graph.get(4242)


# -- relations ---------------------------------------------------------------


def test_relating_creates_either_end_if_it_is_unknown(graph):
    graph.relate("Gaming PC", "contains", "RX 9070 XT", subject_kind=Kind.MACHINE)
    assert graph.one("gaming pc").kind is Kind.MACHINE
    assert graph.one("rx 9070 xt") is not None


def test_the_same_fact_asserted_twice_is_one_fact(homelab):
    """Otherwise nightly extraction grows the graph without learning anything."""
    before = homelab.size[1]
    homelab.relate("Gaming PC", "runs", "LM Studio")
    homelab.relate("gaming  pc", "RUNS", "lm studio")
    assert homelab.size[1] == before


def test_a_predicate_is_normalised(graph):
    relation = graph.relate("A", "Works At", "B")
    assert relation.predicate == "works_at"


def test_a_conflicting_claim_is_surfaced_not_overwritten(homelab):
    """A machine can genuinely run two models, so overwriting would destroy a
    true fact to make room for another."""
    homelab.relate("Gaming PC", "runs", "Ollama")
    claims = {r.object for r in homelab.conflicts("Gaming PC", "runs")}
    assert claims == {"LM Studio", "Ollama"}


def test_a_thing_cannot_be_related_to_itself(graph):
    with pytest.raises(ValueError, match="itself"):
        graph.relate("Venus", "contains", "Venus")


def test_a_relation_needs_a_predicate(graph):
    with pytest.raises(ValueError, match="predicate"):
        graph.relate("A", "  ", "B")


# -- provenance --------------------------------------------------------------


def test_every_relation_records_where_it_came_from(graph):
    stated = graph.relate("Venus", "runs", "Ollama")
    guessed = graph.relate("Venus", "sits in", "the study", source=Source.MODEL)
    assert stated.source is Source.USER
    assert guessed.source is Source.MODEL


def test_a_bad_extraction_run_is_undone_without_touching_what_a_person_said(graph):
    graph.relate("Venus", "runs", "Ollama", source=Source.USER)
    graph.relate("Venus", "runs", "nonsense", source=Source.MODEL)
    graph.relate("Venus", "is", "a planet", source=Source.MODEL)

    assert graph.forget(Source.MODEL) == 2
    remaining = graph.relations(graph.one("venus").id)
    assert [r.object for r in remaining] == ["Ollama"]


def test_a_relation_can_point_back_at_its_sentence(graph):
    """Knowledge never stores the sentence; it links to the memory holding it."""
    relation = graph.relate(
        "Venus", "runs", "Ollama", source=Source.MODEL, memory_id=41
    )
    assert relation.memory_id == 41


# -- walking -----------------------------------------------------------------


def test_one_hop_is_what_touches_the_entity(homelab):
    around = homelab.around(homelab.one("gaming pc").id, depth=1)
    assert {r.describe() for r in around.relations} == {
        "Gaming PC contains RX 9070 XT",
        "Gaming PC runs LM Studio",
    }


def test_two_hops_follow_the_chain(homelab):
    """The property the brief asks for: machine -> runtime -> model."""
    homelab.relate("LM Studio", "serves", "Qwen3-14B")
    around = homelab.around(homelab.one("gaming pc").id, depth=2)
    assert "LM Studio serves qwen3-14b" in {r.describe() for r in around.relations}


def test_depth_is_bounded(homelab):
    """A neighbourhood that becomes the whole graph is not context."""
    assert homelab.around(homelab.one("venus").id, depth=99).depth == 3


def test_an_entity_with_no_edges_renders_honestly(graph):
    lonely = graph.add("Nothing", Kind.CONCEPT)
    assert "nothing linked yet" in graph.around(lonely.id).render()


def test_forgetting_an_entity_takes_its_edges(homelab):
    venus = homelab.one("venus")
    before = homelab.size[1]
    homelab.forget_entity(venus.id)
    assert homelab.size[1] == before - 2


# -- context -----------------------------------------------------------------


def test_context_recognises_things_named_in_a_sentence(homelab):
    context = homelab.context_for("can the gaming pc help venus with inference?")
    assert "Gaming PC contains RX 9070 XT" in context
    assert "Venus runs Ollama" in context


def test_context_prefers_the_longer_phrase(homelab):
    """'gaming pc' must win over anything shorter that also matches."""
    assert "Gaming PC" in homelab.context_for("tell me about the gaming pc")


def test_context_is_empty_when_nothing_is_recognised(homelab):
    assert homelab.context_for("what is the weather in Lisbon") == ""


def test_context_skips_an_ambiguous_mention(graph):
    graph.add("Venus", Kind.MACHINE)
    graph.add("Venus", Kind.PLACE)
    graph.relate("Kaiwen", "owns", "Something")
    assert "Venus" not in graph.context_for("tell me about venus")


# -- learning ----------------------------------------------------------------


def test_learning_records_what_a_model_proposed(graph):
    def extractor(prompt):
        return """[
          {"subject": "Gaming PC", "subject_kind": "machine",
           "predicate": "contains", "object": "RX 9070 XT", "object_kind": "concept"}
        ]"""

    learned = graph.learn("the gaming pc has an RX 9070 XT", extractor, memory_id=7)
    assert len(learned) == 1
    assert learned[0].source is Source.MODEL
    assert learned[0].memory_id == 7
    assert graph.one("gaming pc").kind is Kind.MACHINE


def test_learning_survives_a_model_that_wraps_its_json(graph):
    """A model told to reply with JSON only will still explain itself first."""

    def chatty(prompt):
        return (
            "Sure! Here are the relationships:\n```json\n"
            '[{"subject":"A","predicate":"uses","object":"B"}]\n```\n'
            "Let me know if you need more."
        )

    assert len(graph.learn("some text", chatty)) == 1


def test_an_unparseable_reply_learns_nothing_rather_than_guessing(graph):
    assert graph.learn("text", lambda prompt: "I could not find any facts.") == []
    assert graph.size == (0, 0)


def test_incomplete_proposals_are_dropped_individually(graph):
    def half_good(prompt):
        return """[
          {"subject": "A", "predicate": "uses", "object": "B"},
          {"subject": "C", "predicate": "uses"},
          {"predicate": "uses", "object": "D"}
        ]"""

    assert len(graph.learn("text", half_good)) == 1


def test_an_unknown_kind_becomes_concept_rather_than_failing(graph):
    """Losing a good fact over a bad label would be the wrong trade."""

    def odd(prompt):
        return (
            '[{"subject":"A","subject_kind":"spaceship",'
            '"predicate":"uses","object":"B"}]'
        )

    graph.learn("text", odd)
    assert graph.one("a").kind is Kind.CONCEPT


def test_learning_nothing_from_nothing(graph):
    assert graph.learn("   ", lambda prompt: "[]") == []
