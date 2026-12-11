from decimal import ROUND_DOWN, Decimal

from rest_framework import serializers

from config.api import StrictInputMixin
from consultations.models import ConsultationSession
from wallets.models import MONEY_MAX


class SessionInput(StrictInputMixin, serializers.Serializer):
    rate_per_minute = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        max_value=(MONEY_MAX / 5).quantize(Decimal("0.01"), rounding=ROUND_DOWN),
    )


class AssignmentInput(StrictInputMixin, serializers.Serializer):
    provider_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class EmptyInput(StrictInputMixin, serializers.Serializer):
    pass


class SessionOutput(serializers.ModelSerializer):
    talk_duration = serializers.DurationField(allow_null=True, read_only=True)
    billed_duration = serializers.DurationField(read_only=True)

    class Meta:
        model = ConsultationSession
        fields = (
            "id",
            "owner",
            "provider",
            "state",
            "rate_per_minute",
            "created_at",
            "started_at",
            "ended_at",
            "completion_processed_at",
            "ended_by",
            "ending_user",
            "ending_reason",
            "talk_duration",
            "billed_minutes",
            "billed_duration",
            "total_charged",
        )
