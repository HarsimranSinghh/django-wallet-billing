import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse

from consultations.models import ConsultationSession
from consultations.state import State
from users.models import User
from users.services import register_user

pytestmark = pytest.mark.django_db


def test_insufficient_and_exact_start_balance(client, owner, accepted, fund):
    fund("249.99")
    session = accepted()
    client.force_authenticate(owner)
    route = reverse("session-start", args=[session.pk])
    response = client.post(route)
    assert (response.status_code, response.data["code"]) == (
        400,
        "insufficient_start_balance",
    )
    session.refresh_from_db()
    assert session.state == State.ACCEPTED_BY_PROVIDER
    assert session.started_at is None
    fund("0.01")
    response = client.post(route)
    assert response.status_code == 200, response.data
    assert response.data["state"] == State.IN_PROGRESS
    assert response.data["started_at"]


def test_invalid_transition_returns_400(client, owner, accepted):
    session = accepted()
    client.force_authenticate(owner)
    response = client.post(reverse("session-end", args=[session.pk]))
    assert (response.status_code, response.data["code"]) == (400, "invalid_transition")
    session.refresh_from_db()
    assert session.state == State.ACCEPTED_BY_PROVIDER


def test_role_and_object_permissions(client, owner, provider, running):
    session = running()
    args = [session.pk]
    outsider = register_user(username="outsider", password="An-outer-password-81")
    other_provider = User.objects.create_user(
        username="otherprovider", role=User.Role.PROVIDER
    )
    for actor in (outsider, other_provider):
        client.force_authenticate(actor)
        assert client.get(reverse("session-detail", args=args)).status_code == 404
        assert client.post(reverse("session-accept", args=args)).status_code == 404
        assert client.post(reverse("session-end", args=args)).status_code == 404
    client.force_authenticate(owner)
    assert client.post(reverse("session-accept", args=args)).status_code == 403
    client.force_authenticate(provider)
    assert client.get(reverse("session-detail", args=args)).status_code == 200
    assert client.post(reverse("session-start", args=args)).status_code == 403
    assert (
        client.post(
            reverse("session-create"), {"rate_per_minute": "50"}, format="json"
        ).status_code
        == 403
    )


def test_running_rate_is_not_client_editable(client, owner, running):
    session = running()
    client.force_authenticate(owner)
    payload = {"rate_per_minute": "0.01"}
    response = client.patch(
        reverse("session-detail", args=[session.pk]), payload, format="json"
    )
    assert response.status_code == 405
    response = client.post(
        reverse("session-end", args=[session.pk]), payload, format="json"
    )
    assert response.status_code == 400
    session.refresh_from_db()
    assert session.rate_per_minute == 50
    assert session.state == State.IN_PROGRESS


def test_database_rejects_two_active_sessions(running, accepted):
    existing = running()
    second = accepted()
    with pytest.raises(IntegrityError), transaction.atomic():
        ConsultationSession.objects.filter(pk=second.pk).update(
            state=State.IN_PROGRESS, started_at=existing.started_at
        )
