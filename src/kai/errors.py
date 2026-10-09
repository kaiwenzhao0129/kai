"""Exception hierarchy for Kai.

Every module raises from `KaiError` so callers can catch one base class instead
of learning each module's private exceptions. Modules add their own subclasses
here rather than inventing parallel hierarchies.
"""

from __future__ import annotations


class KaiError(Exception):
    """Base class for every error Kai raises deliberately."""


class ConfigError(KaiError):
    """Configuration is missing, malformed, or contradictory."""


class ModuleNotReadyError(KaiError):
    """A module was called before the thing it depends on was built.

    The foundation ships module packages as stubs. They raise this rather than
    returning fake data, so an unbuilt dependency fails loudly and early.
    """


class BrainError(KaiError):
    """The brain could not produce a completion."""


class AdapterUnavailableError(BrainError):
    """The configured model backend is unreachable or not responding."""


class ModelNotFoundError(BrainError):
    """The backend is reachable but does not have the requested model."""


class BrainTimeoutError(BrainError):
    """The backend accepted the request but did not answer in time."""


class MemoryError(KaiError):
    """Memory could not be read or written."""


class MemoryNotFoundError(MemoryError):
    """A requested memory or conversation does not exist."""


class ToolError(KaiError):
    """A tool could not be run."""


class ToolNotFoundError(ToolError):
    """No tool by that name is registered."""


class ToolsDisabledError(ToolError):
    """The tool system is switched off."""


class ToolPermissionError(ToolError):
    """The tool exists but running it is not permitted here."""


class ConfirmationRequiredError(ToolError):
    """The tool changes something, and no valid confirmation was supplied."""

    def __init__(self, message: str, token: str, summary: str) -> None:
        super().__init__(message)
        self.token = token
        self.summary = summary


class ToolInputError(ToolError):
    """Arguments were missing, wrong, or refused."""


class AuthenticationError(KaiError):
    """The request did not carry a valid credential."""


class PlannerError(KaiError):
    """A plan could not be read or written."""


class PlanNotFoundError(PlannerError):
    """No such plan or step."""


class VisionError(KaiError):
    """An image could not be read or described."""


class VisionUnavailableError(VisionError):
    """The vision backend could not be reached at all.

    Distinct from `VisionError` because the two need different answers and
    different status codes. A picture Kai cannot parse is the caller's problem;
    a machine that is asleep is not, and telling somebody their image was
    unprocessable when the truth is that a computer in the next room is off
    sends them to debug the wrong thing.

    This stopped being hypothetical on 2026-09-14, when vision moved onto the
    second machine (`docs/vision.md`) and seeing began to depend on a box that
    sleeps.
    """


class CameraUnavailableError(VisionError):
    """A requested camera frame could not be captured from this host."""


class VisionUnsupportedError(VisionError):
    """The format is not one Kai handles, or no vision model is configured."""


class EventError(KaiError):
    """An inbound event could not be accepted."""


class EventNotFoundError(EventError):
    """No event with that id."""


class EventRejectedError(EventError):
    """The event was refused before it was recorded."""


class NotificationError(KaiError):
    """A channel could not deliver a notification.

    Recorded against the delivery rather than raised at whatever asked. A
    notification that did not arrive is a fact to write down, not an error to
    propagate into the scheduler that was only trying to be helpful.
    """


class KnowledgeError(KaiError):
    """The knowledge graph could not be read or written."""


class EntityNotFoundError(KnowledgeError):
    """No entity with that id."""


class SkillError(KaiError):
    """A skill could not be read, loaded, or trusted."""


class SkillManifestError(SkillError):
    """The manifest is missing, malformed, or inconsistent."""


class SkillNotFoundError(SkillError):
    """No skill by that name is present or configured."""


class SkillLoadError(SkillError):
    """The skill exists and is enabled, but could not be brought in."""


class TaskError(KaiError):
    """A task could not be read, written, or scheduled."""


class TaskNotFoundError(TaskError):
    """No task with that id."""


class UnknownActionError(TaskError):
    """The task names an action that is not registered."""


class GovernanceError(KaiError):
    """An action was refused by policy rather than by permission."""


class EmergencyStopError(GovernanceError):
    """Kai is halted. Nothing runs until a human releases it."""


class RateLimitError(GovernanceError):
    """Too much, too fast. Try again shortly."""


class ExecutionTimeoutError(GovernanceError):
    """The wall clock expired. The caller stopped waiting; the work may not
    have stopped - see docs/governance.md."""


class NodeError(KaiError):
    """A node could not be read or reached."""


class NodeNotFoundError(NodeError):
    """No node with that name is registered."""


class OrchestratorError(KaiError):
    """A run could not be read, written, or advanced."""


class RunNotFoundError(OrchestratorError):
    """No run with that id."""


class RunFinishedError(OrchestratorError):
    """The run is done, blocked, or cancelled, and does not advance again."""


class DiaryError(KaiError):
    """A diary entry could not be read or written."""


class DiaryNotFoundError(DiaryError):
    """No entry for that day."""


class SpeechError(KaiError):
    """Audio could not be transcribed."""


class SpeechCancelledError(SpeechError):
    """Synthesis was interrupted by a newer user turn."""


class SpeechUnavailableError(SpeechError):
    """Speech support is not installed on this host."""


class VoiceUnavailableError(SpeechError):
    """Kai has no voice on this host: Piper, or the voice file, is missing.

    Not a `SpeechUnavailableError`, because the remedy differs - that one is
    "install the transcriber", this one is "install Piper and a voice"."""
