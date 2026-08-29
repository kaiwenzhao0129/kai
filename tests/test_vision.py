"""Vision.

Two things carry the module: that an image is validated by its bytes rather than
its name, and that nothing keeps the image.
"""

from __future__ import annotations

import base64

import pytest

from kai.errors import VisionError, VisionUnsupportedError
from kai.vision import Description, Detail, Vision
from kai.vision.models import MAGIC, digest, sniff

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmM"
    "IQAAAABJRU5ErkJggg=="
)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 32


def _seeing(answer: str = "a small red square"):
    """A Vision that can see, without a model."""
    return Vision(describer=lambda data, fmt, prompt: answer, model="fake-vlm")


# -- accepting ----------------------------------------------------------------


def test_formats_are_identified_by_content():
    assert sniff(PNG) == "png"
    assert sniff(JPEG) == "jpeg"
    assert sniff(WEBP) == "webp"
    assert sniff(b"GIF89a" + b"\x00" * 16) == "gif"


def test_a_filename_does_not_decide_the_format(tmp_path):
    """A caller controls the name and does not control the first eight bytes."""
    lying = tmp_path / "screenshot.png"
    lying.write_bytes(b"this is not a png")
    with pytest.raises(VisionUnsupportedError, match="do not look like"):
        _seeing().read(lying)


def test_something_that_is_not_an_image_is_refused():
    with pytest.raises(VisionUnsupportedError):
        _seeing().accept(b"#!/bin/sh\nrm -rf /\n")


def test_an_empty_image_is_refused():
    with pytest.raises(VisionError, match="empty"):
        _seeing().accept(b"")


def test_an_oversized_image_is_refused():
    """A caller sending a video frame by frame is refused, not accommodated."""
    vision = Vision(describer=lambda *a: "x", max_bytes=100)
    with pytest.raises(VisionError, match="limit"):
        vision.accept(PNG + b"\x00" * 200)


def test_every_declared_magic_number_is_recognised():
    for prefix, name in MAGIC:
        assert sniff(prefix + b"\x00" * 16) == name


# -- the path form ------------------------------------------------------------


def test_reading_outside_the_allowed_paths_is_refused(tmp_path):
    outside = tmp_path / "elsewhere.png"
    outside.write_bytes(PNG)
    allowed = tmp_path / "allowed"
    allowed.mkdir()

    with pytest.raises(VisionError, match="outside the allowed paths"):
        _seeing().read(outside, allowed=[allowed])


