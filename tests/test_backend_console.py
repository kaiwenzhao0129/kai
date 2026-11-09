"""Module 32: what is waiting for you, and who is allowed to answer it.

The page exists because v1's central safety property had no humane interface:
Kai stops before every write and asks, and answering meant reading JSON for
proposal ids and hand-writing a POST. So the tests that matter are the ones
about the queued writes and about who may approve them - the rest of the page is
status, and status that fails to render is a nuisance rather than a hazard.
"""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.backend.auth import COOKIE_PATHS, SAFE_METHODS, cookie_value
from kai.brain import Brain
from kai.brain.messages import Completion, ToolCall


class _Writer:
    """Drafts a plan, then asks to write a file - so a run ends up holding one."""

    name = "demo"

    def __init__(self, path: str) -> None:
        self.model = "demo-model"
        self.path = path
        self.calls = 0

    def complete(self, messages, tools=()):
        self.calls += 1
        if self.calls == 1:
            return Completion(text="1. Tidy the notes", model=self.model)
        if tools:
            return Completion(
                text="",
                model=self.model,
                tool_calls=[
                    ToolCall(
                        name="write_file",
                        arguments={"path": self.path, "content": "tidied"},
                    )
                ],
            )
        return Completion(text="Step done.", model=self.model)

    def available(self) -> bool:
        return True

    def list_models(self):
        return [self.model]


@pytest.fixture
def console(config, adapter, memory, personality, planner, diary, tmp_path):
    def make(brain_adapter=None, **kw):
        app = create_app(
            config=replace(
                config,
                tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
            ),
            brain=Brain(brain_adapter or adapter, system_prompt="SYS"),
            memory=memory,
            personality=personality,
            planner=planner,
            diary=diary,
            **kw,
        )
        return TestClient(app, raise_server_exceptions=False)

    return make


# -- the empty case ----------------------------------------------------------


def test_it_renders_with_nothing_waiting(console):
    with console() as client:
        page = client.get("/console")

    assert page.status_code == 200
    assert "Nothing is waiting for you" in page.text
    assert 'id="approval-credentials"' in page.text
    assert "only needed to approve or reject actions" in page.text


def test_the_control_page_lists_versioned_upgrade_milestones(console):
    with console() as client:
        page = client.get("/console").text

    assert 'href="#upgrades">Upgrades</a>' in page
    assert 'id="upgrades"' in page
    for version in ("v1.0", "v1.1", "v1.2", "v1.3", "v1.4", "v1.5", "v1.6", "v1.7"):
        assert version in page
    assert "Catalog versions group feature milestones" in page
    assert "LOCAL CANDIDATE" in page
    assert "HISTORICAL · DEPLOYMENT UNVERIFIED" in page
    assert "MIXED · PR #231 Status-page controls deployed at df4e70d" in page
    assert "LOCAL ONLY · Not deployed" in page
    assert "Phases 13–16 release at 9ee812f" in page
    assert "Venus physical acceptance remains open" in page


def test_console_chapter_numbers_are_unique_and_in_order(console):
    with console() as client:
        page = client.get("/console").text

    chapter_numbers = re.findall(
        r'class="chapter-number" aria-hidden="true">(\d+)</span>', page
    )
    assert chapter_numbers == ["01", "02", "03", "04", "05"]


# -- the case it exists for --------------------------------------------------


def test_a_queued_write_is_shown_with_what_it_would_do(console, tmp_path):
    """The manager's summary, not the model's. `tools.summarise` wrote it from
    the real arguments, so it says what would happen rather than what the model
    claimed it was doing."""
    target = str(tmp_path / "notes" / "summary.md")
    with console(_Writer(target)) as client:
        client.post("/runs", json={"goal": "tidy the media library"})
        page = client.get("/console").text

    assert "tidy the media library" in page
    assert "write_file" in page
    assert "1 change waiting" in page
    assert target in page
    assert 'name="proposal"' in page


def test_the_page_offers_no_way_to_approve_without_the_token(console, tmp_path):
    """The form posts nothing on its own. Approval is a `fetch` carrying the
    token as a header, which is what keeps the cookie a smaller credential."""
    with console(_Writer(str(tmp_path / "x.md"))) as client:
        client.post("/runs", json={"goal": "tidy up"})
        page = client.get("/console").text

    assert "action=" not in page, "a plain form post would bypass the header"
    assert "/runs/1/approve" not in page.split("<script>")[0]


# -- who may read it, and who may act ----------------------------------------


def test_the_console_accepts_the_cookie_for_reading():
    """A real widening, and the reason the spec argues for bounding what the
    page shows."""
    assert "/console" in COOKIE_PATHS


def test_the_cookie_still_cannot_approve():
    """`SAFE_METHODS` keeps it to reads, and approving is a POST to a path the
    cookie does not cover. Both would have to change for a stolen cookie to
    become dangerous."""
    assert frozenset({"GET", "HEAD"}) == SAFE_METHODS
    assert "/runs" not in COOKIE_PATHS


