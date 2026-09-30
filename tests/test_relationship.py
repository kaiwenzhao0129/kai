"""The relationship switcher (Phase 6, track 1): one sentence of her prompt
changes; her voice, character and everything she remembers do not."""

from __future__ import annotations

from kai.personality.models import RELATIONSHIPS, relationship_key, relationship_text


def test_the_three_choices_are_told_apart() -> None:
    assert set(RELATIONSHIPS) == {"friend", "assistant", "partner"}
    for key in RELATIONSHIPS:
        text = relationship_text(key, "Kaiwen")
        assert "Kaiwen" in text and "{owner}" not in text
        assert relationship_key(text, "Kaiwen") == key
    assert relationship_key("You two go way back.", "Kaiwen") is None


def test_choosing_swaps_only_the_relationship(client) -> None:
    before = client.get("/personality").json()
    assert client.get("/personality/relationships").json()["active"] == "custom"

    chosen = client.put("/personality/relationships/partner").json()
    assert chosen["active"] == "partner"

    after = client.get("/personality").json()
    assert "partner" in after["profile"]["relationship"]
    assert after["profile"]["relationship"] in after["system_prompt"]
    same = ("name", "role", "traits", "custom_instructions", "formality", "humour")
    assert all(after["profile"][k] == before["profile"][k] for k in same)


def test_an_unknown_choice_is_refused(client) -> None:
    assert client.put("/personality/relationships/nemesis").status_code == 404


def test_the_wardrobe_offers_the_switcher(client) -> None:
    script = client.get("/avatar/wardrobe/personas.js").text
    assert "/personality/relationships" in script and "kai-relationship" in script
