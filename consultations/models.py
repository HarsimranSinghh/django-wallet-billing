from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class ConsultationSession(models.Model):
    class State(models.TextChoices):
        UNASSIGNED = "UNASSIGNED"
        ASSIGNED = "ASSIGNED"
        ACCEPTED_BY_PROVIDER = "ACCEPTED_BY_PROVIDER"
        IN_PROGRESS = "IN_PROGRESS"
        COMPLETED = "COMPLETED"

    class EndingActor(models.TextChoices):
        USER = "USER"
        PROVIDER = "PROVIDER"
        SYSTEM = "SYSTEM"

    class EndingReason(models.TextChoices):
        MANUAL = "MANUAL"
        INSUFFICIENT_BALANCE = "INSUFFICIENT_BALANCE"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_consultations",
    )
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.PROTECT,
        related_name="assigned_consultations",
    )
    state = models.CharField(
        max_length=20, choices=State.choices, default=State.UNASSIGNED
    )
    rate_per_minute = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    completion_processed_at = models.DateTimeField(null=True)
    ended_by = models.CharField(max_length=8, choices=EndingActor.choices, null=True)
    ending_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT
    )
    ending_reason = models.CharField(
        max_length=20, choices=EndingReason.choices, null=True
    )
    talk_duration = models.DurationField(null=True)
    billed_minutes = models.PositiveIntegerField(default=0)
    total_charged = models.DecimalField(max_digits=24, decimal_places=2, default=0)

    @property
    def billed_duration(self) -> timedelta:
        return timedelta(minutes=self.billed_minutes)

    class Meta:
        indexes = [
            models.Index(fields=["provider", "state"]),
            models.Index(
                fields=["id"],
                condition=Q(state="IN_PROGRESS"),
                name="active_session_ids",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["owner"],
                condition=Q(state="IN_PROGRESS"),
                name="one_active_session_per_owner",
            ),
            models.CheckConstraint(
                condition=Q(rate_per_minute__gt=0, total_charged__gte=0),
                name="session_valid_money",
            ),
            models.CheckConstraint(
                condition=Q(state="UNASSIGNED", provider__isnull=True)
                | Q(
                    state__in=[
                        "ASSIGNED",
                        "ACCEPTED_BY_PROVIDER",
                        "IN_PROGRESS",
                        "COMPLETED",
                    ],
                    provider__isnull=False,
                ),
                name="session_valid_assignment",
            ),
            models.CheckConstraint(
                condition=Q(
                    state__in=["IN_PROGRESS", "COMPLETED"], started_at__isnull=False
                )
                | Q(
                    state__in=["UNASSIGNED", "ASSIGNED", "ACCEPTED_BY_PROVIDER"],
                    started_at__isnull=True,
                    billed_minutes=0,
                    total_charged=0,
                ),
                name="session_valid_start",
            ),
            models.CheckConstraint(
                condition=Q(
                    state="COMPLETED",
                    ended_at__isnull=False,
                    ended_at__gte=F("started_at"),
                    completion_processed_at__isnull=False,
                    talk_duration__isnull=False,
                    talk_duration=F("ended_at") - F("started_at"),
                )
                | (
                    ~Q(state="COMPLETED")
                    & Q(
                        ended_at__isnull=True,
                        completion_processed_at__isnull=True,
                        talk_duration__isnull=True,
                    )
                ),
                name="session_valid_end_time",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        state="COMPLETED",
                        ended_by__isnull=False,
                        ending_reason__isnull=False,
                    )
                    & (
                        Q(
                            ended_by="SYSTEM",
                            ending_reason="INSUFFICIENT_BALANCE",
                            ending_user__isnull=True,
                        )
                        | (
                            Q(ending_reason="MANUAL", ending_user__isnull=False)
                            & (
                                Q(ended_by="USER", ending_user=F("owner"))
                                | Q(ended_by="PROVIDER", ending_user=F("provider"))
                            )
                        )
                    )
                )
                | (
                    ~Q(state="COMPLETED")
                    & Q(
                        ended_by__isnull=True,
                        ending_reason__isnull=True,
                        ending_user__isnull=True,
                    )
                ),
                name="session_valid_ending_actor",
            ),
        ]
