"""Kai asking whether something is wrong with how it is functioning.

`specs/phase-4.md` §14, whose last line is the contract: **it generates
findings. It changes nothing.**

The tests that matter are about the difference between this and `checks.py`.
A check asks "does this hold right now"; every finding here is a statement no
single verdict could make. So each critic is tested on a *history* that no
individual run would look wrong in, and there is a test asserting that the
module cannot write anything at all.
"""

from __future__ import annotations

import pathlib
from datetime import UTC, datetime, timedelta

from kai.observability.critique import (
    ENOUGH,
    WINDOW,
    Finding,
    Severity,
    review,
)
from kai.observability.models import CheckResult, Generation, Verdict

NOW = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)


def run(name: str, verdict: Verdict, *, n: int, at: datetime | None = None, start=0):
    """`n` consecutive results, newest last, with descending ids handled by
    `review` itself."""
    return [
        CheckResult(
            id=start + i,
            at=(at or NOW) - timedelta(minutes=30 * (n - i)),
            name=name,
            verdict=verdict,
            expected="e",
            observed="o",
            duration_ms=1.0,
        )
        for i in range(n)
    ]


def concerns(findings: list[Finding]) -> set[str]:
    return {f.concern for f in findings}


# -- it changes nothing -------------------------------------------------------


def test_the_module_cannot_write_anything() -> None:
    """The contract, asserted rather than promised.

    `phase-4.md` §14 ends "it generates findings, it changes nothing", and §16
    is emphatic that "Kai thinks something is better -> Kai changes itself" must
    never be the shape. The way that stays true is that there is no write in
    this file, so this reads the file.
    """
    import kai.observability.critique as module

    source = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    for forbidden in ("INSERT", "UPDATE ", "DELETE", "_write(", "add_check", "commit("):
        assert forbidden not in source, forbidden


def test_it_needs_no_store_at_all() -> None:
    """A pure function of records, so it runs against a fixture, a file, or a
    copy of production with no backend anywhere."""
    assert review([]) == []
    assert review(run("x", Verdict.PASS, n=50)) == []


def test_severity_does_not_do_anything() -> None:
    """Ordering only. A severity that triggered something would be the first
    step of what §16 forbids."""
    findings = review(run("x", Verdict.FAIL, n=50), failing_since={}, now=NOW)
    assert all(isinstance(f.severity, Severity) for f in findings)
    assert all(hasattr(f, "summary") and hasattr(f, "evidence") for f in findings)


# -- a check that cannot look -------------------------------------------------


def test_mostly_skipped_is_reported() -> None:
    """The documented failure this exists for: `_memory_recalls_what_it_stored`
    called a method that never existed, reported SKIPPED every run, and was
    found by accident.

    Live on this host too - `brain-answers-quickly` skipped 63 of its last 100
    runs while `/health` counted it as not-failing.
    """
    history = run("q", Verdict.SKIPPED, n=63) + run("q", Verdict.PASS, n=37, start=100)
    findings = review(history, now=NOW)
    assert "could-not-look" in concerns(findings)
    assert "skipped 63 of the last 100" in next(
        f.evidence for f in findings if f.concern == "could-not-look"
    )


def test_occasional_skipping_is_not_reported() -> None:
    """A check that skips sometimes is doing its job. One that mostly skips is
    not a check."""
    history = run("q", Verdict.SKIPPED, n=10) + run("q", Verdict.PASS, n=90, start=100)
    assert "could-not-look" not in concerns(review(history, now=NOW))


def test_a_young_check_is_not_judged() -> None:
    """A check added an hour ago that skipped twice has told us nothing, and
    saying so on the day somebody adds a check is when it would do most harm to
    the habit of reading findings."""
    assert review(run("new", Verdict.SKIPPED, n=ENOUGH - 1), now=NOW) == []


# -- failing over time --------------------------------------------------------


def test_failing_often_is_reported_even_when_currently_green() -> None:
    """The whole argument for this file. During the thirty-hour outage a green
    light stayed green because nothing looked at how often it had been red."""
    history = run("brain", Verdict.FAIL, n=62) + run(
        "brain", Verdict.PASS, n=38, start=100
    )
    findings = review(history, now=NOW)
    reported = next(f for f in findings if f.concern == "fails-often")
    assert reported.severity is Severity.SERIOUS
    assert "62 failures in the last 100" in reported.evidence
    # And the most recent verdict is a pass, which is the point.
    assert history[-1].verdict is Verdict.PASS


