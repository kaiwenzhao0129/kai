"""Memory - what Kai keeps, and what it deliberately does not.

**This module must not contain** AI reasoning or user interaction. It decides
*what* is worth keeping and *where* it goes; it never decides what a
conversation means. `summarize()` therefore takes a summariser function from the
caller rather than importing the brain - which is what keeps memory testable
without a model, and keeps the brain unaware that memory exists.

Two kinds of memory, because humans have two:

**Short-term** is the current conversation, stored verbatim as turns.
**Long-term** is distilled: facts, preferences, projects, decisions, summaries.

The goal is explicitly *not* to store every conversation. A system that
remembers everything is as unusable as one that remembers nothing - the useful
signal drowns. Long-term memories are written on purpose, deduplicated on
insert, and ranked by importance.

Specification: `specs/05-memory.md`
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from kai.config import Config, MemoryConfig
from kai.errors import MemoryNotFoundError
from kai.logging import get_logger
from kai.memory.models import Conversation, Kind, Record, Scope, Turn
from kai.memory.store import Store

__all__ = [
    "Memory",
    "Kind",
    "Scope",
    "Record",
    "Turn",
    "Conversation",
    "Summariser",
    "Distiller",
    "Embedder",
    "EVIDENCE_TO_PROMOTE",
    "is_small_talk",
    "NAME",
    "SPEC",
]

NAME = "memory"
SPEC = "specs/05-memory.md"

log = get_logger(__name__)


def is_small_talk(prompt: str) -> bool:
    """A greeting has no topic for saved-memory or vector search.

    Keep this deliberately narrow: a greeting followed by a real question
    (including a request to resume) must still reach topical recall.
    """
    words = re.findall(r"[a-z0-9]+", prompt.lower())
    if not words:
        return False
    greeted = False
    if words[0] in {"hi", "hello", "hey", "hiya", "yo"}:
        words = words[1:]
        greeted = True
    elif (
        len(words) >= 2
        and words[0] == "good"
        and words[1]
        in {
            "morning",
            "afternoon",
            "evening",
            "night",
        }
    ):
        words = words[2:]
        greeted = True
    while words and words[0] in {"kai", "there"}:
        words = words[1:]
    if words and words[-1] == "kai":
        words = words[:-1]
    remainder = " ".join(words)
    pleasantries = {
        "how are you",
        "how are you doing",
        "how are you today",
        "how s it going",
        "how is it going",
        "what s up",
        "what is up",
        "how s your day",
        "how is your day",
        "hope you are well",
    }
    return (greeted and not remainder) or remainder in pleasantries


Summariser = Callable[[str], str]
"""Turns conversation text into a summary. Supplied by the caller - the backend
wires the brain in. Memory never imports it."""

Distiller = Callable[[str], str]
"""Reads a transcript and proposes memories as JSON. Injected for the same
reason as `Summariser`: the model decides what a conversation *meant*, this
module decides what a memory *is*."""

Embedder = Callable[[Sequence[str]], list[list[float]]]
"""Turns text into vectors, one per input. Supplied by the caller for the same
reason as `Summariser`: memory decides what is worth remembering and how to
find it again, and never learns that a model exists."""

RRF_K = 60
"""The constant in reciprocal rank fusion, at its conventional value.

Lexical and semantic search return scores on incompatible scales - BM25 is
unbounded and corpus-relative, cosine similarity is bounded and absolute - so
combining the scores directly would require knowing both distributions. Fusing
*ranks* needs neither. The constant damps the top of each list so that one
engine's confident first place cannot alone outvote agreement further down."""

MIN_SIMILARITY = 0.15
"""Below this, a vector result is not a result.

Cosine similarity is defined for every pair of vectors, so an unfiltered
semantic search returns the entire database ranked - including memories with no
relationship to the question at all. Under fusion that is actively harmful: a
memory with similarity 0.0 arriving at rank 3 still earns rank credit and can
outscore a genuine match found by only one engine. The floor is deliberately
low; it exists to exclude the unrelated, not to judge the relevant."""

EVIDENCE_TO_PROMOTE: Final[int] = 3
"""Distinct sources a confirmed preference needs before it is a candidate for
becoming a trait.

Three, and the number is stated rather than measured because there is nothing
here to measure yet. The argument for it: one is the observation itself and
says nothing; two is a coincidence and is the number a single re-run of
distillation could reach if sources were not counted; three is the smallest
number that means "this keeps happening" - and a trait is the most permanent
thing in this system, so the threshold should be the one that is hard to reach
by accident rather than the one that promotes soonest.

Sources, not occasions. See `memory_evidence` in `store.py`."""

DUPLICATE_SIMILARITY = 0.92
"""Above this, two memories are the same fact worded differently.

Calibrated on this host's embedder (`embeddinggemma`) against the pair the
integration audit found sitting in production, plus pairs that must *not* be
merged:

    0.9970   "sister is named Sam"        | "sister is called Sam"
    0.9423   "The cat is named Bracket."  | "Bracket is the user's cat."
    0.8143   "sister is named Sam"        | "sister Sam lives in Boston."   <- more
    0.4937   "sister is named Sam"        | "cat is named Bracket."
    0.2057   "sister is named Sam"        | "the eGPU runs at gen 4 x2"

The gap between 0.8143 and 0.9423 is what the threshold sits in, and which side
that 0.8143 falls on is the whole design: it is the *same subject with extra
information*, and merging it would lose the extra. Recall returns five memories;
two phrasings of one fact took two of those five, together, forever.

Set from measurement rather than taste, and re-measure it if the embedding
model changes - a threshold calibrated on one vector space means nothing in
another."""

