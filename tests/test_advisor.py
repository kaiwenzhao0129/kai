"""Turning a finding into something a person can act on.

`specs/phase-4.md` §15, and §16 draws the line this file sits on:

    detect -> analyse -> recommend -> explain -> ask Kaiwen -> approve
    Never:  Kai thinks something is better -> Kai changes itself

This is `analyse -> recommend -> explain` and it stops dead at *ask Kaiwen*.

It is also the first thing in Kai that puts Kai's own findings into a model and
reads the answer back as though it meant something, so most of what is asserted
here is about what the advisor **refuses to believe**.
"""

from __future__ import annotations

import json

import pytest

from kai.observability.advisor import (
    MAX_RECOMMENDATIONS,
    Inventory,
    advise,
)
from kai.observability.critique import Finding, Severity

INVENTORY = Inventory(
    model="qwen3:14b",
    provider="ollama",
    nodes=("local (reachable)",),
    models=("qwen3:14b", "embeddinggemma"),
    tools_enabled=True,
)


def finding(concern="fails-often", subject="brain-answers", detail="") -> Finding:
    return Finding(
        concern=concern,
        subject=subject,
        severity=Severity.SERIOUS,
        summary=f"{subject} has failed 62% of the time recently.",
        evidence="62 failures in the last 100 runs",
        detail=detail,
    )


def replying(payload) -> tuple:
    """An advisor that returns `payload`, and the prompts it was given."""
    seen: list[str] = []

    def advisor(prompt: str) -> str:
        seen.append(prompt)
        return payload if isinstance(payload, str) else json.dumps(payload)

    return advisor, seen


# -- grounding ----------------------------------------------------------------


def test_no_findings_means_no_advice_and_no_model_call() -> None:
    """Not an optimisation. A model asked to find improvements in a system with
    no measured problems will find some, and they will be invented."""
    advisor, seen = replying([{"for": "x", "recommendation": "buy a bigger GPU"}])
    assert advise([], INVENTORY, advisor) == []
    assert seen == [], "the model was asked despite there being nothing to ask about"


def test_advice_for_an_unknown_finding_is_dropped() -> None:
    """The whole defence. The model can write any sentence it likes; it cannot
    attach one to a finding that does not exist.

    Same trade `memory._parse_memories` makes - a dropped line costs less than
    an invented one.
    """
    advisor, _ = replying(
        [
            {"for": "fails-often:brain-answers", "recommendation": "Check the eGPU."},
            {"for": "vram-pressure:gaming-pc", "recommendation": "Add more VRAM."},
        ]
    )
    out = advise([finding()], INVENTORY, advisor)
    assert [r.subject for r in out] == ["brain-answers"]
    assert all("VRAM" not in r.recommendation for r in out)


def test_the_measurement_travels_with_the_advice() -> None:
    """A recommendation on its own is an opinion. This one is meant to be
    arguable, so the finding it came from is carried verbatim."""
    advisor, _ = replying(
        [{"for": "fails-often:brain-answers", "recommendation": "Check the eGPU."}]
    )
    out = advise([finding()], INVENTORY, advisor)
    assert "62 failures in the last 100 runs" in out[0].because
    assert "failed 62%" in out[0].because


def test_one_recommendation_per_finding() -> None:
    """A model told to comment on one thing will sometimes comment twice."""
    advisor, _ = replying(
        [
            {"for": "fails-often:brain-answers", "recommendation": "First."},
            {"for": "fails-often:brain-answers", "recommendation": "Second."},
        ]
    )
    out = advise([finding()], INVENTORY, advisor)
    assert [r.recommendation for r in out] == ["First."]


def test_the_list_is_capped() -> None:
    """A page of advice is a page nobody reads."""
    findings = [finding(subject=f"check-{i}") for i in range(20)]
    advisor, _ = replying(
        [
            {"for": f"fails-often:check-{i}", "recommendation": f"do {i}"}
            for i in range(20)
        ]
    )
    assert len(advise(findings, INVENTORY, advisor)) == MAX_RECOMMENDATIONS


