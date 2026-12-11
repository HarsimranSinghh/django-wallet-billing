from unittest.mock import patch

import pytest
from django.db import IntegrityError
from django.urls import reverse

from users.models import User
from users.services import register_user
from wallets.models import Wallet

pytestmark = pytest.mark.django_db


def test_registration_and_jwt(client):
    credentials = {"username": "newuser", "password": "A-strong-password-351"}
    response = client.post(reverse("register"), credentials, format="json")
    assert response.status_code == 201, response.data
    assert response.data["role"] == "USER"
    assert Wallet.objects.get(user_id=response.data["id"]).balance == 0
    pair = client.post(reverse("token"), credentials, format="json")
    assert pair.status_code == 200, pair.data
    refreshed = client.post(
        reverse("token-refresh"), {"refresh": pair.data["refresh"]}, format="json"
    )
    assert refreshed.status_code == 200, refreshed.data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}")
    assert client.get(reverse("wallet")).data == {"balance": "0.00", "currency": "INR"}


@pytest.mark.parametrize("payload", [{"role": "PROVIDER"}, {"password": "123"}])
def test_registration_rejects_role_and_weak_password(client, payload):
    data = {"username": "newuser", "password": "A-strong-password-351", **payload}
    assert client.post(reverse("register"), data, format="json").status_code == 400
    assert not User.objects.exists()


def test_registration_rolls_back_wallet_failure():
    with (
        patch("users.services.Wallet.objects.create", side_effect=IntegrityError),
        pytest.raises(IntegrityError),
    ):
        register_user(username="newuser", password="A-strong-password-351")
    assert not User.objects.exists()