VECTOR_CANDIDATES = 4
"""How many times `limit` to pull from each engine before fusing. Fusion can
only reorder what it is given, so each side needs enough room to surface a
result the other missed - which is the entire point of running both."""


def _normalise(vector: Sequence[float]) -> tuple[float, ...]:
    """Scale a vector to unit length, so similarity is a dot product.

    Done once at write time rather than on every comparison: recall compares
    one query against every stored vector, so the division belongs on the side
    of the operation that happens once.
    """
    magnitude = sum(value * value for value in vector) ** 0.5
    if magnitude == 0:
        return tuple(vector)
    return tuple(value / magnitude for value in vector)


def _similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Cosine similarity of two already-normalised vectors."""
    return sum(a * b for a, b in zip(left, right, strict=False))


DISTIL_PROMPT = """Read the conversation and list what is worth remembering
about the user in a month's time.

Reply with JSON only, as a list of objects with these keys:
  kind, content, subject, importance

kind must be one of:
  preference - how they want you to behave
  decision   - a choice they made, so that it is not reopened later
  project    - work they are in the middle of, which will finish
  fact       - something true about them or their world that is none of the
               above

content is one short sentence, written about the user in the third person.
subject is one or two words naming what it is about, or null.
importance is 1 to 5, where 5 is something that changes how to answer almost
anything and 1 is a passing detail.

Before keeping anything, ask whether it will still be true in a month. What
they are doing this afternoon will not be, and is either a project or nothing.
Do not record the questions asked, the answers given, what the assistant did,
or anything about this conversation as an event. Return [] if the conversation
contained nothing durable, which is the common case for a short one.

Conversation:
"""

PERSONA_NOTE = """
In this conversation the assistant was {name}, a character the user chose to
talk to. What {name} said is {name}'s, never the user's: that {name} teased them
does not mean they like being teased. For a preference, add "only_with": true
when it is about how {name} in particular should treat them - a name only {name}
calls them, a game between the two of them - and leave it out when it is how
they want to be answered by anyone.
"""
"""Added to `DISTIL_PROMPT` for a conversation held with a persona.

Two jobs, both from `specs/language-canvas-persona.md` §3. Attribution first:
the transcript labels the character's lines with its name, so a persona's voice
does not become a fact about the user. Then scope: a preference that belongs to
one character is kept for that character (`Record.persona_id`), and everything
else stays shared, because it is about the user whoever is speaking."""


def _parse_memories(raw: str) -> list[dict]:
    """Pull the proposed memories out of whatever the model replied with.

    Deliberately the same shape as `knowledge._parse_proposals`, including its
    tolerance for a fenced block and for prose either side, because a model
    told to reply with JSON only will still sometimes explain itself first.

    Nothing is trusted. An unparseable reply yields nothing rather than
    raising: a distillation run that finds nothing is a normal night, and a
    model having a bad day must not be able to take a background job down.
    Unlike the knowledge parser this does *not* substitute a default kind for
    an unrecognised one - a memory filed under the wrong kind is recalled at
    the wrong times, and a dropped line costs less than a misfiled one.
    """
    text = raw.strip()
    if "```" in text:
        parts = text.split("```")
        text = max(parts, key=len).removeprefix("json").strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        return []

    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []

    # A summary is written by `summarize()` from the whole transcript, and is
    # the one kind the model may not propose: it would be proposing a
    # compressed conversation as though it were a durable fact about the user.
    allowed = {kind.value for kind in Kind} - {Kind.SUMMARY.value}

    proposals = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content", "")).strip()
        kind = str(item.get("kind", "")).strip().lower()
        if not content or kind not in allowed:
            continue
        subject = str(item.get("subject") or "").strip()
        try:
            importance = int(item.get("importance", 1))
        except (TypeError, ValueError):
            importance = 1
        proposals.append(
            {
                "kind": Kind(kind),
                "content": content,
                "subject": subject or None,
                "importance": max(1, min(5, importance)),
                # Strictly `true`: a model that writes "only_with": "no" has
                # not asked for anything to be kept apart.
                "only_with": item.get("only_with") is True,
            }
        )
    return proposals


MIN_CONTENT_LENGTH = 3
_FTS_TOKEN = re.compile(r"[\w']+")

STOPWORDS: frozenset[str] = frozenset({
    # articles, conjunctions, prepositions
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "so", "as",
    "of", "on", "in", "at", "to", "for", "from", "with", "by", "about",
    # pronouns and determiners
    "there", "here", "i", "me", "my", "we", "us", "our", "you", "your", "he",
    "she", "it", "its", "his", "her", "they", "them", "their", "this", "that",
    "these", "those",
    # question words
    "what", "which", "who", "whom", "whose", "how", "when", "where", "why",
    # auxiliaries
    "is", "are", "was", "were", "be", "been", "being", "am", "do", "does",
    "did", "have", "has", "had", "can", "could", "would", "should", "will",
    "shall", "may", "might", "must",
    # quantifiers and other high-frequency verbs
    "not", "no", "all", "any", "some", "get", "got",
})  # fmt: skip
"""Words too common to identify anything.

