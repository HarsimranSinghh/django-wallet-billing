from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import islice
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from billing.models import BillingRecord
from config.api import audit
from consultations.models import ConsultationSession
from consultations.permissions import require_actor
from consultations.services import get_session, log_transition
from consultations.state import State, require_transition
from users.models import User
from wallets.models import Wallet, WalletTransaction
from wallets.services import lock_wallet

MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Settlement:
    session: ConsultationSession
    newly_billed_minutes: int


def charge_minutes(session: ConsultationSession, wallet: Wallet, count: int) -> None:
    if not count:
        return
    rate = session.rate_per_minute
    minute_numbers = iter(
        range(session.billed_minutes + 1, session.billed_minutes + count + 1)
    )
    while numbers := list(islice(minute_numbers, 500)):
        records = BillingRecord.objects.bulk_create(
            [
                BillingRecord(session=session, minute_number=number, amount=rate)
                for number in numbers
            ]
        )
        ledger_entries = []
        for record in records:
            wallet.balance -= rate
            ledger_entries.append(
                WalletTransaction(
                    wallet=wallet,
                    kind=WalletTransaction.Kind.DEBIT,
                    amount=rate,
                    balance_after=wallet.balance,
                    billing_record=record,
                )
            )
        WalletTransaction.objects.bulk_create(ledger_entries)
    wallet.save(update_fields=["balance", "updated_at"])
    session.billed_minutes += count
    session.total_charged += count * rate
    audit("session_billed", session_id=session.pk, minutes=count, amount=count * rate)


def complete(
    session: ConsultationSession,
    cutoff: datetime,
    observed_at: datetime,
    actor: User | None,
) -> None:
    session.state = State.COMPLETED
    session.ended_at = cutoff
    session.completion_processed_at = observed_at
    session.talk_duration = cutoff - session.started_at
    if actor is None:
        session.ended_by = ConsultationSession.EndingActor.SYSTEM
        session.ending_reason = ConsultationSession.EndingReason.INSUFFICIENT_BALANCE
    else:
        session.ending_user = actor
        session.ended_by = actor.role
        session.ending_reason = ConsultationSession.EndingReason.MANUAL
    log_transition(session)


def settle_locked(session: ConsultationSession, actor: User | None) -> Settlement:
    require_transition(session, State.COMPLETED)
    wallet = lock_wallet(session.owner_id)
    observed_at = timezone.now()
    cutoff = max(observed_at, session.started_at + session.billed_minutes * MINUTE)
    due = (cutoff - session.started_at) // MINUTE - session.billed_minutes
    paid = min(due, int(wallet.balance // session.rate_per_minute))
    charge_minutes(session, wallet, paid)
    if paid < due or (actor is None and wallet.balance < session.rate_per_minute):
        complete(
            session,
            session.started_at + session.billed_minutes * MINUTE,
            observed_at,
            None,
        )
    elif actor is not None:
        complete(session, cutoff, observed_at, actor)
    if paid or session.state == State.COMPLETED:
        session.save(
            update_fields=[
                "billed_minutes",
                "total_charged",
                "state",
                "ended_at",
                "completion_processed_at",
                "talk_duration",
                "ended_by",
                "ending_user",
                "ending_reason",
            ]
        )
    return Settlement(session, paid)


@transaction.atomic
def bill_session(session_id: UUID) -> Settlement:
    session = get_session(session_id, lock=True)
    if session.state == State.COMPLETED:
        return Settlement(session, 0)
    return settle_locked(session, None)


@transaction.atomic
def end_session(session_id: UUID, actor: User) -> ConsultationSession:
    session = get_session(session_id, actor, lock=True)
    require_actor(session, actor, actor.role)
    return settle_locked(session, actor).session
