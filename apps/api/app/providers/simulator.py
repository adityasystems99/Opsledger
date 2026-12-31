"""A stand-in for the payment provider and the carrier. It moves no money.

It keeps its own records, each committed at once, so it behaves like a separate system:
it is idempotent by key, can be asked about a key, and can fail the two ways Chaos Mode
needs (an error before doing anything, or doing the work and losing the response).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ProviderCall, ProviderTransaction
from app.db.session import session_scope
from app.domain.enums import ChaosScenario

REFUND = "REFUND"
CANCEL = "CANCEL_SHIPMENT"


class ProviderUnavailable(Exception):
    """HTTP 503: nothing was done."""


class ProviderTimeout(Exception):
    """No response. The request may or may not have been carried out."""


@dataclass(frozen=True)
class Faults:
    errors_503: int = 0  # refund requests rejected with 503 before one is accepted
    lost_responses: int = 0  # accepted refund requests whose response never arrives
    dropped_requests: int = 0  # refund requests that time out without being carried out


SCENARIOS = {
    ChaosScenario.PROVIDER_503.value: Faults(errors_503=2),
    ChaosScenario.REFUND_TIMEOUT_AFTER_CANCEL.value: Faults(lost_responses=1),
}


class PaymentSimulator:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def find(self, key: str) -> str | None:
        """The reference of what was done under ``key``, if anything was."""
        with self._factory() as session:
            return session.scalar(
                select(ProviderTransaction.reference).where(
                    ProviderTransaction.idempotency_key == key
                )
            )

    def refund(
        self, workspace_id: uuid.UUID, key: str, amount: Decimal, faults: Faults | None = None
    ) -> str:
        faults = faults or Faults()
        with session_scope(self._factory) as session:
            earlier = (
                session.scalar(
                    select(func.count())
                    .select_from(ProviderCall)
                    .where(ProviderCall.idempotency_key == key)
                )
                or 0
            )
            if earlier < faults.errors_503:
                outcome, reference = "HTTP_503", None
            elif earlier < faults.errors_503 + faults.dropped_requests:
                outcome, reference = "TIMEOUT", None
            else:
                reference = self._apply(session, workspace_id, REFUND, key, amount)
                lost = faults.errors_503 + faults.dropped_requests + faults.lost_responses
                outcome = "TIMEOUT" if earlier < lost else "OK"
            session.add(
                ProviderCall(
                    workspace_id=workspace_id, operation=REFUND, idempotency_key=key,
                    outcome=outcome,
                )
            )  # fmt: skip
        if outcome == "HTTP_503":
            raise ProviderUnavailable("the payment provider returned 503")
        if outcome == "TIMEOUT" or reference is None:
            raise ProviderTimeout("the payment provider did not respond")
        return reference

    def cancel_shipment(self, workspace_id: uuid.UUID, key: str) -> str:
        with session_scope(self._factory) as session:
            reference = self._apply(session, workspace_id, CANCEL, key, None)
            session.add(
                ProviderCall(
                    workspace_id=workspace_id, operation=CANCEL, idempotency_key=key, outcome="OK"
                )
            )
        return reference

    @staticmethod
    def _apply(
        session: Session,
        workspace_id: uuid.UUID,
        operation: str,
        key: str,
        amount: Decimal | None,
    ) -> str:
        found = session.scalar(
            select(ProviderTransaction).where(ProviderTransaction.idempotency_key == key)
        )
        if found is not None:
            if found.amount != amount:
                raise ValueError("idempotency key reused with a different amount")
            return found.reference
        prefix = "RFND" if operation == REFUND else "CNCL"
        reference = f"{prefix}-SIM-{uuid.uuid4().hex[:16].upper()}"
        session.add(
            ProviderTransaction(
                workspace_id=workspace_id, operation=operation, idempotency_key=key,
                reference=reference, amount=amount,
            )
        )  # fmt: skip
        session.flush()
        return reference
