"""Vision endpoints.

Two ways in, because they answer different questions. An upload is "look at
this", which is what a client with an image in hand needs. A path is "look at
that file", which is what a run or a task needs, and it is confined to the same
allowed paths the file tools use rather than to a second list that could drift
from them.

Neither stores the image. See `kai/vision/__init__.py`.
"""

from __future__ import annotations

import base64
from contextlib import nullcontext

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from kai.backend.deps import CameraDep, CameraMonitorDep, ConfigDep, VisionDep
from kai.backend.schemas import (
    CameraCaptureRequest,
    DescribeImageRequest,
    DescribePathRequest,
    ImageDescription,
    VisionStatus,
)
from kai.errors import VisionError, VisionUnsupportedError
from kai.vision import Description, Detail

router = APIRouter(prefix="/vision", tags=["vision"])


class LiveCameraControl(BaseModel):
    enabled: bool
    paused: bool = False


def _vision_lease(camera_monitor, config):
    return camera_monitor.vision_lease() if config.deep_think.enabled else nullcontext()


def _to_schema(description: Description) -> ImageDescription:
    return ImageDescription(
        text=description.text,
        digest=description.digest,
        detail=description.detail.value,
        model=description.model,
        at=description.at,
        source=description.source,
        duration_ms=(
            round(description.duration_ms, 1) if description.duration_ms else None
        ),
    )


@router.get("", response_model=VisionStatus, summary="Whether Kai can see")
def status(vision: VisionDep) -> VisionStatus:
    """`available: false` is the ordinary state, not a fault.

    It means no vision model is configured, which is a deliberate choice on a
    12 GB card that is already holding a chat model.
    """
    return VisionStatus(available=vision.available, model=vision.model)


@router.post("/describe", response_model=ImageDescription, summary="Look at this")
def describe(
    request: DescribeImageRequest,
    vision: VisionDep,
    camera_monitor: CameraMonitorDep,
    config: ConfigDep,
) -> ImageDescription:
    """Describe a base64 image. The bytes are dropped once described."""
    try:
        data = base64.b64decode(request.image, validate=True)
    except Exception as exc:
        raise VisionError("image is not valid base64") from exc

    with _vision_lease(camera_monitor, config):
        if config.deep_think.enabled:
            camera_monitor.require_available()
        return _to_schema(
            vision.look(
                data,
                detail=Detail(request.detail),
                source=request.source,
                prompt=request.prompt,
            )
        )


@router.post("/describe-path", response_model=ImageDescription, summary="Look at that")
def describe_path(
    request: DescribePathRequest,
    vision: VisionDep,
    config: ConfigDep,
    camera_monitor: CameraMonitorDep,
) -> ImageDescription:
    """Describe an image already on this machine.

    Confined to `KAI_TOOLS_ALLOWED_PATHS` - the same list the file tools use.
    A second list for vision would be a second thing to keep in step, and the
    first time they disagreed one of them would be wrong.
    """
    image = vision.read(request.path, allowed=config.tools.allowed_paths)
    with _vision_lease(camera_monitor, config):
        if config.deep_think.enabled:
            camera_monitor.require_available()
        return _to_schema(
            vision.describe(image, Detail(request.detail), request.prompt)
        )


@router.post(
    "/camera",
    response_model=ImageDescription,
    summary="Look through the camera once",
)
def describe_camera(
    request: CameraCaptureRequest,
    camera: CameraDep,
    camera_monitor: CameraMonitorDep,
    vision: VisionDep,
    config: ConfigDep,
) -> ImageDescription:
    """Capture one frame only for this explicit request, then describe and drop it."""
    if not vision.available:
        raise VisionUnsupportedError(
            "no vision model is configured. Set KAI_VISION_MODEL before "
            "requesting a camera frame."
        )
    camera_monitor.require_available()
    with _vision_lease(camera_monitor, config):
        frame = camera.capture()
        # Confirm the gate immediately before transferring pixels to the PC.
        camera_monitor.require_available()
        return _to_schema(
            vision.look(
                frame,
                detail=Detail(request.detail),
                source="camera",
                prompt=request.prompt,
            )
        )


@router.post("/camera/direction", summary="Renew local 2D movement tracking")
def camera_direction(
    request: Request, response: Response, camera_monitor: CameraMonitorDep
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("X-Kai-Attention") != "motion":
        return {"state": "paused"}
    return camera_monitor.direction.poll()


@router.get("/camera/live", summary="Live camera recognition status")
def camera_live(camera_monitor: CameraMonitorDep) -> dict:
    """Expose only ephemeral recognition text and workload-gate state."""
    return camera_monitor.snapshot()


@router.put("/camera/live", summary="Control optional live observations")
def control_camera_live(
    request: LiveCameraControl, camera_monitor: CameraMonitorDep
) -> dict:
    camera_monitor.set_paused(request.paused)
    camera_monitor.set_enabled(request.enabled)
    return camera_monitor.snapshot()


@router.get("/workload", summary="Gaming PC workload signal")
def gaming_workload(camera_monitor: CameraMonitorDep) -> dict:
    return camera_monitor.workload_snapshot()


@router.post("/workload/stop-ai", summary="Pause new Gaming PC AI work")
def stop_gaming_pc_ai(camera_monitor: CameraMonitorDep) -> dict:
    # POST remains bearer-token-only under the existing auth middleware.
    return camera_monitor.stop_pc_ai()


@router.post("/workload/resume-ai", summary="Allow new work after fresh checks")
def resume_gaming_pc_ai(camera_monitor: CameraMonitorDep) -> dict:
    return camera_monitor.resume_pc_ai()
