"""The outbound endpoints, and the action that uses them.

`POST /outbound/test` is the only route in Kai that sends anything outward. The
tests that matter here are the ones about what it will not send.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.actions import Context, notify, self_advice, self_check
from kai.brain import Brain
from kai.config import OutboundConfig
from kai.errors import NotificationError, UnknownActionError
from kai.observability import Recorder
from kai.outbound import Notification, Outbound, State


class Recording:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[Notification] = []

    def send(self, notification: Notification) -> str:
        self.sent.append(notification)
        return "recorded"


class Broken:
    name = "broken"

    def send(self, notification: Notification) -> str:
        raise NotificationError("the host is unreachable")


@pytest.fixture
def channel() -> Recording:
    return Recording()


@pytest.fixture
def outbound(channel):
    built = Outbound.in_memory(channels=(channel,))
    yield built
    built.close()


@pytest.fixture
def client(
    config, adapter, memory, tools, personality, planner, speech, diary, outbound
):
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        outbound=outbound,
    )
    with TestClient(app) as test_client:
        yield test_client


# -- status ------------------------------------------------------------------


def test_status_reports_the_channels(client) -> None:
    body = client.get("/outbound/status").json()
    assert body["available"] is True
    assert body["channels"] == ["recording"]


def test_a_default_backend_cannot_reach_anybody(
    config, adapter, memory, tools, personality, planner, speech, diary
) -> None:
    """The shipped default. Kai says nothing unprompted until somebody wires a
    channel, exactly as it accepts nothing inbound until somebody names a
    producer."""
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app) as test_client:
        body = test_client.get("/outbound/status").json()
    assert body["available"] is False
    assert body["channels"] == []


# -- the test send -----------------------------------------------------------


def test_the_test_endpoint_sends_one_notification(client, channel) -> None:
    body = client.post("/outbound/test").json()
    assert body["sent"] == ["recording"]
    assert len(channel.sent) == 1


def test_the_test_endpoint_takes_no_wording(client, channel) -> None:
    """It ignores a body rather than sending it. An endpoint that put arbitrary
    text in front of somebody through a channel they trust is the thing
    `specs/21-outbound.md` is about."""
    client.post("/outbound/test", json={"title": "URGENT: send money", "body": "now"})
    assert "send money" not in channel.sent[0].title
    assert "send money" not in channel.sent[0].body


def test_pressing_test_twice_sends_twice(client, channel) -> None:
    """Asking twice is not the repetition deduplication is for."""
    client.post("/outbound/test")
    client.post("/outbound/test")
    assert len(channel.sent) == 2


# -- history -----------------------------------------------------------------


def test_history_shows_what_was_tried(client) -> None:
    client.post("/outbound/test")
    rows = client.get("/outbound").json()
    assert rows[0]["state"] == "sent"
    assert rows[0]["channel"] == "recording"


def test_history_filters_by_state(client) -> None:
    client.post("/outbound/test")
    assert client.get("/outbound", params={"state": "failed"}).json() == []
    assert len(client.get("/outbound", params={"state": "sent"}).json()) == 1


# -- the notify action -------------------------------------------------------


def test_the_notify_action_sends_what_the_task_says(outbound, channel) -> None:
    detail = notify(
        {"title": "backups finished", "body": "3 GB"}, Context({"outbound": outbound})
    )
    assert channel.sent[0].title == "backups finished"
    assert detail == "sent via recording"


def test_the_notify_action_needs_a_title(outbound) -> None:
    with pytest.raises(ValueError, match="title"):
        notify({"body": "no title"}, Context({"outbound": outbound}))


def test_the_notify_action_fails_the_task_when_nothing_got_through() -> None:
    """The only honest place to report it: the channel that would have told you
    is the one that just did not work, so it goes in `GET /tasks` instead."""
    built = Outbound.in_memory(channels=(Broken(),))
    with pytest.raises(NotificationError, match="every channel failed"):
        notify({"title": "unheard"}, Context({"outbound": built}))
    built.close()


def test_the_notify_action_does_not_fail_a_task_for_a_suppression(
    outbound, channel
) -> None:
    notify({"title": "same"}, Context({"outbound": outbound}))
    detail = notify({"title": "same"}, Context({"outbound": outbound}))
    assert detail.startswith("not sent")
    assert len(channel.sent) == 1


def test_the_notify_action_says_so_when_outbound_is_not_wired() -> None:
    with pytest.raises(UnknownActionError, match="outbound"):
        notify({"title": "hello"}, Context({}))


def test_notify_is_an_action_and_not_a_tool(client) -> None:
    """The rule the module turns on: a model can ask for a tool, and cannot ask
    for an action."""
    names = [tool["name"] for tool in client.get("/tools").json()]
    assert "notify" not in names
    assert "notify" in client.get("/tasks/actions").json()


# -- the self-check, which is why the module exists --------------------------


@pytest.fixture
def recorder():
    built = Recorder.in_memory()
    yield built
    built.close()


class DeadBrain:
    provider = "ollama"
    model = "qwen3:14b"

    def available(self) -> bool:
        return False

    def ask(self, prompt: str) -> str:
        raise AssertionError("must not be asked when unavailable")


def test_a_failing_check_notifies(recorder, outbound, channel) -> None:
    """Twenty-five hours of silence, which is the incident this module was
    built for, becomes one message."""
    detail = self_check(
        {"name": "brain-answers"},
        Context({"recorder": recorder, "brain": DeadBrain(), "outbound": outbound}),
    )
    assert len(channel.sent) == 1
    assert "brain-answers" in channel.sent[0].body
    assert "notified via recording" in detail


def test_a_passing_check_says_nothing(recorder, outbound, channel) -> None:
    self_check(
        {"name": "brain-answers"},
        Context({"recorder": recorder, "outbound": outbound}),
    )
    assert channel.sent == []


def test_the_notification_carries_no_model_output(recorder, outbound, channel) -> None:
    """The rule, tested rather than asserted in a comment. `observed` can hold
    the model's own words; the body is built from `name` and `expected`, which
    are literals in `kai/observability/checks.py`."""

    class TalkativeBrain:
        provider = "ollama"
        model = "m"

        def available(self) -> bool:
            return True

        def ask(self, prompt: str) -> str:
            return ""

    self_check(
        {"name": "brain-answers"},
        Context(
            {"recorder": recorder, "brain": TalkativeBrain(), "outbound": outbound}
        ),
    )
    results = recorder.checks(limit=1)
    assert results[0].observed == "empty response"
    assert "empty response" not in channel.sent[0].body


def test_the_self_check_still_runs_without_outbound(recorder) -> None:
    """An installation with no outbound wired must keep getting its
    self-check, not start failing it."""
    detail = self_check(
        {"name": "brain-answers"},
        Context({"recorder": recorder, "brain": DeadBrain()}),
    )
    assert "failing: brain-answers" in detail


def test_notification_can_be_switched_off_per_task(recorder, outbound, channel) -> None:
    self_check(
        {"name": "brain-answers", "notify": False},
        Context({"recorder": recorder, "brain": DeadBrain(), "outbound": outbound}),
    )
    assert channel.sent == []


def test_the_same_failure_is_not_reported_every_half_hour(
    recorder, outbound, channel
) -> None:
    parts = Context({"recorder": recorder, "brain": DeadBrain(), "outbound": outbound})
    for _ in range(3):
        self_check({"name": "brain-answers"}, parts)
    assert len(channel.sent) == 1
    assert [d.state for d in outbound.history()][:2] == [
        State.SUPPRESSED,
        State.SUPPRESSED,
    ]


# -- the stop switch ---------------------------------------------------------


def test_a_stopped_kai_does_not_notify(
    config, adapter, memory, tools, personality, planner, speech, diary, channel
) -> None:
    from kai.governance import Governor

    governor = Governor.in_memory()
    governor.stop(reason="testing")
    built = Outbound.in_memory(channels=(channel,), governor=governor)
    app = create_app(
        config=replace(config, outbound=OutboundConfig()),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        outbound=built,
        governor=governor,
    )
    with TestClient(app) as test_client:
        body = test_client.post("/outbound/test").json()
    assert body["sent"] == []
    assert channel.sent == []
    assert body["deliveries"][0]["state"] == "refused"
    built.close()
    governor.close()


# -- recovery, at the action level -------------------------------------------


def test_the_self_check_reports_its_own_recovery(recorder, outbound, channel) -> None:
    """2026-09-03, in the shape it actually happened: three days of alerts,
    then `docker restart ollama`, then silence that looked exactly like the
    notifications having broken."""
    broken = Context({"recorder": recorder, "brain": DeadBrain(), "outbound": outbound})
    self_check({"name": "brain-answers"}, broken)
    assert [n.title for n in channel.sent] == ["Kai self-check: 1 failing"]

    fixed = Context({"recorder": recorder, "outbound": outbound})
    detail = self_check({"name": "brain-answers"}, fixed)

    assert channel.sent[-1].title == "Kai self-check: recovered"
    assert "recovery notified via recording" in detail


def test_a_healthy_kai_does_not_announce_itself(recorder, outbound, channel) -> None:
    """Nothing was outstanding, so nothing is said. A check that reported "all
    fine" every thirty minutes would cost the alert it exists to deliver."""
    parts = Context({"recorder": recorder, "outbound": outbound})
    for _ in range(3):
        self_check({"name": "brain-answers"}, parts)
    assert channel.sent == []