# -- what the model is told ----------------------------------------------------


def test_the_briefing_forbids_inventing_hardware() -> None:
    """§15's own example is "your gaming PC has significantly more capacity".

    Nothing records VRAM capacity - `Node` carries a name, a runtime, a status
    and the models it reported, and a model's `size_bytes` is how big it is,
    not how much room there is. Producing that sentence would mean inventing a
    number about hardware, which is the failure most likely to happen here and
    the one that would discredit everything else it says.
    """
    advisor, seen = replying([])
    advise([finding()], INVENTORY, advisor)
    prompt = seen[0]
    assert "You do NOT know how much memory any machine has" in prompt
    assert "Never state a capacity, a speed or a price" in prompt


def test_the_briefing_carries_facts_not_guesses() -> None:
    """The inventory is rendered by code from what the system reports. Nothing
    the model says can get into it."""
    advisor, seen = replying([])
    advise([finding()], INVENTORY, advisor)
    prompt = seen[0]
    assert "qwen3:14b via ollama" in prompt
    assert "local (reachable)" in prompt
    assert "embeddinggemma" in prompt
    assert "Tools: on" in prompt
    assert "Vision: off - no model is configured." in prompt


def test_it_says_when_vision_is_on() -> None:
    advisor, seen = replying([])
    advise([finding()], Inventory("m", "p", vision_model="qwen2.5vl:7b"), advisor)
    assert "Vision: qwen2.5vl:7b." in seen[0]


def test_the_finding_ids_are_offered_verbatim() -> None:
    advisor, seen = replying([])
    advise([finding()], INVENTORY, advisor)
    assert "id: fails-often:brain-answers" in seen[0]
    assert "evidence: 62 failures in the last 100 runs" in seen[0]


# -- a model having a bad day --------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "I'm afraid I can't help with that.",
        "",
        "{}",
        '{"for": "x"}',
        "[",
        '["just a string"]',
        "[{}]",
    ],
)
def test_an_unusable_reply_yields_nothing(reply: str) -> None:
    """Never raises. The findings are still true and still shown; only the
    commentary is missing, which is the right thing to lose."""
    advisor, _ = replying(reply)
    assert advise([finding()], INVENTORY, advisor) == []


def test_a_fenced_block_is_tolerated() -> None:
    """A model told to reply with JSON only will still sometimes explain
    itself first."""
    advisor, _ = replying(
        'Here is what I think:\n```json\n[{"for": "fails-often:brain-answers", '
        '"recommendation": "Check the eGPU seating."}]\n```\nHope that helps.'
    )
    out = advise([finding()], INVENTORY, advisor)
    assert out[0].recommendation == "Check the eGPU seating."


def test_a_model_that_raises_does_not_take_the_page_down() -> None:
    def broken(prompt: str) -> str:
        raise RuntimeError("connection refused")

    assert advise([finding()], INVENTORY, broken) == []


def test_an_empty_recommendation_is_dropped() -> None:
    """Skipping a finding is explicitly allowed, and an empty string is how a
    model says so badly."""
    advisor, _ = replying([{"for": "fails-often:brain-answers", "recommendation": ""}])
    assert advise([finding()], INVENTORY, advisor) == []


# -- nothing here acts ---------------------------------------------------------


def test_the_module_cannot_write_anything() -> None:
    """§16: "Kai thinks something is better -> Kai changes itself" must never be
    the shape. The way that stays true is that there is nothing here that
    could."""
    import pathlib

    import kai.observability.advisor as module

    source = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    for forbidden in ("INSERT", "UPDATE ", "DELETE", "subprocess", "_write(", "open("):
        assert forbidden not in source, forbidden


