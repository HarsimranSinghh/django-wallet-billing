from decimal import Decimal

from rest_framework import serializers

from config.api import StrictInputMixin
from wallets.models import RechargeTransaction


class BalanceSerializer(serializers.Serializer):
    balance = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField()


class RechargeInput(StrictInputMixin, serializers.Serializer):
    amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01")
    )


class RechargeOutput(serializers.ModelSerializer):
    class Meta:
        model = RechargeTransaction
        fields = ("reference", "amount", "status")


class CallbackInput(StrictInputMixin, serializers.Serializer):
    reference = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=[RechargeTransaction.Status.SUCCESS, RechargeTransaction.Status.FAILED]
    )
