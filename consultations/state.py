from config.api import BusinessError
from consultations.models import ConsultationSession

State = ConsultationSession.State
PREDECESSOR = {
    State.ASSIGNED: State.UNASSIGNED,
    State.ACCEPTED_BY_PROVIDER: State.ASSIGNED,
    State.IN_PROGRESS: State.ACCEPTED_BY_PROVIDER,
    State.COMPLETED: State.IN_PROGRESS,
}


def require_transition(session: ConsultationSession, target: State) -> None:
    if session.state != PREDECESSOR[target]:
        raise BusinessError(
            "invalid_transition",
            f"Cannot move a session from {session.state} to {target}.",
        )
