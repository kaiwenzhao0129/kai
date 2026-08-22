"""Shared dependencies.

Config and Brain are built once at startup and stored on `app.state`, then
handed to routes by FastAPI's dependency system. Two consequences worth naming:
a request never pays construction cost, and a test can substitute a fake brain
without patching imports.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from kai.brain import Brain
from kai.config import Config
from kai.memory import Memory
from kai.personality import Personality
from kai.planner import Planner
from kai.tools import ToolManager


def get_config(request: Request) -> Config:
    return request.app.state.config


def get_brain(request: Request) -> Brain:
    return request.app.state.brain


def get_memory(request: Request) -> Memory:
    return request.app.state.memory


def get_tools(request: Request) -> ToolManager:
    return request.app.state.tools


def get_personality(request: Request) -> Personality:
    return request.app.state.personality


def get_planner(request: Request) -> Planner:
    return request.app.state.planner


ConfigDep = Annotated[Config, Depends(get_config)]
PlannerDep = Annotated[Planner, Depends(get_planner)]
PersonalityDep = Annotated[Personality, Depends(get_personality)]
ToolsDep = Annotated[ToolManager, Depends(get_tools)]
MemoryDep = Annotated[Memory, Depends(get_memory)]
BrainDep = Annotated[Brain, Depends(get_brain)]