Not tuning - a correctness fix. FTS5 has no stopword list, so `what graphics
card do I have` searched for `I` as eagerly as for `graphics`, and any memory
containing the word "I" matched. On its own that was mild noise buried under
better matches; once results are fused with a second engine, a memory that
matched only on `I` arrives at rank 1 of the keyword list and outvotes a real
semantic hit. The list is English-only, which is fine: it filters words, and
FTS5's tokenizer emits a CJK run as a single token that none of these match."""


def _fts_query(text: str) -> str:
    """Turn free text into a safe FTS5 query.

    User input goes straight into MATCH, and FTS5 has its own syntax: bare
    `AND`, `*`, `"` or `:` would either error or silently mean something else.
    Each word is extracted and quoted, then OR-ed, so a question like
    `what's my GPU?` searches for its words rather than exploding.
    """
    tokens = [
        token for token in _FTS_TOKEN.findall(text) if token.lower() not in STOPWORDS
    ]
    # A question made entirely of common words - "what do I have?" - carries no
    # lexical signal at all, and matching it against every memory containing
    # "I" is noise by definition. Better to return nothing and let meaning and
    # importance answer, which is what `context_for` falls back to.
    if not tokens:
        return '""'
    return " OR ".join(f'"{token}"' for token in tokens)


EmbedTask = Literal["query", "document"]

PROMPT_SCHEMES: Final[dict[str, tuple[str, str, str]]] = {
    # model family -> (scheme name, query prompt, document prompt)
    "embeddinggemma": (
        "gemma",
        "task: search result | query: ",
        "title: none | text: ",
    ),
    "nomic-embed-text": ("nomic", "search_query: ", "search_document: "),
    "mxbai-embed-large": (
        "mxbai",
        "Represent this sentence for searching relevant passages: ",
        "",
    ),
}
"""Task prompts, per embedding model family.

Asymmetric embedding models are trained on prefixed text and are measurably
worse without it. Measured on the host with `embeddinggemma`, embedding "what
graphics card do I have" against four memories:

                                        raw     prefixed
    RTX 3080 eGPU on PCIe x2           0.5046   0.3800   <- the right answer
    Kai runs on a Minisforum Venus box 0.3535   0.1764
    I prefer short answers             0.3728   0.1007
    the deploy script refuses a dirty  0.3060   0.0617

The right memory wins either way, so this is not a correctness fix - recall
fuses by rank, and rank one is rank one. What changes is everything below it.
Raw, the three wrong answers sit in a 0.31-0.37 band and an unrelated
*preference* outranks a topical memory about the very machine in question;
prefixed, they spread from 0.06 to 0.18. Recall takes five, not one, so the
composition of the other four is most of what the model actually reads.

A model that is not listed gets no prompts, which is right for the symmetric
models and merely neutral for an asymmetric one nobody has characterised yet.
"""

RAW_SCHEME: Final[tuple[str, str, str]] = ("raw", "", "")


def _scheme_for(model: str | None) -> tuple[str, str, str]:
    """The prompt scheme for a model name, ignoring any `:tag`."""
    if not model:
        return RAW_SCHEME
    return PROMPT_SCHEMES.get(model.split(":", 1)[0].lower(), RAW_SCHEME)


