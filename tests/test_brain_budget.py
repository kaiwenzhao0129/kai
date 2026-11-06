"""Context-window budgeting.

The thing being protected here is not politeness about token counts: it is that
an over-long prompt loses its *front*, and the front is the system prompt. Every
test about what `fit()` keeps is really a test that Kai does not silently forget
who it is halfway through a long conversation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kai.brain.budget import (
    MESSAGE_OVERHEAD_TOKENS,
    Budget,
    estimate_messages,
    estimate_tokens,
)
from kai.brain.messages import Message


def _message(role: str, size: int, marker: str = "x") -> Message:
    return Message(role=role, content=marker * size)


def _realistic(role: str, words: int) -> Message:
    """A message whose cost tracks real text.

    `"x" * 400` is one very long word, which the estimator correctly prices far
    below four hundred characters of prose. A fixture built from it stopped
    overflowing the moment the estimator learned what a word is.
    """
    return Message(role=role, content=" ".join(["about"] * words))


# --- estimating ---------------------------------------------------------


def test_empty_text_costs_nothing() -> None:
    assert estimate_tokens("") == 0


def test_ascii_is_counted_at_a_fraction_of_its_length() -> None:
    assert 0 < estimate_tokens("x" * 70) < 70


def test_cjk_counts_far_higher_than_ascii_per_character() -> None:
    """The failure this prevents: a Chinese conversation estimated at a
    quarter of its real size, overflowing the window without warning."""
    assert estimate_tokens("你好世界") == 4
    assert estimate_tokens("你好世界") > estimate_tokens("abcd")


def test_mixed_scripts_are_counted_piecewise() -> None:
    """English prose containing a Chinese name — the common case here."""
    assert estimate_tokens("hi 你好") == 2 + round(3 / 3.5)


def test_estimates_err_high_rather_than_low() -> None:
    """Under-estimating costs the system prompt; over-estimating costs a
    dropped turn. The estimator is tuned for the cheaper mistake."""
    text = "the quick brown fox jumps over the lazy dog"
    assert estimate_tokens(text) >= len(text.split())


def test_each_message_costs_more_than_its_text() -> None:
    """Role markers and separators are invisible in content but real in the
    window."""
    messages = [_message("user", 10), _message("assistant", 10)]
    raw = sum(estimate_tokens(m.content) for m in messages)
    with_overhead = raw + MESSAGE_OVERHEAD_TOKENS * len(messages)

    assert estimate_messages(messages) > raw
    # At least the per-message overhead, and never less than it: the safety
    # margin only ever adds.
    assert estimate_messages(messages) >= with_overhead
    assert estimate_messages(messages) > estimate_tokens("x" * 20)


# --- the budget itself --------------------------------------------------


def test_reserve_comes_out_of_the_window() -> None:
    assert Budget(context_tokens=8192, reserve_tokens=1024).prompt_limit == 7168


def test_prompt_limit_never_falls_below_one() -> None:
    """A reserve larger than the window is a configuration error caught in
    config; the budget still must not produce a negative limit."""
    assert Budget(context_tokens=100, reserve_tokens=500).prompt_limit == 1


# --- fitting ------------------------------------------------------------


def test_a_conversation_that_fits_is_returned_untouched() -> None:
    """The overwhelmingly common case: nothing is trimmed until it must be."""
    budget = Budget(context_tokens=4096, reserve_tokens=512)
    messages = [_message("system", 20), _message("user", 20)]
    assert budget.fit(messages) == messages


def test_empty_input_is_returned_empty() -> None:
    assert Budget(context_tokens=100, reserve_tokens=10).fit([]) == []


def _long_conversation() -> list[Message]:
    """One system prompt, eight turns, and a final question — each turn the
    same size, so what survives is unambiguous."""
    return [
        Message(role="system", content="S" * 35),
        *[
            Message(role="user" if i % 2 == 0 else "assistant", content=f"{i}" * 35)
            for i in range(8)
        ],
        Message(role="user", content="Q" * 35),
    ]


def test_trimming_keeps_the_system_prompt() -> None:
    budget = Budget(context_tokens=100, reserve_tokens=20)
    kept = budget.fit(_long_conversation())
    assert kept[0].role == "system"
    assert kept[0].content.startswith("S")


def test_trimming_keeps_the_question_being_asked() -> None:
    budget = Budget(context_tokens=100, reserve_tokens=20)
    kept = budget.fit(_long_conversation())
    assert kept[-1].content.startswith("Q")


def test_trimming_drops_the_oldest_turns_first() -> None:
    budget = Budget(context_tokens=100, reserve_tokens=20)
    original = _long_conversation()
    kept = budget.fit(original)
    assert len(kept) < len(original)
    dropped = [m for m in original if m not in kept]
    # Everything dropped is older than everything kept, ignoring the system
    # prompt, which is pinned regardless of age.
    newest_dropped = max(original.index(m) for m in dropped)
    oldest_kept_turn = min(original.index(m) for m in kept if m.role != "system")
    assert newest_dropped < oldest_kept_turn


def test_kept_turns_are_contiguous() -> None:
    """A conversation with holes punched in it reads as non-sequiturs."""
    budget = Budget(context_tokens=100, reserve_tokens=20)
    original = _long_conversation()
    kept = [m for m in budget.fit(original) if m.role != "system"]
    kept_indices = [original.index(m) for m in kept]
    assert kept_indices == list(range(kept_indices[0], kept_indices[-1] + 1))


def test_the_result_actually_fits() -> None:
    budget = Budget(context_tokens=100, reserve_tokens=20)
    assert budget.fits(budget.fit(_long_conversation()))


def test_an_unfittable_system_prompt_is_sent_anyway_and_warned_about(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Truncating the user's actual question would be worse than being slow,
    so the brain sends it, and says loudly that the fix is configuration."""
    budget = Budget(context_tokens=520, reserve_tokens=500)
    messages = [_message("system", 2000, "S"), _message("user", 50, "Q")]
    with caplog.at_level("WARNING"):
        kept = budget.fit(messages)
    assert kept == messages
    assert "KAI_BRAIN_CONTEXT" in caplog.text