def test_reading_inside_the_allowed_paths_works(tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(PNG)
    loaded = _seeing().read(image, allowed=[tmp_path])
    assert loaded.format == "png"
    assert loaded.source == str(image)


def test_a_missing_file_says_so(tmp_path):
    with pytest.raises(VisionError, match="no such image"):
        _seeing().read(tmp_path / "nothing.png")


# -- describing ---------------------------------------------------------------


def test_an_image_is_described_and_not_kept():
    """The whole of "respect privacy" as this module reads it: what survives is
    the description and a hash, and a hash does not reconstruct a picture."""
    description = _seeing().look(PNG, source="a screenshot")
    assert isinstance(description, Description)
    assert description.text == "a small red square"
    assert description.digest == digest(PNG)
    assert description.source == "a screenshot"
    assert not hasattr(description, "data")
    assert PNG not in description.text.encode()


def test_the_same_image_hashes_the_same():
    """Enough to notice it was described twice."""
    assert _seeing().look(PNG).digest == _seeing().look(PNG).digest


def test_the_detail_chooses_the_prompt():
    seen: list[str] = []
    vision = Vision(describer=lambda data, fmt, prompt: seen.append(prompt) or "x")

    vision.look(PNG, detail=Detail.TEXT)
    assert "verbatim" in seen[0]
    assert "[unreadable]" in seen[0], "and says what to do when it cannot tell"

    vision.look(PNG, detail=Detail.BRIEF)
    assert "one sentence" in seen[1]


def test_a_caller_can_ask_its_own_question():
    seen: list[str] = []
    vision = Vision(describer=lambda data, fmt, prompt: seen.append(prompt) or "x")
    vision.look(PNG, prompt="which of these is the error?")
    assert seen == ["which of these is the error?"]


def test_no_model_configured_is_stated_not_crashed():
    """The ordinary state on a 12 GB card already holding a chat model."""
    blind = Vision()
    assert blind.available is False
    with pytest.raises(VisionUnsupportedError, match="KAI_VISION_MODEL"):
        blind.look(PNG)


def test_a_backend_that_raises_fails_as_a_vision_failure():
    """A vision backend is somebody else's code over a socket."""

    def broken(data, fmt, prompt):
        raise RuntimeError("connection reset")

    with pytest.raises(VisionError, match="connection reset"):
        Vision(describer=broken).look(PNG)


def test_an_empty_answer_is_a_failure():
    """A description of nothing is worse than an error, because it reads like
    an observation."""
    with pytest.raises(VisionError, match="returned nothing"):
        Vision(describer=lambda *a: "   ").look(PNG)


def test_a_vision_error_from_the_backend_is_not_rewrapped():
    def refuses(data, fmt, prompt):
        raise VisionError("the model is not pulled")

    with pytest.raises(VisionError, match="not pulled"):
        Vision(describer=refuses).look(PNG)


# -- the tool -----------------------------------------------------------------
#
# Module 8 shipped an API and no tool, so a client could ask Kai to describe a
# picture and Kai could not do it for itself. An orchestrator step saying "read
# the error in this screenshot" had no way to.


def _tool(tmp_path, vision=None):
    from kai.tools.builtin.images import DescribeImage

    return DescribeImage(vision or _seeing(), [tmp_path])


def test_describing_an_image_is_a_read(tmp_path):
    """No byte of the file is touched and nothing is written. The model swap it
    costs is a performance question, not a permission one."""
    from kai.tools import Permission

    assert _tool(tmp_path).permission is Permission.READ


def test_the_tool_describes_an_image(tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(PNG)
    result = _tool(tmp_path).run({"path": str(image)})
    assert result.ok
    assert result.output == "a small red square"
    assert result.data["digest"] == digest(PNG)


def test_the_tool_refuses_a_path_outside_the_allowed_ones(tmp_path):
    outside = tmp_path.parent / "elsewhere.png"
    outside.write_bytes(PNG)
    result = _tool(tmp_path).run({"path": str(outside)})
    assert not result.ok
    assert "outside the allowed paths" in result.output


def test_a_bad_path_is_a_refusal_not_an_exception(tmp_path):
    """Something the model can act on, rather than an error that ends the run."""
    result = _tool(tmp_path).run({"path": str(tmp_path / "nothing.png")})
    assert not result.ok
    assert "no such image" in result.output


def test_an_unknown_detail_is_reported(tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(PNG)
    result = _tool(tmp_path).run({"path": str(image), "detail": "exhaustive"})
    assert not result.ok
    assert "brief" in result.output


def test_the_tool_can_be_asked_a_question(tmp_path):
    seen: list[str] = []
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append(prompt) or "the red one",
        model="fake-vlm",
    )
    image = tmp_path / "shot.png"
    image.write_bytes(PNG)
    _tool(tmp_path, vision).run(
        {"path": str(image), "question": "which of these is the error?"}
    )
    assert seen == ["which of these is the error?"]


def test_no_vision_model_means_no_tool(config):
    """A `describe_image` that always answers "no vision model is configured"
    is noise in the registry - and after Module 14, noise occupying one of the
    twelve slots a prompt gets offered."""
    from kai.tools.builtin import vision_tools

    assert vision_tools(config.tools, Vision()) == ()
    assert vision_tools(config.tools, None) == ()
    assert len(vision_tools(config.tools, _seeing())) == 1