class Memory:
    """Kai's memory. Owns a single SQLite file."""

    def __init__(
        self,
        store: Store,
        embedder: Embedder | None = None,
        embed_model: str | None = None,
    ) -> None:
        self._store = store
        self._embedder = embedder if embed_model else None
        self._embed_model = embed_model
        self._scheme = _scheme_for(embed_model)

    @classmethod
    def from_config(
        cls,
        config: Config | MemoryConfig,
        embedder: Embedder | None = None,
        embed_model: str | None = None,
    ) -> Memory:
        """Build memory, optionally with semantic recall.

        The embedder is passed in rather than constructed here. Memory must not
        import the brain - the backend owns the wiring, as it does for the
        summariser.
        """
        section = config.memory if isinstance(config, Config) else config
        log.info(
            "memory at %s (recall: %s)",
            section.path,
            f"keyword + {embed_model}" if embed_model and embedder else "keyword",
        )
        return cls(Store(section.path), embedder=embedder, embed_model=embed_model)

    @classmethod
    def in_memory(cls) -> Memory:
        """An ephemeral instance, for tests and for trying things out."""
        return cls(Store(":memory:"))

    @property
    def semantic(self) -> bool:
        """Whether recall has vectors available as well as keywords."""
        return self._embedder is not None

    @property
    def path(self) -> Path:
        return self._store.path

    def close(self) -> None:
        self._store.close()

    def checkpoint(self) -> tuple[int, int, int]:
        """Checkpoint the episodic/long-term SQLite WAL before shutdown."""
        return self._store.checkpoint()

    @property
    def automatic_learning_enabled(self) -> bool:
        """Whether automatic conversation-to-memory distillation is enabled."""
        return self._store.automatic_learning_enabled()

    def set_automatic_learning_enabled(self, enabled: bool) -> None:
        """Pause or resume automatic distillation; preserve existing records."""
        self._store.set_automatic_learning_enabled(enabled)

    # -- long-term --------------------------------------------------------

    def store(
        self,
        content: str,
        *,
        kind: Kind = Kind.FACT,
        subject: str | None = None,
        importance: int = 1,
        source: str | None = None,
        inferred: bool = False,
        persona_id: str | None = None,
    ) -> Record:
        """Remember something. Idempotent for identical content.

        `persona_id` keeps a *preference* for one persona (`Record.persona_id`).
        Any other kind is about the user and is always shared, so the argument
        is ignored for it. The same preference reached under a second persona
        becomes shared - see `Store.add_memory`.

        `inferred=True` says Kai worked this out rather than being told it, and
        the memory is stored **unconfirmed**. Stated by the caller rather than
        guessed from the `source` string, because the caller is the only thing
        that actually knows - and a rule that depends on parsing
        `"conversation:7"` is a rule that breaks the first time somebody writes
        a different source.

        Trivial content is rejected rather than stored: the cheapest way to keep
        memory useful is to not fill it with noise in the first place.
        """
        content = content.strip()
        if len(content) < MIN_CONTENT_LENGTH:
            raise ValueError(
                f"content is too short to be worth remembering: {content!r}"
            )
        importance = max(1, min(5, importance))
        if kind is not Kind.PREFERENCE:
            persona_id = None

        # Embedded once, before the insert, and used twice: to ask whether this
        # is already remembered, and as the stored vector if it is not. The
        # write already paid for an embedding afterwards, so recognising a
        # duplicate is free rather than an added cost.
        #
        # `task="document"` and not `"query"`. This compares a thing being
        # remembered against things already remembered, so both sides must be
        # embedded under the same prompt scheme - a cross-scheme similarity
        # comes back the right shape and means less, which is the failure that
        # cannot be caught by looking at it.
        vectors = self._vectors_for([content], task="document")
        vector = vectors[0] if vectors else None

        if vector is not None:
            already = self._same_as(vector, kind)
            if already is not None:
                # Treated exactly as an identical string is: the higher
                # importance wins and the memory is touched. Storing the second
                # phrasing would spend a second recall slot saying the first
                # thing again.
                self._store.touch_memory(already.id, importance)
                if already.persona_id is not None and already.persona_id != persona_id:
                    # Reached under another persona, or with none: about the
                    # user, not about one character.
                    self._store.widen_memory(already.id)
                seen = self._store.record_evidence(already.id, source)
                refreshed = self._store.get_memory(already.id)
                assert refreshed is not None
                log.info(
                    "already remembered as #%s (%d source%s)",
                    already.id,
                    seen,
                    "" if seen == 1 else "s",
                )
                return refreshed

        memory_id = self._store.add_memory(
            kind,
            content,
            subject,
            importance,
            source,
            confirmed=not inferred,
            persona_id=persona_id,
        )
        # Both branches of `add_memory` land here - a fresh insert and an
        # identical string that conflicted - and both are an observation. The
        # first gives the memory its evidence of one; the second is a genuine
        # repeat if it came from somewhere new and nothing if it did not.
        self._store.record_evidence(memory_id, source)
        record = self._store.get_memory(memory_id)
        assert record is not None  # just written
        log.debug("stored %s #%s", kind.value, memory_id)
        if vector is not None:
            self._store.set_vector(record.id, self._vector_space, vector)
        return record

    def _same_as(self, vector: Sequence[float], kind: Kind) -> Record | None:
        """The memory this one would merely repeat, if there is one.

        Kind has to match. A `fact` and a `summary` can describe the same
        events and are not the same thing - one is something to know, the other
        is a digest of a conversation - so merging across them would quietly
        delete a distinction the schema exists to keep.

        Candidates are gathered above the threshold *first* and filtered by kind
        afterwards, rather than taking the single best vector and checking its
        kind: the nearest neighbour may be a summary, and a genuine duplicate
        fact ranked behind it would then never be seen.
        """
        near = [
            (score, memory_id)
            for memory_id, other in self._store.vectors(self._vector_space)
            if (score := _similarity(vector, other)) >= DUPLICATE_SIMILARITY
        ]
        for _, memory_id in sorted(near, reverse=True):
            record = self._store.get_memory(memory_id)
            if record is not None and record.kind is kind:
                return record
        return None

    # -- vectors ----------------------------------------------------------

    @property
    def _vector_space(self) -> str:
        """What identifies the space these vectors live in.

        The model name alone is not enough. The same model with and without
        task prompts produces two different spaces, and a cosine similarity
        between them is a meaningless number that would still sort - so the
        scheme is part of the identity. Changing `PROMPT_SCHEMES` therefore
        invalidates the vectors it changed, automatically: `unvectorised()`
        starts returning them and `index()` re-embeds, which is the same
        backfill that turning embeddings on uses.
        """
        return f"{self._embed_model}#{self._scheme[0]}" if self._embed_model else ""

    def _vectors_for(
        self, texts: Sequence[str], *, task: EmbedTask
    ) -> list[tuple[float, ...]] | None:
        """Embed several texts, or return None if that is not possible now.

        `task` picks the prompt an asymmetric model expects. Getting it
        backwards is not an error anything can catch - the vectors come back
        the right shape and merely mean less - so it is required rather than
        defaulted.

        Never raises. Embedding is an *enhancement* to recall, not a
        precondition for it: a memory that cannot be vectorised is still
        remembered, still searchable by keyword, and still gets a vector later
        when `index()` runs. Letting the model take a write down with it would
        be the wrong trade in a module whose whole job is not losing things.
        """
        if self._embedder is None or not texts:
            return None
        prompt = self._scheme[1] if task == "query" else self._scheme[2]
        prompted = [prompt + text for text in texts] if prompt else list(texts)
        try:
            return [_normalise(vector) for vector in self._embedder(prompted)]
        except Exception as exc:
            log.warning(
                "could not embed %d text(s): %s", len(texts), type(exc).__name__
            )
            return None

    def _embed_record(self, record: Record) -> bool:
        """Give one memory a vector, if embedding is available."""
        vectors = self._vectors_for([record.content], task="document")
        if not vectors:
            return False
        self._store.set_vector(record.id, self._vector_space, vectors[0])
        return True

    def index(self, *, limit: int = 200, batch: int = 32) -> int:
        """Embed memories that have no vector yet, and report how many.

        This is what makes turning embeddings on a backfill rather than a
        migration: every memory written before the model existed, and every one
        written while it was unreachable, is simply missing a row here.

        Bounded by `limit` so that calling it at startup cannot turn into an
        unbounded job on a large database. Call it again to continue.
        """
        if self._embedder is None:
            return 0
        model = self._vector_space
        pending = self._store.unvectorised(model, limit)
        if not pending:
            return 0

        embedded = 0
        for start in range(0, len(pending), batch):
            chunk = pending[start : start + batch]
            vectors = self._vectors_for(
                [record.content for record in chunk], task="document"
            )
            if vectors is None:
                # The model went away mid-backfill. Keep what was done; the
                # rest is still pending and will be picked up next time.
                break
            for record, vector in zip(chunk, vectors, strict=True):
                self._store.set_vector(record.id, model, vector)
                embedded += 1

        log.info("embedded %d memories with %s", embedded, model)
        return embedded

    def index_turns(
        self, *, limit: int = 256, batch: int = 32, before: datetime | None = None
    ) -> int:
        """Index a bounded set of settled episodic turns with the local embedder."""
        if self._embedder is None:
            return 0
        model = self._vector_space
        pending = self._store.unvectorised_turns(model, limit, before)
        embedded = 0
        for start in range(0, len(pending), batch):
            chunk = pending[start : start + batch]
            vectors = self._vectors_for(
                [turn.content for turn in chunk], task="document"
            )
            if vectors is None:
                break
            for turn, vector in zip(chunk, vectors, strict=True):
                self._store.set_turn_vector(turn.id, model, vector)
                embedded += 1
        return embedded

    def search_turns_hybrid(
        self,
        query: str,
        *,
        limit: int = 5,
        scope: Scope | None = None,
        exclude_conversation: int | None = None,
    ) -> list[Turn]:
        """Fuse local FTS and embedding recall over episodic turns."""
        if not query.strip():
            return []
        lexical = self._store.search_turns(
            _fts_query(query), limit * VECTOR_CANDIDATES, scope, exclude_conversation
        )
        query_vector = self._vectors_for([query], task="query")
        semantic: list[Turn] = []
        if query_vector:
            ranked = sorted(
                (
                    (score, turn_id)
                    for turn_id, vector in self._store.turn_vectors(self._vector_space)
                    if (score := _similarity(query_vector[0], vector)) >= MIN_SIMILARITY
                ),
                reverse=True,
            )[: limit * VECTOR_CANDIDATES]
            by_id = self._store.turns_by_ids([turn_id for _, turn_id in ranked])
            semantic = [
                by_id[turn_id]
                for _, turn_id in ranked
                if turn_id in by_id
                and (
                    scope is None
                    or by_id[turn_id].persona_id in (None, scope.persona_id)
                )
                and by_id[turn_id].conversation_id != exclude_conversation
            ]
        ranks: dict[int, float] = {}
        turns: dict[int, Turn] = {}
        for results in (lexical, semantic):
            for rank, turn in enumerate(results, 1):
                turns[turn.id] = turn
                ranks[turn.id] = ranks.get(turn.id, 0.0) + 1 / (RRF_K + rank)
        ordered = sorted(ranks, key=lambda key: ranks[key], reverse=True)[:limit]
        return [turns[key] for key in ordered]

    def _semantic_ids(self, prompt: str, limit: int) -> list[int]:
        """Memory ids most similar in meaning to the prompt, best first.

        A linear scan over every stored vector. That is the right shape at this
        size - a few thousand memories is a few thousand dot products, well
        under the time the model will spend answering - and the wrong shape at a
        hundred thousand. The fix at that point is an index such as sqlite-vec,
        not a faster loop.
        """
        query = self._vectors_for([prompt], task="query")
        if not query:
            return []
        stored = self._store.vectors(self._vector_space)
        if not stored:
            return []
        ranked = sorted(
            (
                (score, memory_id)
                for memory_id, vector in stored
                if (score := _similarity(query[0], vector)) >= MIN_SIMILARITY
            ),
            reverse=True,
        )
        return [memory_id for _, memory_id in ranked[:limit]]

    def search(
        self,
        query: str,
        *,
        kind: Kind | None = None,
        limit: int = 10,
        scope: Scope | None = None,
    ) -> list[Record]:
        """Find memories matching free text, best match first."""
        if not query.strip():
            return []
        return self._store.search_memories(_fts_query(query), kind, limit, scope)

    def search_turns(self, query: str, *, limit: int = 10) -> list[Turn]:
        """Find things that were actually *said*, best match first.

        The counterpart to `search`, which searches what Kai distilled. Both
        are needed and they answer different questions: a memory says "the eGPU
        is on a PCIe 4.0 x2 link", a turn says what you asked about it at the
        time and how it was put.

        Goes through the same `_fts_query` as memories, so a question mark or a
        bare `AND` searches for words rather than erroring - and a question made
        entirely of common words matches nothing rather than everything.
        """
        if not query.strip():
            return []
        return self._store.search_turns(_fts_query(query), limit)

    def confirm(self, memory_id: int) -> Record:
        """Agree that an inferred memory may act.

        The rung the growth ladder turns on. `specs/phase-4.md` is explicit
        that no single conversation may permanently redefine Kai, and this is
        where a person says otherwise about one particular thing.
        """
        if not self._store.confirm_memory(memory_id):
            raise MemoryNotFoundError(f"no memory with id {memory_id}")
        record = self._store.get_memory(memory_id)
        assert record is not None
        log.info("confirmed %s #%s", record.kind.value, record.id)
        return record

    def observed(self, *, kind: Kind | None = None, limit: int = 20) -> list[Record]:
        """What Kai has worked out and nobody has agreed to.

        Nothing here is hidden - it is all in `recall` and searchable like any
        other memory. What it is not is *acting*: an unconfirmed preference
        does not shape replies. This is how a person sees what Kai would like
        to be allowed to assume.
        """
        return self._store.unconfirmed(kind, limit)

    def evidence_disagrees(self) -> list[tuple[int, int, int]]:
        """Memories whose evidence count is not what the recorded sources say.

        Always empty in a healthy database - `record_evidence` recomputes the
        count rather than incrementing it, so there is no arithmetic to get
        wrong. Exposed anyway, because the number gates promotion into
        personality and a cache nothing checks is a cache that is wrong for a
        week before anybody notices.
        """
        return self._store.evidence_disagrees()

    def evidence_for(self, memory_id: int) -> list[str]:
        """Which distinct sources produced this memory.

        `Record.evidence` is the count; this is what it counted. A number a
        person is asked to act on should be checkable.
        """
        return self._store.evidence_for(memory_id)

    def candidates(self, *, limit: int = 10) -> list[Record]:
        """Confirmed preferences seen often enough to be worth becoming a trait.

        The top of `specs/phase-4.md` §4's ladder, and the rung this method
        exists to make reachable:

            Observed -> Repeated -> Candidate -> Kaiwen confirms -> Learned

        **Two gates in series, not one.** `confirmed_at` says a preference may
        shape replies; being a candidate says it may become part of who Kai is.
        A preference that is not allowed to act once has no business being
        promoted however often it has been noticed, so this asks for both.

        Nothing here promotes anything. It reports what is ready, and a person
        does the rest - which is the same trade every write in this system
        makes.
        """
        return self._store.repeated(Kind.PREFERENCE, EVIDENCE_TO_PROMOTE, limit)

    def recall(
        self,
        *,
        kind: Kind | None = None,
        limit: int = 10,
        scope: Scope | None = None,
    ) -> list[Record]:
        """The most important memories, no query needed.

        Used to seed a conversation - preferences and projects a model should
        know before being asked anything. `scope` limits it to what one persona
        may see; none sees everything.
        """
        return self._store.recent_memories(kind, limit, scope)

    def recent_summaries(
        self,
        *,
        since: datetime,
        exclude_conversation: int | None = None,
        limit: int = 2,
    ) -> list[Record]:
        """What the last few conversations were about, newest first.

        Recency, where `context_for` is relevance. "What were we just talking
        about?" in a new session matches nothing by topic - the words are all
        about the asking - so without this the last conversation was out of
        reach until something in it happened to be mentioned again.
        """
        exclude = (
            f"conversation:{exclude_conversation}"
            if exclude_conversation is not None
            else None
        )
        return self._store.recent_summaries(since, exclude, limit)

    def last_activity(self) -> datetime | None:
        """When anyone last said anything to Kai, in any conversation."""
        return self._store.last_turn_at()

    def get(self, memory_id: int) -> Record:
        record = self._store.get_memory(memory_id)
        if record is None:
            raise MemoryNotFoundError(f"no memory with id {memory_id}")
        return record

    def forget(self, memory_id: int) -> None:
        """Delete a memory permanently.

        Not optional. Anything that remembers must be able to be told to stop.
        """
        if not self._store.delete_memory(memory_id):
            raise MemoryNotFoundError(f"no memory with id {memory_id}")
        log.info("forgot memory #%s", memory_id)

    def correct(self, memory_id: int, content: str) -> Record:
        """Replace a recollection with the user's explicit correction."""
        content = content.strip()
        if len(content) < MIN_CONTENT_LENGTH:
            raise ValueError("corrected memory is too short")
        if not self._store.correct_memory(memory_id, content):
            raise MemoryNotFoundError(f"no memory with id {memory_id}")
        return self.get(memory_id)

    def export(self) -> list[tuple[Record, list[str]]]:
        """All retained long-term memory and its inspectable source list."""
        return [
            (record, self.evidence_for(record.id))
            for record in self._store.all_memories()
        ]

    def source_forgotten(self, source: str) -> bool:
        return self._store.source_forgotten(source)

    def forgotten_turn_dates(self) -> set:
        return self._store.forgotten_turn_dates()

    def count(self) -> int:
        return self._store.count_memories()

    # -- short-term -------------------------------------------------------

    def start_conversation(self, title: str | None = None) -> Conversation:
        conversation_id = self._store.create_conversation(title)
        conversation = self._store.get_conversation(conversation_id)
        assert conversation is not None
        return conversation

    def active_conversation(
        self, day: str, *, new: bool = False, preferred_id: int | None = None
    ) -> Conversation:
        conversation_id = self._store.active_conversation(
            day, new=new, preferred_id=preferred_id
        )
        conversation = self._store.get_conversation(conversation_id)
        assert conversation is not None
        return conversation

    def current_active_conversation(self, day: str) -> Conversation | None:
        conversation_id = self._store.current_active_conversation(day)
        return (
            self._store.get_conversation(conversation_id) if conversation_id else None
        )

    def add_turn(
        self,
        conversation_id: int,
        role: str,
        content: str,
        *,
        persona_id: str | None = None,
        device_id: str | None = None,
    ) -> Turn:
        if self._store.get_conversation(conversation_id) is None:
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")
        turn_id = self._store.add_turn(
            conversation_id, role, content, persona_id, device_id
        )
        return next(
            turn for turn in self._store.turns(conversation_id) if turn.id == turn_id
        )

    def history(self, conversation_id: int, *, limit: int | None = None) -> list[Turn]:
        """Turns in chronological order. `limit` keeps the most recent."""
        if self._store.get_conversation(conversation_id) is None:
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")
        return self._store.turns(conversation_id, limit)

    def conversations(self, *, limit: int = 20) -> list[Conversation]:
        """Recent conversations, most recently active first.

        Added for the desktop client, which could start a conversation and
        never return to one: nothing listed them, so "remember" was true of the
        server and invisible in the only client a person actually used.
        """
        return self._store.list_conversations(limit)

    def conversation(self, conversation_id: int) -> Conversation:
        conversation = self._store.get_conversation(conversation_id)
        if conversation is None:
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")
        return conversation

    def delete_conversation(self, conversation_id: int) -> None:
        if not self._store.delete_conversation(conversation_id):
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")

    # -- by time ----------------------------------------------------------

    def turns_between(self, start: datetime, end: datetime) -> list[Turn]:
        """Every turn in `[start, end)`, oldest first, all conversations.

        Added for the diary, which asks what happened on a day rather than
        what happened in a conversation. Memory answers with the record and
        nothing else - what a day *was* is not a question this module has any
        business having an opinion about.
        """
        return self._store.turns_in(start, end)

    def memories_between(self, start: datetime, end: datetime) -> list[Record]:
        """Memories written or touched in `[start, end)`, oldest first."""
        return self._store.memories_in(start, end)

    # -- distillation -----------------------------------------------------

    def summarize(
        self,
        conversation_id: int,
        summariser: Summariser,
        *,
        subject: str | None = None,
    ) -> Record:
        """Compress a conversation into one long-term memory.

        `summariser` is injected. Memory decides *what* to summarise and where
        the result goes; it never decides what the conversation meant. That is
        the boundary this module exists to hold - and it is why this can be
        tested with `lambda text: "..."` and no model.
        """
        if self._store.source_forgotten(f"conversation:{conversation_id}"):
            raise ValueError("this conversation was forgotten for automatic memory")
        turns = self.history(conversation_id)
        if not turns:
            raise ValueError(f"conversation {conversation_id} has no turns")

        transcript = "\n".join(f"{turn.role}: {turn.content}" for turn in turns)
        summary = summariser(transcript).strip()
        if not summary:
            raise ValueError("summariser returned nothing")

        source = f"conversation:{conversation_id}"
        earlier = self._store.summary_of(source)
        if earlier is not None:
            # Summarised before and carried on since: one summary per
            # conversation, the latest, rather than a stack of them.
            self._store.rewrite_memory(earlier.id, summary)
            return self.get(earlier.id)
        return self.store(
            summary,
            kind=Kind.SUMMARY,
            subject=subject,
            importance=2,
            source=source,
        )

    def settled(self, before: datetime, *, limit: int = 20) -> list[Conversation]:
        """Conversations that have gone quiet and have never been distilled.

        The reason this is a query and not an event: nothing tells Kai a
        conversation is over. A window of silence is the only signal available,
        and it is a good enough one.
        """
        return self._store.settled_conversations(before, limit)

    def distil(
        self,
        conversation_id: int,
        distiller: Distiller,
        *,
        limit: int = 5,
        continue_if: Callable[[], bool] | None = None,
    ) -> list[Record]:
        """Read a conversation and keep the few things worth keeping.

        This is the piece that closes the oldest gap in this module: memories
        had to be written by hand, so Kai only remembered what someone thought
        to tell it to remember.

        The division of labour is the same one `summarize()` and
        `knowledge.learn()` use, and it is the reason this is testable without
        a model: **the distiller decides what the conversation meant; this
        method decides what a memory is.** A proposal with an unknown kind, no
        content, or content too short to be worth storing is dropped rather
        than guessed at - losing a good line to a strict parser is cheaper than
        filling long-term memory with the model's throat-clearing.

        `limit` is a ceiling on how many survive, applied after sorting by
        stated importance. A model asked for "the important things" in a long
        conversation will happily return thirty, and a memory system that
        accepts thirty per conversation is a memory system that will need to be
        turned off.

        Idempotent in practice rather than by design: `store()` collapses
        identical content, so distilling the same conversation twice is
        harmless when the model phrases things the same way and produces
        near-duplicates when it does not. That is the known consolidation gap,
        not a new one.
        """
        if self._store.source_forgotten(f"conversation:{conversation_id}"):
            raise ValueError("this conversation was forgotten for automatic memory")
        turns = self.history(conversation_id)
        if not turns:
            raise ValueError(f"conversation {conversation_id} has no turns")

        # Whose conversation this was. A switch always opens a new one, so the
        # assistant's turns name one persona; the most frequent wins anyway.
        spoke = [t.persona_id for t in turns if t.role == "assistant"]
        persona = max(set(spoke), key=spoke.count) if spoke else None
        name = persona.replace("-", " ").title() if persona else None

        def label(turn: Turn) -> str:
            # The character's lines under its name, so what it said is
            # attributed to it and never read as something about the user.
            if name and turn.role == "assistant":
                return f"assistant ({name})"
            return turn.role

        transcript = "\n".join(f"{label(turn)}: {turn.content}" for turn in turns)
        prompt = DISTIL_PROMPT
        if name:
            prompt = prompt.replace(
                "\nConversation:\n",
                PERSONA_NOTE.format(name=name) + "\nConversation:\n",
            )
        proposals = _parse_memories(distiller(prompt + transcript))
        if not proposals:
            log.info("distilling conversation %s produced nothing", conversation_id)
            return []

        proposals.sort(key=lambda item: item["importance"], reverse=True)
        kept = []
        for proposal in proposals[:limit]:
            # Automatic callers can stop writes if the owner pauses while the
            # model is still generating. Explicit callers retain the old
            # behavior by leaving this callback unset.
            if continue_if is not None and not continue_if():
                break
            try:
                kept.append(
                    self.store(
                        proposal["content"],
                        kind=proposal["kind"],
                        subject=proposal["subject"],
                        importance=proposal["importance"],
                        source=f"conversation:{conversation_id}",
                        # Kai worked this out from a transcript. A preference
                        # inferred from one passing remark must not start
                        # shaping every reply before anybody agrees to it.
                        inferred=True,
                        persona_id=persona if proposal["only_with"] else None,
                    )
                )
            except ValueError:
                log.info("dropped an invalid proposed memory")
        log.info(
            "kept %d memor%s of %d proposed from conversation %s",
            len(kept),
            "y" if len(kept) == 1 else "ies",
            len(proposals),
            conversation_id,
        )
        return kept

    def context_for(
        self, prompt: str, *, limit: int = 5, scope: Scope | None = None
    ) -> Sequence[Record]:
        """Memories worth putting in front of the model for this prompt.

        Search only for memories that match the question:

        1. **Keyword and meaning, fused.** Keyword search finds memories that
           share the prompt's words; vector search finds ones that share its
           sense. They fail differently, which is why both run: "what graphics
           card do I have" has no word in common with "RTX 3080 eGPU on PCIe
           x2", so keyword search cannot find it, while vector search will
           happily return something merely topical when an exact term was
           meant. Fusing ranks lets agreement between them win.
        Importance alone is not evidence of relevance. With no embedder this
        degrades to keyword search.
        """
        if not prompt.strip() or is_small_talk(prompt):
            return []
        return (
            self._fused(prompt, limit, scope)
            if self.semantic
            else list(self.search(prompt, limit=limit, scope=scope))
        )

    def _fused(
        self, prompt: str, limit: int, scope: Scope | None = None
    ) -> list[Record]:
        """Reciprocal rank fusion of the keyword and vector results.

        Each engine contributes `1 / (RRF_K + rank)` to every memory it
        returns. A memory both engines rank highly beats one that either ranks
        first alone, which is the behaviour worth having: agreement between two
        methods that fail in different ways is the strongest signal available
        without a reranking model.
        """
        depth = limit * VECTOR_CANDIDATES
        lexical = [
            record.id for record in self.search(prompt, limit=depth, scope=scope)
        ]
        semantic = self._semantic_ids(prompt, depth)
        if scope is not None:
            # The vector scan has no WHERE clause, so another persona's memory
            # is dropped here, before it can take a place in the ranking.
            visible = self._store.memories_by_ids(semantic)
            semantic = [i for i in semantic if i in visible and scope.sees(visible[i])]

        scores: dict[int, float] = {}
        for ranking in (lexical, semantic):
            for rank, memory_id in enumerate(ranking):
                scores[memory_id] = scores.get(memory_id, 0.0) + 1 / (RRF_K + rank + 1)

        ordered = sorted(scores, key=lambda memory_id: -scores[memory_id])[:limit]
        records = self._store.memories_by_ids(ordered)
        log.debug(
            "recall: %d keyword, %d semantic, %d fused",
            len(lexical),
            len(semantic),
            len(ordered),
        )
        return [records[memory_id] for memory_id in ordered if memory_id in records]
