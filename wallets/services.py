from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from config.api import BusinessError, audit
from users.models import User
from wallets.models import MONEY_MAX, RechargeTransaction, Wallet, WalletTransaction


def initiate_recharge(user: User, amount: Decimal) -> RechargeTransaction:
    return RechargeTransaction.objects.create(user=user, amount=amount)


def lock_wallet(user_id: int) -> Wallet:
    return Wallet.objects.select_for_update().get(user_id=user_id)


@transaction.atomic
def resolve_recharge(reference: UUID, status: str) -> RechargeTransaction:
    try:
        recharge = RechargeTransaction.objects.select_for_update().get(
            reference=reference
        )
    except RechargeTransaction.DoesNotExist as exc:
        raise BusinessError(
            "recharge_not_found", "Recharge does not exist.", 404
        ) from exc
    if recharge.status == status:
        return recharge
    if recharge.status != RechargeTransaction.Status.PENDING:
        raise BusinessError(
            "recharge_already_resolved", "Recharge has a different outcome.", 409
        )
    if status == RechargeTransaction.Status.SUCCESS:
        wallet = lock_wallet(recharge.user_id)
        wallet.balance += recharge.amount
        if wallet.balance > MONEY_MAX:
            raise BusinessError(
                "wallet_limit", "Recharge would exceed the wallet limit.", 409
            )
        wallet.save(update_fields=["balance", "updated_at"])
        WalletTransaction.objects.create(
            wallet=wallet,
            kind=WalletTransaction.Kind.CREDIT,
            amount=recharge.amount,
            balance_after=wallet.balance,
            recharge=recharge,
        )
    recharge.status = status
    recharge.resolved_at = timezone.now()
    recharge.save(update_fields=["status", "resolved_at"])
    audit(
        "recharge_resolved", reference=reference, status=status, amount=recharge.amount
    )
    return recharge