def test_rare_failures_are_not_reported() -> None:
    history = run("x", Verdict.FAIL, n=3) + run("x", Verdict.PASS, n=97, start=100)
    assert "fails-often" not in concerns(review(history, now=NOW))


def test_never_passing_is_its_own_finding() -> None:
    """Different from failing often, and the difference is the useful part: a
    check that has never once passed is more likely to be wrong than the thing
    it tests."""
    findings = review(run("wrong", Verdict.FAIL, n=40), now=NOW)
    assert "never-passed" in concerns(findings)
    # Not both. `fails-often` would be the vaguer of the two statements.
    assert "fails-often" not in concerns(findings)


def test_a_check_that_only_ever_skipped_is_not_called_broken() -> None:
    """`could-not-look` already says it, and better. Two findings about one
    cause is how a list stops being read."""
    findings = review(run("q", Verdict.SKIPPED, n=40), now=NOW)
    assert concerns(findings) == {"could-not-look"}


# -- flapping -----------------------------------------------------------------


def test_alternating_verdicts_are_reported() -> None:
    """Unreliable rather than broken, and invisible to every other view - no
    single verdict can show it."""
    history = [
        run("f", Verdict.PASS if i % 2 else Verdict.FAIL, n=1, start=i * 10)[0]
        for i in range(40)
    ]
    findings = review(history, now=NOW)
    assert "flapping" in concerns(findings)


def test_a_block_of_failures_is_not_flapping() -> None:
    """Real faults arrive in blocks: an outage fails every run until it is
    fixed. Measured on this host, the worst any check managed was two verdict
    changes in sixty runs, which is why the threshold sits where it does."""
    history = run("b", Verdict.FAIL, n=40) + run("b", Verdict.PASS, n=60, start=100)
    assert "flapping" not in concerns(review(history, now=NOW))


# -- broken for a long time ---------------------------------------------------


def test_failing_since_last_week_is_its_own_finding() -> None:
    """ "Failing" is an incident. "Failing since Tuesday" is a decision somebody
    made without noticing they made it."""
    history = run("b", Verdict.PASS, n=30) + run("b", Verdict.FAIL, n=30, start=100)
    findings = review(history, failing_since={"b": NOW - timedelta(days=6)}, now=NOW)
    reported = next(f for f in findings if f.concern == "long-broken")
    assert "6 day" in reported.summary
    assert reported.severity is Severity.SERIOUS


def test_a_fresh_failure_is_not_called_a_decision() -> None:
    history = run("b", Verdict.PASS, n=30) + run("b", Verdict.FAIL, n=30, start=100)
    findings = review(history, failing_since={"b": NOW - timedelta(hours=2)}, now=NOW)
    assert "long-broken" not in concerns(findings)


# -- a check that stopped ------------------------------------------------------


def test_a_check_that_stopped_while_others_carried_on() -> None:
    """Catches a check deleted from the registry, or one throwing before it can
    report. A registry cannot notice its own absence."""
    stale = run("gone", Verdict.PASS, n=30, at=NOW - timedelta(hours=20))
    live = run("alive", Verdict.PASS, n=30, at=NOW, start=1000)
    findings = review(stale + live, now=NOW)
    reported = next(f for f in findings if f.concern == "stopped-running")
    assert reported.subject == "gone"


def test_a_backend_that_was_simply_off_is_not_nine_findings() -> None:
    """Measured against the newest result of *any* check rather than the clock.
    A machine off all week has not stopped running any particular check, and
    saying so once per check would bury the fact that matters."""
    old = NOW - timedelta(days=5)
    history = (
        run("a", Verdict.PASS, n=30, at=old)
        + run("b", Verdict.PASS, n=30, at=old, start=1000)
        + run("c", Verdict.PASS, n=30, at=old, start=2000)
    )
    assert "stopped-running" not in concerns(review(history, now=NOW))


# -- generations ---------------------------------------------------------------


def calls(model: str, *, n: int, bad: int):
    return [
        Generation(
            id=i,
            at=NOW,
            trace=None,
            node="local",
            model=model,
            duration_ms=100.0,
            tokens=10,
            prompt_tokens=5,
            ok=i >= bad,
            error="connection refused" if i < bad else None,
        )
        for i in range(n)
    ]


def test_failing_model_calls_are_reported_per_model() -> None:
    """ "Calls are failing" is not useful until it says which."""
    findings = review([], calls("qwen3:14b", n=100, bad=30), now=NOW)
    reported = next(f for f in findings if f.concern == "generations-failing")
    assert reported.subject == "qwen3:14b"
    assert "connection refused" in reported.evidence


