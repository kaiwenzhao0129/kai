"""Shared dependencies.

Every module is built once at startup and stored on `app.state`, then handed to
routes by FastAPI's dependency system. Two consequences worth naming: a request
never pays construction cost, and a test can substitute a fake for any of them
without patching imports.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Request

from kai.backend.adult import Mode
from kai.backend.camera import CameraCapture
from kai.backend.camera_monitor import CameraMonitor
from kai.backend.context import Grounding
from kai.backend.device import Device
from kai.backend.interface import Interface
from kai.backend.personas import PersonaService
from kai.backend.routing import Selector
from kai.brain import Brain
from kai.canvas import Canvas
from kai.config import Config
from kai.diary import Diary
from kai.events import Events
from kai.governance import Governor
from kai.knowledge import Knowledge
from kai.memory import Memory
from kai.nodes import Registry
from kai.observability import Recorder
from kai.orchestrator import Runs
from kai.outbound import Outbound
from kai.personality import Personality
from kai.personality.mood import Mood
from kai.planner import Planner
from kai.skills import Skills
from kai.speech import Speech
from kai.speech.voice import Voice
from kai.tasks import Tasks
from kai.tools import ToolManager
from kai.vision import Vision


def get_config(request: Request) -> Config:
    return request.app.state.config


def get_brain(request: Request) -> Brain:
    return request.app.state.brain


def get_memory(request: Request) -> Memory:
    return request.app.state.memory


def get_diary(request: Request) -> Diary:
    return request.app.state.diary


def get_grounding(request: Request) -> Grounding:
    """The clock, the place, the diary and the pinned names for a chat turn."""
    config: Config = request.app.state.config
    return Grounding(
        location=config.backend.location,
        pinned=config.backend.pinned,
        diary=getattr(request.app.state, "diary", None),
        memory=getattr(request.app.state, "memory", None),
        touches=getattr(request.app.state, "touches", None),
        device=getattr(request.app.state, "device", None),
    )


def get_device(request: Request) -> Device:
    return request.app.state.device


def get_mood(request: Request) -> Mood:
    """What Kai last felt. Brain state, rendered by the device, not read from it."""
    return request.app.state.mood


def get_tools(request: Request) -> ToolManager:
    return request.app.state.tools


def get_personality(request: Request) -> Personality:
    return request.app.state.personality


def get_planner(request: Request) -> Planner:
    return request.app.state.planner


def get_runs(request: Request) -> Runs:
    return request.app.state.runs


def get_nodes(request: Request) -> Registry:
    return request.app.state.nodes


def get_outbound(request: Request) -> Outbound:
    return request.app.state.outbound


def get_governor(request: Request) -> Governor:
    return request.app.state.governor


def get_recorder(request: Request) -> Recorder:
    return request.app.state.recorder


def get_tasks(request: Request) -> Tasks:
    return request.app.state.tasks


def get_skills(request: Request) -> Skills:
    return request.app.state.skills


def get_knowledge(request: Request) -> Knowledge:
    return request.app.state.knowledge


def get_events(request: Request) -> Events:
    return request.app.state.events


def get_vision(request: Request) -> Vision:
    return request.app.state.vision


def get_camera(request: Request) -> CameraCapture:
    return request.app.state.camera


def get_camera_monitor(request: Request) -> CameraMonitor:
    return request.app.state.camera_monitor


def get_scheduler(request: Request):
    return request.app.state.scheduler


def get_interface(request: Request) -> Interface:
    return request.app.state.interface


def get_adult(request: Request) -> Mode | None:
    return getattr(request.app.state, "adult", None)


def get_selector(request: Request) -> Selector:
    return request.app.state.selector


def get_orchestrator(request: Request):
    """Built per request, because it is a verb rather than a resource.

    It owns nothing: `Runs` and `Planner` hold the state, and this only
    knows how to move it. Constructing one costs four attribute lookups,
    which is cheaper than reasoning about a long-lived object that holds
    references to four others.
    """
    from kai.backend.orchestrator import Orchestrator

    state = request.app.state
    return Orchestrator(
        state.brain,
        state.tools,
        state.planner,
        state.runs,
        interface=state.interface,
    )


def get_speech(request: Request) -> Speech:
    return request.app.state.speech


def get_voice(request: Request) -> Voice:
    return request.app.state.voice


def get_persona_service(request: Request) -> PersonaService:
    return request.app.state.persona


def get_canvas(request: Request) -> Canvas:
    return request.app.state.canvas


ConfigDep = Annotated[Config, Depends(get_config)]
BrainDep = Annotated[Brain, Depends(get_brain)]
MemoryDep = Annotated[Memory, Depends(get_memory)]
DiaryDep = Annotated[Diary, Depends(get_diary)]
GroundingDep = Annotated[Grounding, Depends(get_grounding)]
DeviceDep = Annotated[Device, Depends(get_device)]
MoodDep = Annotated[Mood, Depends(get_mood)]
ToolsDep = Annotated[ToolManager, Depends(get_tools)]
PersonalityDep = Annotated[Personality, Depends(get_personality)]
PlannerDep = Annotated[Planner, Depends(get_planner)]
RunsDep = Annotated[Runs, Depends(get_runs)]
NodesDep = Annotated[Registry, Depends(get_nodes)]
GovernorDep = Annotated[Governor, Depends(get_governor)]
RecorderDep = Annotated[Recorder, Depends(get_recorder)]
TasksDep = Annotated[Tasks, Depends(get_tasks)]
SkillsDep = Annotated[Skills, Depends(get_skills)]
KnowledgeDep = Annotated[Knowledge, Depends(get_knowledge)]
EventsDep = Annotated[Events, Depends(get_events)]
OutboundDep = Annotated[Outbound, Depends(get_outbound)]
VisionDep = Annotated[Vision, Depends(get_vision)]
CameraDep = Annotated[CameraCapture, Depends(get_camera)]
CameraMonitorDep = Annotated[CameraMonitor, Depends(get_camera_monitor)]
SchedulerDep = Annotated[Any, Depends(get_scheduler)]
OrchestratorDep = Annotated[Any, Depends(get_orchestrator)]
SpeechDep = Annotated[Speech, Depends(get_speech)]
VoiceDep = Annotated[Voice, Depends(get_voice)]
PersonaServiceDep = Annotated[PersonaService, Depends(get_persona_service)]
CanvasDep = Annotated[Canvas, Depends(get_canvas)]
SelectorDep = Annotated[Selector, Depends(get_selector)]
AdultDep = Annotated[Mode | None, Depends(get_adult)]
InterfaceDep = Annotated[Interface, Depends(get_interface)]
