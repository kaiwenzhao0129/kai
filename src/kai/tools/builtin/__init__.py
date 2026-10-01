"""Tools that ship with Kai.

v1 is deliberately almost entirely read-only. The permission machinery is built
and tested, but the set of things Kai can actually change starts near zero and
grows on purpose - not because the framework is unfinished, but because every
capability added here is a capability an unauthenticated backend exposes.
"""

from __future__ import annotations

from kai.config import ToolsConfig
from kai.tools.base import Tool
from kai.tools.builtin.canvas import (
    ClearCanvas,
    SetScene,
    ShowOnCanvas,
    canvas_tools,
)
from kai.tools.builtin.condition import ReadOwnCondition, condition_tools
from kai.tools.builtin.conversations import RecallConversations, conversation_tools
from kai.tools.builtin.diary import ReadDiary, diary_tools
from kai.tools.builtin.domains import (
    DnsRecords,
    DnsSetRecord,
    DomainStatus,
    domain_tools,
)
from kai.tools.builtin.files import ListDirectory, ReadFile, WriteFile
from kai.tools.builtin.gcal import (
    CalendarAddEvent,
    CalendarDeleteEvent,
    CalendarEvents,
    calendar_tools,
)
from kai.tools.builtin.gmail import GmailRead, GmailSearch, gmail_tools
from kai.tools.builtin.images import DescribeImage
from kai.tools.builtin.infra import (
    ContainerStatus,
    GpuStatus,
    NodeStatus,
    infra_tools,
)
from kai.tools.builtin.plans import ProposePlan, plan_tools
from kai.tools.builtin.sites import ReadSite
from kai.tools.builtin.system import DiskUsage, SystemStatus

__all__ = [
    "ClearCanvas",
    "SetScene",
    "ShowOnCanvas",
    "canvas_tools",
    "ProposePlan",
    "ReadDiary",
    "ReadOwnCondition",
    "RecallConversations",
    "condition_tools",
    "conversation_tools",
    "diary_tools",
    "plan_tools",
    "builtin_tools",
    "SystemStatus",
    "DiskUsage",
    "ListDirectory",
    "ReadFile",
    "WriteFile",
    "DescribeImage",
    "GpuStatus",
    "ContainerStatus",
    "NodeStatus",
    "infra_tools",
    "ReadSite",
    "site_tools",
    "CalendarEvents",
    "CalendarAddEvent",
    "CalendarDeleteEvent",
    "calendar_tools",
    "GmailSearch",
    "GmailRead",
    "gmail_tools",
    "DomainStatus",
    "DnsRecords",
    "DnsSetRecord",
    "domain_tools",
]


def site_tools(config: ToolsConfig) -> tuple[Tool, ...]:
    """`read_site`, only when the owner has named sites. With none it would be
    a tool that can only refuse, taking one of the slots a prompt is offered."""
    if not config.sites:
        return ()
    return (ReadSite(config.sites),)


def vision_tools(config: ToolsConfig, vision) -> tuple[Tool, ...]:
    """The image tool, but only when something can actually see.

    Registered separately rather than folded into `builtin_tools` because
    vision is off by default. A `describe_image` that always answers "no vision
    model is configured" is noise in the registry, and after Module 14 it is
    noise that occupies one of the twelve slots a prompt gets offered.
    """
    if vision is None or not vision.available:
        return ()
    return (DescribeImage(vision, config.allowed_paths),)


def builtin_tools(config: ToolsConfig) -> tuple[Tool, ...]:
    # Annotated rather than returned directly: each of these satisfies `Tool`,
    # but mypy infers a heterogeneous fixed-length tuple and will not widen the
    # element type on its own.
    tools: tuple[Tool, ...] = (
        SystemStatus(),
        DiskUsage(),
        ListDirectory(config.allowed_paths),
        ReadFile(config.allowed_paths),
        WriteFile(config.allowed_paths),
    )
    return tools