def test_a_healthy_model_is_not_reported() -> None:
    assert review([], calls("qwen3:14b", n=100, bad=0), now=NOW) == []


def test_too_few_calls_to_judge() -> None:
    assert review([], calls("new-model", n=5, bad=5), now=NOW) == []


# -- ordering and shape --------------------------------------------------------


def test_findings_are_ordered_by_severity_then_stably() -> None:
    """A diff between two runs should mean something."""
    history = (
        run("zebra", Verdict.FAIL, n=60)
        + run("apple", Verdict.FAIL, n=60, start=1000)
        + run("mid", Verdict.SKIPPED, n=60, start=2000)
    )
    findings = review(history, now=NOW)
    ranks = [f.severity for f in findings]
    assert ranks == sorted(ranks, key=lambda s: {"serious": 0, "worth-looking": 1}[s])
    assert review(history, now=NOW) == findings


def test_only_the_recent_window_is_judged() -> None:
    """All-time would report problems that were fixed, which is the fastest way
    to teach somebody to stop reading findings.

    On this host `tools-reachable` has skipped 454 of 786 runs all-time and
    passed every one of the last hundred - tools were off for a stretch.
    """
    history = run("t", Verdict.SKIPPED, n=400) + run(
        "t", Verdict.PASS, n=WINDOW, start=10_000
    )
    assert review(history, now=NOW) == []


# -- reaching a person ---------------------------------------------------------
#
# The part this repository keeps getting wrong. Eleven times now something has
# been built, tested, and wired to fewer places than the claim implied, so the
# endpoint and the page are asserted rather than assumed.


def recorded(client, name: str, verdict: Verdict, n: int) -> None:
    store = client.app.state.recorder._store  # noqa: SLF001
    for _ in range(n):
        store.add_check(
            name=name, verdict=verdict, expected="e", observed="o", duration_ms=1.0
        )


def test_the_endpoint_returns_findings(client) -> None:
    recorded(client, "brain", Verdict.FAIL, 40)
    recorded(client, "brain", Verdict.PASS, 60)
    body = client.get("/observability/critique").json()
    assert any(f["concern"] == "fails-often" for f in body)
    reported = next(f for f in body if f["concern"] == "fails-often")
    assert reported["subject"] == "brain"
    assert reported["evidence"]
    assert reported["severity"] in ("serious", "worth-looking", "noted")


def test_the_endpoint_is_empty_when_nothing_stands_out(client) -> None:
    recorded(client, "fine", Verdict.PASS, 60)
    assert client.get("/observability/critique").json() == []


def test_the_endpoint_runs_no_check_and_no_model(client, adapter) -> None:
    """Cheap enough to render on a page load. `/checks/run` uses the real model
    and takes seconds; this reads rows."""
    recorded(client, "brain", Verdict.FAIL, 40)
    recorded(client, "brain", Verdict.PASS, 60)
    before = len(adapter.seen)
    client.get("/observability/critique")
    assert len(adapter.seen) == before


def test_nothing_is_stored_by_asking(client) -> None:
    """A stored finding is a stale finding, and it would also be a second
    source of truth about the same history."""
    recorded(client, "brain", Verdict.FAIL, 40)
    recorded(client, "brain", Verdict.PASS, 60)
    recorder = client.app.state.recorder
    before = len(recorder.checks(limit=1000))
    client.get("/observability/critique")
    client.get("/observability/critique")
    assert len(recorder.checks(limit=1000)) == before


def test_the_console_shows_findings(client) -> None:
    recorded(client, "brain", Verdict.FAIL, 40)
    recorded(client, "brain", Verdict.PASS, 60)
    page = client.get("/console", headers={"Accept": "text/html"}).text
    assert "What Kai has noticed about itself" in page
    assert "failed 40% of the time" in page
    assert "62 failures" not in page  # the numbers are this run's, not a fixture's


