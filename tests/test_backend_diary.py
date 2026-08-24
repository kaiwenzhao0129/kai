"""The diary over HTTP, and the page.

The backend is what joins memory, the brain and personality together for a
write, so these are the tests that prove the composition works - against a fake
brain, as everything here does.
"""

from __future__ import annotations

from datetime import date

import pytest

from kai.diary import Source

REPLY_FROM_FAKE_BRAIN = "a reply"


@pytest.fixture
def a_day(client, memory):
    """One conversation, yesterday - or as close as the store allows.

    Turns are stamped by the store as it writes them, so 'yesterday' cannot be
    faked through the public interface. The date used here is therefore today,
    and the tests that need a finished day ask for one explicitly.
    """
    conversation = memory.start_conversation("disks")
    memory.add_turn(conversation.id, "user", "what is on the 1.8 TB disk?")
    memory.add_turn(conversation.id, "assistant", "Nothing yet.")
    return date.today()


def write(client, day: date):
    return client.post("/diary/entries", json={"date": day.isoformat()})


def test_writing_a_day_composes_memory_brain_and_personality(client, a_day) -> None:
    response = write(client, a_day)
    assert response.status_code == 200
    entry = response.json()
    assert entry["date"] == a_day.isoformat()
    assert entry["body"] == REPLY_FROM_FAKE_BRAIN
    assert entry["model"] == "fake-model"
    assert entry["personality_hash"]
    assert entry["words"] == 2


def test_a_day_with_nothing_in_it_writes_nothing(client) -> None:
    """204, not an empty entry. The diary does not fill the space."""
    response = write(client, date(2001, 1, 1))
    assert response.status_code == 204
    assert client.get("/diary/entries").json() == []


def test_writing_defaults_to_yesterday(client) -> None:
    """Not today: today is still happening."""
    response = client.post("/diary/entries", json={})
    # Nothing happened yesterday in this test database, so 204 - but the point
    # is which day was attempted, and an entry for today must not appear.
    assert response.status_code == 204
    assert client.get(f"/diary/entries/{date.today().isoformat()}").status_code == 404


def test_entries_and_one_entry(client, a_day) -> None:
    write(client, a_day)
    listing = client.get("/diary/entries")
    assert listing.status_code == 200
    assert [item["date"] for item in listing.json()] == [a_day.isoformat()]

    one = client.get(f"/diary/entries/{a_day.isoformat()}")
    assert one.status_code == 200
    assert one.json()["body"] == REPLY_FROM_FAKE_BRAIN


def test_a_day_that_was_never_written_is_404(client) -> None:
    assert client.get("/diary/entries/2001-01-01").status_code == 404


def test_a_malformed_date_is_rejected(client) -> None:
    assert client.get("/diary/entries/not-a-date").status_code == 422


def test_deleting_a_day(client, a_day) -> None:
    write(client, a_day)
    assert client.delete(f"/diary/entries/{a_day.isoformat()}").status_code == 204
    assert client.delete(f"/diary/entries/{a_day.isoformat()}").status_code == 404


def test_there_is_no_edit_endpoint(client, a_day) -> None:
    write(client, a_day)
    for method in (client.put, client.patch):
        response = method(
            f"/diary/entries/{a_day.isoformat()}", json={"body": "not mine"}
        )
        assert response.status_code == 405


# -- the page -----------------------------------------------------------------


def test_the_page_renders_the_entry(client, a_day) -> None:
    write(client, a_day)
    response = client.get("/diary")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    body = response.text
    assert REPLY_FROM_FAKE_BRAIN in body
    assert "Kai's diary" in body
    assert a_day.isoformat() in body


def test_the_page_is_readable_when_empty(client) -> None:
    response = client.get("/diary")
    assert response.status_code == 200
    assert "Nothing written yet" in response.text


def test_the_page_escapes_what_the_model_wrote(client, memory, diary) -> None:
    """An entry is text a language model produced. It reaches HTML escaped."""
    diary.write(
        date(2026, 8, 4),
        sources=lambda start, end: [
            Source(at=start, kind="turn", who="user", text="hello")
        ],
        writer=lambda system, prompt: "TITLE: <b>bold</b>\n\n<script>alert(1)</script>",
        voice="You are Kai.",
        model="fake-model",
    )
    body = client.get("/diary").text
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;" in body
    assert "<b>bold</b>" not in body


def test_the_page_pages_backwards(client, diary) -> None:
    for day in range(1, 25):
        diary.write(
            date(2026, 8, day),
            sources=lambda start, end: [
                Source(at=start, kind="turn", who="user", text="hello")
            ],
            writer=lambda system, prompt: "TITLE: Day\n\nEntry.",
            voice="You are Kai.",
            model="fake-model",
        )
    first = client.get("/diary").text
    assert "Older" in first
    older = client.get("/diary", params={"before": "2026-08-05"}).text
    assert "Older" not in older  # only four days remain


def test_the_status_page_does_not_leak_the_diary_into_the_model(client) -> None:
    """The diary has no endpoint that feeds an entry back into a prompt."""
    paths = client.get("/openapi.json").json()["paths"]
    diary_paths = {path for path in paths if path.startswith("/diary")}
    assert diary_paths == {
        "/diary",
        "/diary/entries",
        "/diary/entries/{day}",
    }