def test_a_cookie_reads_the_console_and_cannot_post(
    config, adapter, memory, personality, planner, diary
):
    secret = "a-token-for-this-test"
    app = create_app(
        config=replace(config, backend=replace(config.backend, auth_token=secret)),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        client.cookies.set("kai_diary", cookie_value(secret))

        assert client.get("/console").status_code == 200
        # The same credential, against the thing that actually changes something.
        assert client.post("/runs/1/approve", json={"approved": []}).status_code == 401


# -- what it must never show -------------------------------------------------


def test_it_shows_no_memory_or_diary_content(console, memory):
    """The bound that makes the cookie widening defensible. A console that
    rendered what Kai remembers would turn a deliberately small credential into
    a general-purpose read one."""
    conversation = memory.start_conversation()
    memory.add_turn(conversation.id, "user", "my bank password is hunter2")

    with console() as client:
        page = client.get("/console").text

    assert "hunter2" not in page
    assert "bank password" not in page


# -- it renders when Kai is unwell -------------------------------------------


def test_it_renders_when_a_store_is_unavailable(console, memory):
    """Module 30's argument applied to a page: a console that 500s because a
    store is down tells you nothing at the moment you most want to know."""
    with console() as client:
        memory.close()
        page = client.get("/console")

    assert page.status_code == 200
    assert "Waiting for you" in page.text


# -- refusing must be a decision, not an empty approval ----------------------


def test_approve_is_disabled_until_something_is_chosen(console, tmp_path):
    """`approved: []` refuses everything, so a button saying "approve" that
    posts an empty list does the opposite of what it says. It starts disabled
    and the script enables it on a choice."""
    with console(_Writer(str(tmp_path / "x.md"))) as client:
        client.post("/runs", json={"goal": "tidy up"})
        page = client.get("/console").text

    assert 'class="go" disabled' in page


def test_refusing_is_its_own_button(console, tmp_path):
    with console(_Writer(str(tmp_path / "x.md"))) as client:
        client.post("/runs", json={"goal": "tidy up"})
        page = client.get("/console").text

    assert "Refuse all" in page
    assert 'data-reject="1"' in page


def test_the_page_says_what_not_approving_means(console, tmp_path):
    """A batch is answered once and in full. Somebody ticking three of fourteen
    boxes needs to know the other eleven are being refused, not deferred."""
    with console(_Writer(str(tmp_path / "x.md"))) as client:
        client.post("/runs", json={"goal": "tidy up"})
        page = client.get("/console").text

    assert "anything you do not approve is refused" in page.lower()
    assert "no deciding later" in page.lower()


# -- what the models did -----------------------------------------------------


def test_usage_is_shown_per_model_proportionally():
    """A bar rather than a column of integers: the useful question is which
    model is doing the work, and arithmetic should not be the reader's job."""
    from kai.backend.console_page import _usage

    class _Use:
        def __init__(self, model, calls, avg_ms, tokens, prompt_tokens):
            self.model = model
            self.calls = calls
            self.avg_ms = avg_ms
            self.tokens = tokens
            self.prompt_tokens = prompt_tokens

    html = _usage(
        [
            _Use("qwen3:14b", 40, 210.0, 900, 12000),
            _Use("qwen2.5-coder:7b", 10, 90.0, 300, 2000),
        ]
    )

    # Busiest fills the bar; the other is a quarter of it.
    assert "width:100%" in html
    assert "width:25%" in html
    # Prompt tokens beside output tokens, because they are usually much larger
    # and a usage figure that hides that reads as though Kai is cheap.
    assert "900 out, 12000 in" in html


def test_usage_says_so_when_nothing_has_been_asked():
    from kai.backend.console_page import _usage

    assert "Nothing has been asked" in _usage([])


def test_the_page_says_when_it_was_true(console):
    """A console with no time on it is the same hazard as a dashboard showing no
    failures because nothing has been checked since Tuesday."""
    with console() as client:
        page = client.get("/console").text

    assert "as of " in page
    assert 'href="/console"' in page, "no way to refresh a page that never changes"


# -- how long you have to answer ---------------------------------------------


def test_a_waiting_run_says_how_long_is_left(console, tmp_path):
    """Found in production on 2026-09-07: an approval expired while somebody was
    still reading four proposals. The refusals landed, the approval silently did
    not, and the run closed as done with the decision recorded and not carried
    out. A deadline nobody can see is a deadline nobody can meet."""
    with console(_Writer(str(tmp_path / "x.md"))) as client:
        client.post("/runs", json={"goal": "tidy up"})
        page = client.get("/console").text

    assert "left to answer" in page


def test_a_batch_whose_tokens_are_gone_says_so(console, tmp_path):
    """Pending confirmations live in memory, so a restart discards them and no
    lifetime setting changes that. Showing a countdown afterwards would be
    confidently wrong; saying it cannot be answered is the truth."""
    with console(_Writer(str(tmp_path / "x.md"))) as client:
        client.post("/runs", json={"goal": "tidy up"})
        # What a restart does to the manager, without restarting anything.
        client.app.state.tools._pending.clear()
        page = client.get("/console").text

    assert "can no longer be answered" in page
    assert "Start the run again" in page


def test_the_deadline_shows_seconds_when_it_is_nearly_up():
    from kai.backend.console_page import _deadline

    assert "45s left" in _deadline(45)
    assert "10 min left" in _deadline(600)
    assert "can no longer be answered" in _deadline(None)
