from django.db import transaction

from users.models import User
from wallets.models import Wallet


@transaction.atomic
def register_user(*, username: str, password: str) -> User:
    user = User.objects.create_user(username=username, password=password)
    Wallet.objects.create(user=user)
    return user
