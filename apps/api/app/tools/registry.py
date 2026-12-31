"""The three tools a language model may request, and no others.

``lookup_order``, ``check_eligibility`` and ``execute_refund`` are in the modules of those
names. Retrieval, shipment cancellation and reconciliation are internal services, never
tools. ``agent_tool_events`` has a CHECK constraint that admits only these names.
"""

from __future__ import annotations

from app.domain.enums import ToolName

EXPOSED_TOOLS: tuple[ToolName, ...] = (
    ToolName.LOOKUP_ORDER,
    ToolName.CHECK_ELIGIBILITY,
    ToolName.EXECUTE_REFUND,
)