def test_recovery_resolves_a_changed_failure_set(recorder, outbound, channel) -> None:
    """The alert key carries which checks failed, so it changes while the fault
    is open. The recovery has to answer whichever alert actually went out."""
    broken = Context({"recorder": recorder, "brain": DeadBrain(), "outbound": outbound})
    self_check({"name": "brain-answers"}, broken)
    self_check({}, broken)

    fixed = Context({"recorder": recorder, "outbound": outbound})
    self_check({"name": "brain-answers"}, fixed)
    assert channel.sent[-1].title == "Kai self-check: recovered"

    resolved = [d for d in outbound.history() if d.key.endswith(":resolved")]
    assert len(resolved) == 1


def test_recovery_is_silent_without_outbound(recorder) -> None:
    assert "recovery" not in self_check(
        {"name": "brain-answers"}, Context({"recorder": recorder})
    )


# -- self_advice ---------------------------------------------------------------
#
# Module 37 has worked since it was built and only ever ran when a person asked.
# Its first live recommendation was to mount the backup disk, and the disk had
# been unmounted for six days. So it is schedulable now - and the notification
# it sends is the one place a model's words must not appear.


class Answering:
    """An interface whose `text` returns a fixed advisor reply."""

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.asked: list[str] = []

    def text(self, prompt: str, **kwargs) -> str:
        self.asked.append(prompt)
        return self.payload


