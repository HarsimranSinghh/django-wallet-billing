from django.db import models
from django.db.models import Q


class BillingRecord(models.Model):
    session = models.ForeignKey(
        "consultations.ConsultationSession", on_delete=models.PROTECT
    )
    minute_number = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "minute_number"], name="one_charge_per_minute"
            ),
            models.CheckConstraint(
                condition=Q(minute_number__gte=1, amount__gt=0),
                name="valid_minute_charge",
            ),
        ]
