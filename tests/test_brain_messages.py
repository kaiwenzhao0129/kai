import pytest

from kai.brain.messages import Completion, Message


def test_message_rejects_unknown_role() -> None:
    with pytest.raises(ValueError, match="unknown role"):
        Message(role="wizard", content="hi")  # type: ignore[arg-type]


def test_message_as_dict() -> None:
    assert Message(role="user", content="hi").as_dict() == {
        "role": "user",
        "content": "hi",
    }


def test_message_is_immutable() -> None:
    message = Message(role="user", content="hi")
    with pytest.raises(AttributeError):
        message.content = "bye"  # type: ignore[misc]


def test_tokens_per_second() -> None:
    assert (
        Completion(text="x", model="m", tokens=50, duration_s=2.0).tokens_per_second
        == 25.0
    )


@pytest.mark.parametrize(
    "completion",
    [
        Completion(text="x", model="m"),
        Completion(text="x", model="m", tokens=0, duration_s=1.0),
        Completion(text="x", model="m", tokens=10, duration_s=0),
    ],
)
def test_tokens_per_second_is_none_without_both_numbers(
    completion: Completion,
) -> None:
    assert completion.tokens_per_second is None