def test_a_recommendation_carries_nothing_to_act_on() -> None:
    """No id, no token, no endpoint. A person reads it and decides."""
    advisor, _ = replying(
        [{"for": "fails-often:brain-answers", "recommendation": "Check the eGPU."}]
    )
    fields = set(advise([finding()], INVENTORY, advisor)[0].as_dict())
    assert fields == {"concern", "subject", "recommendation", "because"}


# -- over HTTP -----------------------------------------------------------------


def recorded(client, name, verdict, n):

    store = client.app.state.recorder._store  # noqa: SLF001
    for _ in range(n):
        store.add_check(
            name=name, verdict=verdict, expected="e", observed="o", duration_ms=1.0
        )


def test_the_endpoint_advises_on_real_findings(client, adapter) -> None:
    from kai.observability.models import Verdict

    recorded(client, "brain-answers", Verdict.FAIL, 40)
    recorded(client, "brain-answers", Verdict.PASS, 60)
    adapter.reply = json.dumps(
        [{"for": "fails-often:brain-answers", "recommendation": "Check the eGPU."}]
    )
    body = client.post("/observability/advice").json()
    assert len(body) == 1
    assert body[0]["recommendation"] == "Check the eGPU."
    assert "62" not in body[0]["because"]  # this run's numbers, not a fixture's
    assert "40 failures" in body[0]["because"]


def test_the_endpoint_says_nothing_when_nothing_was_noticed(client, adapter) -> None:
    from kai.observability.models import Verdict

    recorded(client, "fine", Verdict.PASS, 60)
    before = len(adapter.seen)
    assert client.post("/observability/advice").json() == []
    assert len(adapter.seen) == before, "the model was asked with nothing to ask about"


def test_the_model_call_goes_through_the_router() -> None:
    """Not `brain.ask`.

    `test_no_new_unrouted_caller_appears` caught the first version of this line
    and was right to: an unrouted call is not recorded as a generation, which
    would have made the advisor's own model calls invisible to the very
    critique that reads generations. It would also have taken the nearest model
    rather than the best one, for a question where nobody is waiting.

    Asserted on the source, the way that guard is, because the property is
    "which door did it use" and no response body can show that.

    **Follows the code rather than the route.** The composition moved into
    `backend/advice.py` when the `self_advice` action became a second caller,
    and two copies of it would have drifted. The property is unchanged and is
    now asserted where the call actually lives - checking the route would now
    pass by finding nothing, which is the worst way for a guard to be green.
    """
    import ast
    import pathlib

    import kai.backend.advice as module

    tree = ast.parse(pathlib.Path(module.__file__).read_text(encoding="utf-8"))
    route = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "advice_from"
    )
    called = {
        node.func.attr
        for node in ast.walk(route)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert "text" in called, "the advisor should ask through the interface"
    assert "ask" not in called, "that is the unrouted door"

    source = ast.unparse(route)
    assert "TaskKind.REASONING" in source
    assert "Priority.QUALITY" in source


def test_the_console_offers_advice_but_nothing_to_approve(client) -> None:
    from kai.observability.models import Verdict

    recorded(client, "brain-answers", Verdict.FAIL, 40)
    recorded(client, "brain-answers", Verdict.PASS, 60)
    page = client.get("/console", headers={"Accept": "text/html"}).text
    assert 'id="show-advice"' in page
    assert "changes nothing" in page
    assert "showAdvice" in page


def test_the_briefing_carries_what_the_check_said() -> None:
    """The difference between advice and a restatement.

    Measured on the first live run: given only "62 failures in the last 100
    runs" the model replied "investigate why brain-answers is failing
    frequently". The checks write a diagnosis - "every registered node is
    offline" - and it was being aggregated away before it got here.
    """
    advisor, seen = replying([])
    advise([finding(detail="every registered node is offline")], INVENTORY, advisor)
    assert "the check said: every registered node is offline" in seen[0]


def test_a_finding_with_no_detail_adds_no_empty_line() -> None:
    advisor, seen = replying([])
    advise([finding()], INVENTORY, advisor)
    assert "the check said:" not in seen[0]