def test_trimming_is_reported(caplog: pytest.LogCaptureFixture) -> None:
    """Silent trimming would be the same failure in a different place."""
    budget = Budget(context_tokens=100, reserve_tokens=20)
    with caplog.at_level("INFO"):
        budget.fit(_long_conversation())
    assert "trimmed conversation" in caplog.text


# -- tool schemas ------------------------------------------------------------
#
# The bug this module was written to prevent, which it had instead. Sixteen
# measurements against qwen3:14b showed the estimate under-counting by up to
# two and a half times, with a near-constant gap of 380-460 tokens — the
# signature of a fixed block nobody was counting rather than a wrong rate. It
# was the tool schemas: they travel beside the messages, so nothing looking at
# message content ever saw them.

from kai.brain.budget import SAFETY_FACTOR, estimate_tools  # noqa: E402

SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file inside the allowed paths.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File to read"}
                },
                "required": ["path"],
            },
        },
    }
]


def test_offering_no_tools_costs_nothing() -> None:
    assert estimate_tools([]) == 0


def test_tool_schemas_are_counted() -> None:
    """The regression. They are part of the prompt; nothing else sees them."""
    messages = [_message("user", 40)]
    without = estimate_messages(messages)
    with_tools = estimate_messages(messages, SCHEMAS)
    assert with_tools > without


def test_the_real_builtin_toolset_is_charged_realistically() -> None:
    """Compare the 415-token measurement to the schemas that were measured.

    The five schemas gained typed argument metadata after that measurement.
    Charging the larger current schemas while keeping the old 700-token ceiling
    conflates schema growth with a change in estimator accuracy.
    """
    from dataclasses import replace

    from kai.backend.agent import tool_schemas
    from kai.config import load_config
    from kai.tools import build_manager

    config = load_config(environ={"KAI_BRAIN_PROVIDER": "echo"})
    schemas = tool_schemas(build_manager(replace(config.tools, enabled=True)))
    measured_schemas = json.loads(
        (Path(__file__).parent / "fixtures/tool-schemas-2026-08-27.json").read_text(
            encoding="utf-8"
        )
    )
    measured_cost = estimate_tools(measured_schemas)
    current_cost = estimate_tools(schemas)
    assert 415 <= measured_cost < 700
    assert [item["function"]["name"] for item in schemas] == [
        item["function"]["name"] for item in measured_schemas
    ]

    # The new schema metadata costs tokens too. It must never be priced below
    # the measured vintage, or inflate faster than the serialized schema grew.
    measured_size = len(json.dumps(measured_schemas, separators=(",", ":")))
    current_size = len(json.dumps(schemas, separators=(",", ":")))
    assert current_size > measured_size
    assert current_cost >= measured_cost
    assert current_cost / current_size <= measured_cost / measured_size * 1.1


def test_the_estimate_errs_high_against_measured_reality() -> None:
    """Sixteen (estimate, actual) pairs recorded from a live orchestrator run.

    The old estimator produced the first number; the second is what Ollama
    counted. Re-deriving the fix against them asserts the property the module
    promises — that the number is never optimistic — rather than any particular
    constant.
    """
    tools_cost = 415  # what the five built-ins measured at
    observed = [
        (249, 659),
        (263, 679),
        (312, 742),
        (326, 762),
        (378, 829),
        (405, 866),
        (445, 881),
        (526, 944),
        (587, 995),
        (648, 1046),
        (709, 1097),
        (770, 1148),
        (604, 1042),
        (665, 1093),
        (726, 1144),
        (787, 1195),
    ]
    for old_estimate, actual in observed:
        corrected = round((old_estimate + tools_cost) * SAFETY_FACTOR)
        assert corrected >= actual, (
            f"still optimistic: {corrected} < {actual} (was {old_estimate})"
        )


def test_counting_tools_alone_would_not_have_been_enough() -> None:
    """Why SAFETY_FACTOR exists, pinned so nobody removes it as a fudge.

    Fixing only the missing schemas leaves ±5% of tokenizer noise, which landed
    under in ten of the sixteen measurements. A margin that nearly always holds
    is not a margin, because the failure it prevents is silent.
    """
    observed = [(405, 866), (378, 829), (312, 742)]
    assert all(old + 415 < actual for old, actual in observed)


