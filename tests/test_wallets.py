from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from wallets.models import RechargeTransaction, Wallet, WalletTransaction
from wallets.services import initiate_recharge, resolve_recharge

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("amount", ["0", "-1", "0.001"])
def test_rejects_invalid_recharge(client, owner, amount):
    client.force_authenticate(owner)
    response = client.post(reverse("recharge"), {"amount": amount}, format="json")
    assert response.status_code == 400
    assert response.data["code"] == "validation_error"
    assert not RechargeTransaction.objects.exists()


def test_duplicate_callback_credits_once(client, owner, settings):
    settings.RECHARGE_CALLBACK_KEY = "recharge-test-key"
    client.force_authenticate(owner)
    response = client.post(reverse("recharge"), {"amount": "250.00"}, format="json")
    assert response.status_code == 201
    client = APIClient()
    body = {"reference": response.data["reference"], "status": "SUCCESS"}
    route = reverse("recharge-callback")
    assert client.post(route, body, format="json").status_code == 401
    client.credentials(HTTP_X_RECHARGE_KEY=settings.RECHARGE_CALLBACK_KEY)
    assert (
        client.post(route, {**body, "amount": "9999"}, format="json").status_code == 400
    )
    for _ in range(2):
        assert client.post(route, body, format="json").status_code == 200
    assert (
        client.post(route, {**body, "status": "FAILED"}, format="json").status_code
        == 409
    )
    assert Wallet.objects.get(user=owner).balance == Decimal("250")
    ledger_entry = WalletTransaction.objects.get()
    assert ledger_entry.amount == ledger_entry.balance_after == Decimal("250")
    assert ledger_entry.recharge.reference.hex == body["reference"].replace("-", "")


def test_failed_callback_never_credits(owner):
    recharge = initiate_recharge(owner, Decimal("250"))
    assert resolve_recharge(recharge.reference, "FAILED").status == "FAILED"
    assert resolve_recharge(recharge.reference, "FAILED").status == "FAILED"
    assert Wallet.objects.get(user=owner).balance == 0
    assert not WalletTransaction.objects.exists()


def test_callback_rollback_and_retry(owner):
    recharge = initiate_recharge(owner, Decimal("250"))
    with patch(
        "wallets.services.WalletTransaction.objects.create", side_effect=IntegrityError
    ):
        with pytest.raises(IntegrityError):
            resolve_recharge(recharge.reference, "SUCCESS")
    recharge.refresh_from_db()
    assert recharge.status == "PENDING"
    assert Wallet.objects.get(user=owner).balance == 0
    assert not WalletTransaction.objects.exists()
    resolve_recharge(recharge.reference, "SUCCESS")
    assert Wallet.objects.get(user=owner).balance == Decimal("250")


def test_database_rejects_negative_wallet(owner):
    with pytest.raises(IntegrityError), transaction.atomic():
        Wallet.objects.filter(user=owner).update(balance=-1)
    assert Wallet.objects.get(user=owner).balance == 0


def test_provider_cannot_access_wallet(client, provider):
    client.force_authenticate(provider)
    assert client.get(reverse("wallet")).status_code == 403
