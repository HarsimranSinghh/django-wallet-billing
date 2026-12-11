from decimal import Decimal
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import Q

MONEY_MAX = Decimal("9999999999.99")


class Wallet(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(balance__gte=0, balance__lte=MONEY_MAX),
                name="wallet_valid_balance",
            )
        ]


class RechargeTransaction(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING"
        SUCCESS = "SUCCESS"
        FAILED = "FAILED"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reference = models.UUIDField(default=uuid4, unique=True, editable=False)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=7, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="recharge_positive_amount"
            ),
            models.CheckConstraint(
                condition=Q(status="PENDING", resolved_at__isnull=True)
                | Q(status__in=["SUCCESS", "FAILED"], resolved_at__isnull=False),
                name="recharge_valid_resolution",
            ),
        ]


class WalletTransaction(models.Model):
    class Kind(models.TextChoices):
        CREDIT = "CREDIT"
        DEBIT = "DEBIT"

    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT)
    kind = models.CharField(max_length=6, choices=Kind.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    recharge = models.OneToOneField(
        RechargeTransaction, null=True, on_delete=models.PROTECT
    )
    billing_record = models.OneToOneField(
        "billing.BillingRecord", null=True, on_delete=models.PROTECT
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["wallet", "id"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0, balance_after__gte=0),
                name="ledger_valid_amounts",
            ),
            models.CheckConstraint(
                condition=Q(
                    kind="CREDIT", recharge__isnull=False, billing_record__isnull=True
                )
                | Q(kind="DEBIT", recharge__isnull=True, billing_record__isnull=False),
                name="ledger_valid_source",
            ),
        ]
