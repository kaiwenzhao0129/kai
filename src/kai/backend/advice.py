"""Assembling the upgrade advisor's inputs, once.

Two callers ask Kai what it would suggest, and they must ask it the same way:

- `POST /observability/advice`, where a person is waiting for the answer;
- the `self_advice` task action, where nobody is and the point is that Kai
  notices anyway.

Before this there was one caller and the composition sat in the route. A second
copy in `actions.py` would be two renderings of the same inventory, drifting -
and the failure mode is quiet, because an advisor briefed with a slightly wrong
machine list still answers confidently. `docs/architecture.md` puts composition
in the backend; this is the backend doing it in one place.

## The two rules this file exists to keep

**The inventory is rendered by code from what answered.** A node that replied
to a probe, a config that was loaded. Nothing inferred, and nothing the model
said can get back in - `advisor.Inventory` says so and this is the only thing
that builds one.

**The model is reached through the interface.** Not `brain.ask`: an unrouted
call is not recorded as a generation, which would make the advisor's own model
calls invisible to the critique that reads them.
`test_no_new_unrouted_caller_appears` caught exactly that once already.

Specification: `specs/37-upgrade-advisor.md`
"""

from __future__ import annotations

from typing import Any

from kai.logging import get_logger
from kai.observability.advisor import Inventory, Recommendation, advise
from kai.router import Priority, TaskKind

log = get_logger(__name__)

__all__ = ["advice_from", "inventory_of"]


def inventory_of(brain: Any, nodes: Any, tools: Any, config: Any) -> Inventory:
    """What is true about this system, as the parts themselves report it."""
    known = nodes.list()
    return Inventory(
        model=brain.model,
        provider=brain.provider,
        nodes=tuple(
            f"{node.name} ({'reachable' if node.present else 'not answering'})"
            for node in known
        ),
        # Reported by the nodes themselves, deduplicated. A model somebody
        # believes is installed and a model a node listed are different claims.
        models=tuple(sorted({m.name for n in known for m in n.models})),
        tools_enabled=tools.enabled,
        vision_model=config.vision.model,
    )


def advice_from(
    recorder: Any,
    interface: Any,
    brain: Any,
    nodes: Any,
    tools: Any,
    config: Any,
) -> list[Recommendation]:
    """What Kai would suggest, given what it has noticed about itself.

    Empty, without calling a model, when the critique found nothing. A model
    asked to find improvements in a system with no measured problems will find
    some, and they will be invented.
    """
    found = recorder.critique()
    if not found:
        return []

    def advisor(prompt: str) -> str:
        # `REASONING` and `QUALITY` because this is the nightly pass's
        # situation - nobody is watching a cursor, and reasoning about your own
        # machine is what the slower, stronger model is for.
        return interface.text(
            prompt, kind=TaskKind.REASONING, priority=Priority.QUALITY
        )

    return advise(found, inventory_of(brain, nodes, tools, config), advisor)
