from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from consultations.services import (
    accept_session,
    assign_session,
    create_session,
    start_session,
)
from users.models import User
from users.services import register_user
from wallets.models import RechargeTransaction
from wallets.services import initiate_recharge, resolve_recharge


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def owner(db):
    return register_user(username="customer", password="Sample-strong-password-42")


@pytest.fixture
def provider(db):
    return User.objects.create_user(username="provider", role=User.Role.PROVIDER)


@pytest.fixture
def clock(monkeypatch):
    origin = datetime(2026, 1, 1, tzinfo=UTC)
    current = origin
    monkeypatch.setattr("django.utils.timezone.now", lambda: current)

    def set_time(**offset):
        nonlocal current
        current = origin + timedelta(**offset)
        return current

    return set_time


@pytest.fixture
def fund(owner):
    def recharge(amount):
        entry = initiate_recharge(owner, Decimal(amount))
        return resolve_recharge(entry.reference, RechargeTransaction.Status.SUCCESS)

    return recharge


@pytest.fixture
def accepted(owner, provider):
    def create():
        session = create_session(owner, Decimal("50.00"))
        assign_session(session.pk, owner, provider.pk)
        return accept_session(session.pk, provider)

    return create


@pytest.fixture
def running(owner, accepted, fund, clock):
    def create(balance="250.00"):
        fund(balance)
        session = accepted()
        return start_session(session.pk, owner)

    return create
