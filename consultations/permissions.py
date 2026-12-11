from django.db.models import Q, QuerySet

from config.api import BusinessError
from consultations.models import ConsultationSession
from users.models import User


def visible_sessions(queryset: QuerySet, actor: User) -> QuerySet:
    return queryset.filter(Q(owner=actor) | Q(provider=actor))


def require_actor(session: ConsultationSession, actor: User, role: User.Role) -> None:
    assigned_id = session.owner_id if role == User.Role.USER else session.provider_id
    if actor.role != role or actor.pk != assigned_id:
        raise BusinessError("forbidden", "You cannot perform this session action.", 403)