def test_a_trim_charges_for_tools_before_keeping_any_turn() -> None:
    """Trimming to exactly the limit and then adding four hundred tokens of
    schemas would overflow by precisely the amount this prevents."""
    budget = Budget(context_tokens=700, reserve_tokens=100)
    messages = [
        Message(role="system", content="you are Kai"),
        *[_realistic("user", 100) for _ in range(6)],
    ]
    without = budget.fit(messages)
    with_tools = budget.fit(messages, SCHEMAS)

    assert len(without) < len(messages), "the fixture must actually trim"
    assert len(with_tools) < len(without), "tools must cost turns"
    assert budget.fits(with_tools, SCHEMAS)


def test_what_survives_a_trim_actually_fits() -> None:
    """The property that matters, with tools in play."""
    budget = Budget(context_tokens=800, reserve_tokens=200)
    messages = [
        Message(role="system", content="you are Kai"),
        *[_realistic("user", 80) for _ in range(8)],
        _realistic("user", 5),
    ]
    kept = budget.fit(messages, SCHEMAS)
    assert budget.fits(kept, SCHEMAS)
    assert kept[0].role == "system"
    assert kept[-1] is messages[-1], "the question being asked always survives"


# -- dense content -----------------------------------------------------------
#
# The second bug, found by measuring against the live model rather than by
# reasoning about it. Characters are the wrong unit: a tokenizer splits on
# boundaries, so `the` and `assistant` cost one token each. Dividing by a
# constant gets prose roughly right and everything else badly wrong - a
# directory listing measured at 1.91 characters per token where the estimator
# assumed 3.5.
#
# That content is not exotic. It is what `list_directory` returns and what the
# agent loop feeds straight back into the conversation.
#
# Every number below was measured against qwen3:14b on the host, counting the
# content alone: `prompt_eval_count` for the message minus the same for an
# empty one.

LISTING = "\n".join(
    f"/srv/media/Movies/Some.Film.{2000 + i}.1080p.BluRay.x264-GROUP.mkv"
    for i in range(30)
)
"""1829 characters, 959 real tokens. The old estimator said 523."""

PROSE = (
    "Kai is a local-first assistant that runs on hardware you own. Models, "
    "data and runtime state stay on the machine rather than in someone "
    "else's cloud."
) * 4
"""596 characters, 125 real tokens."""

MEASURED = [
    (LISTING, 959),
    (PROSE, 125),
    ("凯是一个本地优先的个人助理" * 10, 70),
    ("2026-08-27T16:14:22.481Z INFO kai.backend.agent running tool", 31),
]


def test_the_estimate_errs_high_on_every_measured_content_type() -> None:
    """The property the module promises, against real numbers rather than a
    formula re-derived from itself."""
    for text, actual in MEASURED:
        assert estimate_tokens(text) >= actual, f"optimistic on {text[:40]!r}"


def test_a_file_listing_is_not_priced_like_prose() -> None:
    """Separators, digits and newlines are about a token each. Pricing them at
    3.5 characters each is what under-counted this by nearly half."""
    assert estimate_tokens(LISTING) >= 959


def test_prose_is_not_wildly_over_priced_either() -> None:
    """Erring high is the point, but a large margin on ordinary text throws
    away context window for nothing."""
    assert 125 <= estimate_tokens(PROSE) < 125 * 1.6


def test_a_newline_costs_more_than_a_space() -> None:
    """Absorbed into the neighbouring token, a line break is not. Thirty lines
    of listing is thirty tokens, and pricing them as whitespace left the raw
    estimate under the real count with only the margin covering it."""
    lines = "\n".join(["alpha beta"] * 20)
    spaces = " ".join(["alpha beta"] * 20)
    assert estimate_tokens(lines) > estimate_tokens(spaces)


def test_word_length_matters_far_less_than_it_did() -> None:
    """`the` and `assistant` are one token each to a real tokenizer. Dividing
    by characters made the second three times the first; this is much closer,
    and errs on the expensive side."""
    short = estimate_tokens(" ".join(["the"] * 50))
    long = estimate_tokens(" ".join(["assistant"] * 50))
    assert long <= short * 2.0


def test_digits_and_symbols_cost_about_a_token_each() -> None:
    assert estimate_tokens("2026-08-27T16:14:22.481Z") >= 20


def test_cjk_is_still_counted_conservatively() -> None:
    """Measured at 1.68 characters per token and counted at one token per
    character regardless. Over-estimating a script is the cheap direction, and
    CJK tokenization varies more than the single sample measured."""
    text = "凯是一个本地优先的个人助理" * 10
    assert estimate_tokens(text) >= len(text)


def test_a_fixed_request_overhead_is_charged() -> None:
    """A proportional margin cannot cover a fixed cost, which is how a short
    tool-free call still came in over its estimate. A prompt containing only
    "hi" really costs 17 tokens."""
    assert estimate_messages([Message(role="user", content="hi")]) >= 17
