"""Shared dependencies.

Every module is built once at startup and stored on `app.state`, then handed to
routes by FastAPI's dependency system. Two consequences worth naming: a request
never pays construction cost, and a test can substitute a fake for any of them
without patching imports.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from kai.backend.device import Device
from kai.brain import Brain
from kai.config import Config
from kai.diary import Diary
from kai.memory import Memory
from kai.personality import Personality
from kai.planner import Planner
from kai.speech import Speech
from kai.tools import ToolManager


def get_config(request: Request) -> Config:
    return request.app.state.config


def get_brain(request: Request) -> Brain:
    return request.app.state.brain


def get_memory(request: Request) -> Memory:
    return request.app.state.memory


def get_diary(request: Request) -> Diary:
    return request.app.state.diary


def get_device(request: Request) -> Device:
    return request.app.state.device


def get_tools(request: Request) -> ToolManager:
    return request.app.state.tools


def get_personality(request: Request) -> Personality:
    return request.app.state.personality


def get_planner(request: Request) -> Planner:
    return request.app.state.planner


def get_speech(request: Request) -> Speech:
    return request.app.state.speech


ConfigDep = Annotated[Config, Depends(get_config)]
BrainDep = Annotated[Brain, Depends(get_brain)]
MemoryDep = Annotated[Memory, Depends(get_memory)]
DiaryDep = Annotated[Diary, Depends(get_diary)]
DeviceDep = Annotated[Device, Depends(get_device)]
ToolsDep = Annotated[ToolManager, Depends(get_tools)]
PersonalityDep = Annotated[Personality, Depends(get_personality)]
PlannerDep = Annotated[Planner, Depends(get_planner)]
SpeechDep = Annotated[Speech, Depends(get_speech)]