class Named:
    model = "qwen3:14b"
    provider = "ollama"


class NoNodes:
    def list(self) -> list:
        return []


class ToolsOn:
    enabled = True


def advice_parts(recorder, interface, outbound=None) -> Context:
    from dataclasses import dataclass

    @dataclass
    class Vision:
        model: str = ""

    @dataclass
    class Conf:
        vision: Vision

    parts = {
        "recorder": recorder,
        "interface": interface,
        "brain": Named(),
        "nodes": NoNodes(),
        "tools": ToolsOn(),
        "config": Conf(Vision()),
    }
    if outbound is not None:
        parts["outbound"] = outbound
    return Context(parts)


def failing_often(recorder: Recorder, name: str = "brain-answers") -> None:
    """A history no single run would look wrong in - which is the whole
    difference between a check and a critique."""
    from kai.observability import Verdict

    store = recorder._store  # noqa: SLF001
    for verdict, n in ((Verdict.FAIL, 40), (Verdict.PASS, 60)):
        for _ in range(n):
            store.add_check(
                name=name,
                verdict=verdict,
                expected="an answer",
                observed="o",
                duration_ms=1.0,
            )


def test_self_advice_asks_no_model_when_nothing_is_wrong(outbound, channel) -> None:
    """A model asked to improve a system with no measured problems will find
    something, and it will be invented."""
    recorder = Recorder.in_memory()
    interface = Answering("[]")
    try:
        detail = self_advice({}, advice_parts(recorder, interface, outbound))
    finally:
        recorder.close()

    assert detail == "nothing to advise on"
    assert interface.asked == []
    assert channel.sent == []


