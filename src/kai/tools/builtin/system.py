"""Read-only system observation."""

from __future__ import annotations

import os
import platform
import shutil
from collections.abc import Mapping
from typing import Any

from kai.errors import ToolInputError
from kai.tools.base import Parameter, Permission, Result


class SystemStatus:
    """Host facts. Reads nothing sensitive and changes nothing."""

    name = "system_status"
    description = "Report the host's OS, CPU count, load average and uptime."
    permission = Permission.READ
    parameters: tuple[Parameter, ...] = ()

    def run(self, arguments: Mapping[str, Any]) -> Result:
        del arguments
        load_average = getattr(os, "getloadavg", None)
        load = load_average() if callable(load_average) else (None, None, None)
        data = {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "cpus": os.cpu_count(),
            "load_1m": round(load[0], 2) if load[0] is not None else None,
            "load_5m": round(load[1], 2) if load[1] is not None else None,
            "load_15m": round(load[2], 2) if load[2] is not None else None,
        }
        output = (
            f"{data['system']} {data['release']} on {data['machine']}, "
            f"{data['cpus']} CPUs, load {data['load_1m']}"
        )
        return Result(tool=self.name, ok=True, output=output, data=data)


class DiskUsage:
    """Free space for a mount point."""

    name = "disk_usage"
    description = "Report total, used and free space for a filesystem path."
    permission = Permission.READ
    parameters = (
        Parameter(
            name="path",
            description="Any path on the filesystem to report, e.g. / or /srv/ai",
            required=False,
        ),
    )

    def run(self, arguments: Mapping[str, Any]) -> Result:
        path = str(arguments.get("path") or "/")
        try:
            usage = shutil.disk_usage(path)
        except OSError as exc:
            raise ToolInputError(f"cannot stat {path}: {exc.strerror}") from exc
        gb = 1024**3
        data = {
            "path": path,
            "total_gb": round(usage.total / gb, 1),
            "used_gb": round(usage.used / gb, 1),
            "free_gb": round(usage.free / gb, 1),
            "percent_used": round(usage.used / usage.total * 100, 1),
        }
        output = (
            f"{path}: {data['free_gb']} GB free of {data['total_gb']} GB "
            f"({data['percent_used']}% used)"
        )
        return Result(tool=self.name, ok=True, output=output, data=data)
