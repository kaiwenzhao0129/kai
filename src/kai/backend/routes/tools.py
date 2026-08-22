"""Tool endpoints.

`GET /tools` lists what exists - descriptions only, never anything callable.
`POST /tools/execute` asks the manager to run one; the manager, not this
route, decides whether it may.

A tool that needs confirmation returns **409 Conflict** with a token and a
human-readable summary. The client shows the summary to a person, and only a
person's decision produces the second request. That is the whole point: a model
can name a tool, but it cannot approve one.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from kai.backend.deps import ToolsDep
from kai.backend.schemas import ExecuteToolRequest, ToolDescription, ToolResult
from kai.errors import ConfirmationRequiredError

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("", response_model=list[ToolDescription], summary="List tools")
def list_tools(tools: ToolsDep) -> list[ToolDescription]:
    """Safe to show a model: names, descriptions, parameters, permissions."""
    return [ToolDescription(**description) for description in tools.list()]


@router.post(
    "/execute",
    response_model=ToolResult,
    summary="Run a tool",
    responses={
        409: {"description": "Confirmation required; retry with the token"},
        403: {"description": "Not permitted, or the confirmation was invalid"},
        501: {"description": "The tool system is disabled"},
    },
)
def execute(request: ExecuteToolRequest, tools: ToolsDep):
    try:
        result = tools.execute(
            request.tool,
            request.arguments,
            confirmation=request.confirmation,
        )
    except ConfirmationRequiredError as exc:
        # 409 rather than 403: the request is not forbidden, it is incomplete.
        # Retrying it unchanged is wrong; retrying with the token is right.
        return JSONResponse(
            status_code=409,
            content={
                "error": "ConfirmationRequiredError",
                "detail": str(exc),
                "confirmation_token": exc.token,
                "summary": exc.summary,
            },
        )
    return ToolResult(
        tool=result.tool, ok=result.ok, output=result.output, data=dict(result.data)
    )