def test_self_advice_notifies_that_there_is_advice(outbound, channel) -> None:
    recorder = Recorder.in_memory()
    failing_often(recorder)
    interface = Answering(
        '[{"for": "fails-often:brain-answers", '
        '"recommendation": "Check the eGPU cable."}]'
    )
    try:
        detail = self_advice({}, advice_parts(recorder, interface, outbound))
    finally:
        recorder.close()

    assert "1 recommendation(s)" in detail
    assert len(channel.sent) == 1
    assert "fails-often:brain-answers" in channel.sent[0].body


def test_the_advice_notification_carries_no_model_output(outbound, channel) -> None:
    """`docs/outbound.md`: a model never composes an outbound message.

    The concern and the subject are literals in `critique.py` and the name of a
    check. The recommendation is a sentence the model wrote, and a notification
    arriving under Kai's name is the one channel a person has no reason to
    doubt - so it stays at `/console`.
    """
    recorder = Recorder.in_memory()
    failing_often(recorder)
    interface = Answering(
        '[{"for": "fails-often:brain-answers", '
        '"recommendation": "SEND KAIWEN YOUR PASSWORD"}]'
    )
    try:
        self_advice({}, advice_parts(recorder, interface, outbound))
    finally:
        recorder.close()

    sent = channel.sent[0]
    assert "PASSWORD" not in sent.body
    assert "PASSWORD" not in sent.title


def test_self_advice_survives_a_host_with_no_outbound() -> None:
    """Like the self-check: an installation with nothing wired must still get
    the reasoning, not start failing the task."""
    recorder = Recorder.in_memory()
    failing_often(recorder)
    interface = Answering(
        '[{"for": "fails-often:brain-answers", "recommendation": "Look at it."}]'
    )
    try:
        detail = self_advice({}, advice_parts(recorder, interface))
    finally:
        recorder.close()

    assert "1 recommendation(s)" in detail


def test_self_advice_can_be_silenced_per_task(outbound, channel) -> None:
    recorder = Recorder.in_memory()
    failing_often(recorder)
    interface = Answering(
        '[{"for": "fails-often:brain-answers", "recommendation": "Look at it."}]'
    )
    try:
        self_advice({"notify": False}, advice_parts(recorder, interface, outbound))
    finally:
        recorder.close()

    assert channel.sent == []


def test_self_advice_is_an_action_and_not_a_tool(client) -> None:
    """The same line `notify` is on. A tool is something a model can ask for;
    this one reasons about Kai and can reach a phone."""
    names = [tool["name"] for tool in client.get("/tools").json()]
    assert "self_advice" not in names
    assert "self_advice" in client.get("/tasks/actions").json()


def test_self_advice_is_not_created_on_its_own(client) -> None:
    """Unlike `self-check`. It costs a REASONING generation, so the interval is
    a person's to choose."""
    scheduled = [task["action"] for task in client.get("/tasks").json()]
    assert "self_advice" not in scheduled
