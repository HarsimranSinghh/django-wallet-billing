from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.db import IntegrityError
from django.urls import reverse
from rest_framework.test import APIClient

from billing.models import BillingRecord
from billing.services import bill_session, end_session
from consultations.state import State
from wallets.models import Wallet, WalletTransaction

pytestmark = pytest.mark.django_db


def test_two_minute_happy_path(client, owner, provider, settings, clock):
    settings.RECHARGE_CALLBACK_KEY = "recharge-test-key"
    settings.BILLING_TRIGGER_KEY = "billing-test-key"
    client.force_authenticate(owner)
    recharge = client.post(reverse("recharge"), {"amount": "250.00"}, format="json")
    assert recharge.status_code == 201
    internal = APIClient()
    callback = internal.post(
        reverse("recharge-callback"),
        {"reference": recharge.data["reference"], "status": "SUCCESS"},
        format="json",
        HTTP_X_RECHARGE_KEY=settings.RECHARGE_CALLBACK_KEY,
    )
    assert callback.status_code == 200
    client.force_authenticate(owner)
    created = client.post(
        reverse("session-create"), {"rate_per_minute": "50.00"}, format="json"
    )
    assert created.status_code == 201, created.data
    args = [created.data["id"]]
    assignment = client.post(
        reverse("session-assign", args=args),
        {"provider_id": provider.pk},
        format="json",
    )
    assert assignment.status_code == 200, assignment.data
    client.force_authenticate(provider)
    assert client.post(reverse("session-accept", args=args)).status_code == 200
    client.force_authenticate(owner)
    assert client.post(reverse("session-start", args=args)).status_code == 200
    clock(minutes=2)
    billing_url = reverse("session-bill", args=args)
    assert (
        internal.post(
            billing_url, HTTP_X_BILLING_KEY=settings.RECHARGE_CALLBACK_KEY
        ).status_code
        == 401
    )
    billed = internal.post(billing_url, HTTP_X_BILLING_KEY=settings.BILLING_TRIGGER_KEY)
    assert billed.status_code == 200, billed.data
    assert billed.data["newly_billed_minutes"] == 2
    client.force_authenticate(owner)
    response = client.post(reverse("session-end", args=args))
    assert response.status_code == 200, response.data
    assert response.data["ended_by"] == "USER"
    assert response.data["ending_reason"] == "MANUAL"
    assert response.data["state"] == State.COMPLETED
    assert response.data["total_charged"] == "100.00"
    assert (
        response.data["talk_duration"] == response.data["billed_duration"] == "00:02:00"
    )
    assert client.get(reverse("wallet")).data["balance"] == "150.00"
    entries = list(WalletTransaction.objects.order_by("pk"))
    assert [entry.kind for entry in entries] == ["CREDIT", "DEBIT", "DEBIT"]
    assert [entry.balance_after for entry in entries] == [250, 200, 150]
    assert [entry.billing_record.minute_number for entry in entries[1:]] == [1, 2]


def test_delayed_tick_and_duplicates(running, owner, clock):
    session = running()
    clock(seconds=179)
    first = bill_session(session.pk)
    assert first.newly_billed_minutes == 2
    assert bill_session(session.pk).newly_billed_minutes == 0
    clock(minutes=3)
    assert bill_session(session.pk).newly_billed_minutes == 1
    assert list(
        BillingRecord.objects.order_by("minute_number").values_list(
            "minute_number", flat=True
        )
    ) == [1, 2, 3]
    assert Wallet.objects.get(user=owner).balance == 100


@pytest.mark.parametrize(
    ("initial_balance", "elapsed", "remainder"),
    [("290", timedelta(minutes=7, seconds=20), 40), ("250", timedelta(minutes=5), 0)],
)
def test_insufficient_balance_terminates_at_funded_boundary(
    running, owner, clock, initial_balance, elapsed, remainder
):
    session = running(initial_balance)
    observed_at = clock(seconds=elapsed // timedelta(seconds=1))
    result = bill_session(session.pk)
    session.refresh_from_db()
    assert result.newly_billed_minutes == session.billed_minutes == 5
    assert session.state == State.COMPLETED
    assert session.ended_by == "SYSTEM"
    assert session.ending_reason == "INSUFFICIENT_BALANCE"
    assert session.ending_user_id is None
    assert session.talk_duration == session.billed_duration == timedelta(minutes=5)
    assert session.ended_at == session.started_at + timedelta(minutes=5)
    assert session.completion_processed_at == observed_at
    assert session.total_charged == 250
    assert Wallet.objects.get(user=owner).balance == remainder
    clock(minutes=15)
    assert bill_session(session.pk).newly_billed_minutes == 0
    assert BillingRecord.objects.count() == 5


@pytest.mark.parametrize(
    ("elapsed_us", "billed"), [(59_999_999, 0), (60_000_000, 1), (155_000_000, 2)]
)
def test_provider_end_settles_complete_minutes_only(
    running, provider, clock, elapsed_us, billed
):
    session = running()
    clock(microseconds=elapsed_us)
    ended = end_session(session.pk, provider)
    assert ended.ended_by == "PROVIDER"
    assert ended.ending_user_id == provider.pk
    assert ended.talk_duration == timedelta(microseconds=elapsed_us)
    assert ended.billed_minutes == billed
    assert ended.total_charged == billed * 50


@pytest.mark.parametrize(("minutes", "actor"), [(5, "USER"), (6, "SYSTEM")])
def test_manual_end_precedence_when_balance_runs_out(
    running, owner, clock, minutes, actor
):
    session = running()
    clock(minutes=minutes, seconds=45)
    ended = end_session(session.pk, owner)
    assert ended.billed_minutes == 5
    assert ended.ended_by == actor
    expected_duration = timedelta(minutes=5, seconds=45 if actor == "USER" else 0)
    assert ended.talk_duration == expected_duration


def test_billing_rollback_and_retry(running, owner, clock):
    session = running()
    clock(minutes=5)
    with patch(
        "consultations.models.ConsultationSession.save", side_effect=IntegrityError
    ):
        with pytest.raises(IntegrityError):
            bill_session(session.pk)
    session.refresh_from_db()
    assert session.state == State.IN_PROGRESS
    assert session.billed_minutes == session.total_charged == 0
    assert not BillingRecord.objects.exists()
    assert WalletTransaction.objects.count() == 1
    assert Wallet.objects.get(user=owner).balance == Decimal("250")
    assert bill_session(session.pk).newly_billed_minutes == 5
    assert bill_session(session.pk).newly_billed_minutes == 0


def test_management_command_bills_only_active_sessions(running, accepted, clock):
    active = running()
    inactive = accepted()
    clock(minutes=1)
    call_command("bill_sessions")
    assert BillingRecord.objects.get().session_id == active.pk
    inactive.refresh_from_db()
    assert inactive.billed_minutes == 0
