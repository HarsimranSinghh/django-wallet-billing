from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from config.api import BusinessError, audit
from consultations.models import ConsultationSession
from consultations.permissions import require_actor, visible_sessions
from consultations.state import State, require_transition
from users.models import User
from wallets.services import lock_wallet


def create_session(owner: User, rate_per_minute: Decimal) -> ConsultationSession:
    return ConsultationSession.objects.create(
        owner=owner, rate_per_minute=rate_per_minute
    )


def get_session(
    session_id: UUID, actor: User | None = None, *, lock: bool = False
) -> ConsultationSession:
    sessions = ConsultationSession.objects.all()
    if lock:
        sessions = sessions.select_for_update()
    if actor is not None:
        sessions = visible_sessions(sessions, actor)
    try:
        return sessions.get(pk=session_id)
    except ConsultationSession.DoesNotExist as exc:
        raise BusinessError(
            "session_not_found", "Consultation does not exist.", 404
        ) from exc


def log_transition(session: ConsultationSession) -> None:
    audit(
        "session_transition",
        session_id=session.pk,
        state=session.state,
        reason=session.ending_reason,
    )


@transaction.atomic
def assign_session(
    session_id: UUID, actor: User, provider_id: int
) -> ConsultationSession:
    session = get_session(session_id, actor, lock=True)
    require_actor(session, actor, User.Role.USER)
    require_transition(session, State.ASSIGNED)
    if not User.objects.filter(
        pk=provider_id, role=User.Role.PROVIDER, is_active=True
    ).exists():
        raise BusinessError("invalid_provider", "Select an active provider.")
    session.provider_id = provider_id
    session.state = State.ASSIGNED
    session.save(update_fields=["provider", "state"])
    log_transition(session)
    return session


@transaction.atomic
def accept_session(session_id: UUID, actor: User) -> ConsultationSession:
    session = get_session(session_id, actor, lock=True)
    require_actor(session, actor, User.Role.PROVIDER)
    require_transition(session, State.ACCEPTED_BY_PROVIDER)
    session.state = State.ACCEPTED_BY_PROVIDER
    session.save(update_fields=["state"])
    log_transition(session)
    return session


def start_session(session_id: UUID, actor: User) -> ConsultationSession:
    try:
        with transaction.atomic():
            session = get_session(session_id, actor, lock=True)
            require_actor(session, actor, User.Role.USER)
            require_transition(session, State.IN_PROGRESS)
            wallet = lock_wallet(session.owner_id)
            if ConsultationSession.objects.filter(
                owner_id=session.owner_id, state=State.IN_PROGRESS
            ).exists():
                raise BusinessError(
                    "active_session", "You already have a session in progress."
                )
            if wallet.balance < 5 * session.rate_per_minute:
                raise BusinessError(
                    "insufficient_start_balance",
                    "Starting requires five minutes of balance.",
                )
            session.started_at = timezone.now()
            session.state = State.IN_PROGRESS
            session.save(update_fields=["started_at", "state"])
            log_transition(session)
    except IntegrityError as exc:
        diagnostic = getattr(exc.__cause__, "diag", None)
        if (
            getattr(diagnostic, "constraint_name", None)
            == "one_active_session_per_owner"
        ):
            raise BusinessError(
                "active_session", "You already have a session in progress."
            ) from exc
        raise
    return session
