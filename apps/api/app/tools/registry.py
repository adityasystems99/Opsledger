"""The three tools a language model may request, and no others.

Phase 1 fixes the names only. ``lookup_order`` and ``check_eligibility`` are implemented in
Phase 3 and ``execute_refund`` in Phase 4. Retrieval, shipment cancellation and
reconciliation are internal services, never tools. ``agent_tool_events`` has a CHECK
constraint that admits only these names.
"""

from __future__ import annotations

from app.domain.enums import ToolName

EXPOSED_TOOLS: tuple[ToolName, ...] = (
    ToolName.LOOKUP_ORDER,
    ToolName.CHECK_ELIGIBILITY,
    ToolName.EXECUTE_REFUND,
)