def test_the_console_offers_nothing_that_acts_on_a_finding(client) -> None:
    """`phase-4.md` §14 ends "it generates findings, it changes nothing". An
    Approve next to one of these would be the first step of what §16 forbids.

    This asserted *no button at all* until the upgrade advisor arrived, and the
    assertion was right for as long as nothing else could be offered. Asking
    Kai what it would suggest is not acting on a finding - §16 puts advice at
    "recommend -> explain" and stops it before "approve" - so the test now says
    what it always meant: exactly one control, and it asks a question.
    """
    recorded(client, "brain", Verdict.FAIL, 40)
    recorded(client, "brain", Verdict.PASS, 60)
    page = client.get("/console", headers={"Accept": "text/html"}).text
    section = page[page.index("What Kai has noticed about itself") :]
    section = section[: section.index("<footer")] if "<footer" in section else section

    assert "<form" not in section
    assert section.count("<button") == 1
    assert 'id="show-advice"' in section
    for acting in ("approve", "apply", "dismiss", "fix it", "accept", "ignore"):
        assert acting not in section.lower(), acting


def test_the_console_says_so_when_nothing_stands_out(client) -> None:
    page = client.get("/console", headers={"Accept": "text/html"}).text
    assert "Nothing stands out in how Kai has been running" in page


def test_a_finding_is_escaped_on_the_page(client) -> None:
    """Check names and observed text reach the page, and one of them could
    contain a bracket."""
    recorded(client, "<script>x</script>", Verdict.FAIL, 40)
    recorded(client, "<script>x</script>", Verdict.PASS, 60)
    page = client.get("/console", headers={"Accept": "text/html"}).text
    assert "<script>x</script>" not in page
    assert "&lt;script&gt;" in page


# -- the diagnosis, not just the count -----------------------------------------


def said(name: str, verdict: Verdict, observed: str, *, n: int, start=0):
    return [
        CheckResult(
            id=start + i,
            at=NOW - timedelta(minutes=30 * (n - i)),
            name=name,
            verdict=verdict,
            expected="e",
            observed=observed,
            duration_ms=1.0,
        )
        for i in range(n)
    ]


def test_a_finding_carries_what_the_check_said() -> None:
    """Counting told us *that* something is wrong and threw away *what*.

    Measured on the first live run of the upgrade advisor: given "62 failures
    in the last 100 runs" it replied "investigate why brain-answers is failing
    frequently", which is the finding restated as a suggestion. The checks
    already write a diagnosis - "every registered node is offline" - and the
    first version of this module aggregated all of it away.
    """
    history = said("node", Verdict.FAIL, "every registered node is offline", n=40)
    history += said("node", Verdict.PASS, "local", n=60, start=1000)
    finding = next(f for f in review(history, now=NOW) if f.concern == "fails-often")
    assert finding.detail == "every registered node is offline"
    assert finding.as_dict()["detail"] == "every registered node is offline"


def test_the_newest_reason_wins() -> None:
    """A check that failed for two reasons this week is best described by the
    one still happening."""
    history = said("x", Verdict.FAIL, "old reason", n=20)
    history += said("x", Verdict.FAIL, "current reason", n=20, start=1000)
    # Passes too, or `never-passed` describes it instead - which is correct and
    # not what this test is about.
    history += said("x", Verdict.PASS, "fine", n=60, start=2000)
    finding = next(f for f in review(history, now=NOW) if f.concern == "fails-often")
    assert finding.detail == "current reason"


def test_a_skipped_check_reports_why_it_could_not_look() -> None:
    history = said("q", Verdict.SKIPPED, "2 in a row are needed to call it", n=63)
    history += said("q", Verdict.PASS, "84 tok/s", n=37, start=1000)
    finding = next(f for f in review(history, now=NOW) if f.concern == "could-not-look")
    assert "2 in a row are needed" in finding.detail


def test_a_finding_with_nothing_to_add_says_nothing() -> None:
    history = said("x", Verdict.FAIL, "", n=40) + said(
        "x", Verdict.PASS, "", n=60, start=1000
    )
    finding = next(f for f in review(history, now=NOW) if f.concern == "fails-often")
    assert finding.detail == ""


def test_the_detail_reaches_the_console_and_the_api(client) -> None:
    store = client.app.state.recorder._store  # noqa: SLF001
    for _ in range(40):
        store.add_check(
            name="node-present",
            verdict=Verdict.FAIL,
            expected="e",
            observed="every registered node is offline",
            duration_ms=1.0,
        )
    for _ in range(60):
        store.add_check(
            name="node-present",
            verdict=Verdict.PASS,
            expected="e",
            observed="local",
            duration_ms=1.0,
        )
    body = client.get("/observability/critique").json()
    assert body[0]["detail"] == "every registered node is offline"
    page = client.get("/console", headers={"Accept": "text/html"}).text
    assert "every registered node is offline" in page
