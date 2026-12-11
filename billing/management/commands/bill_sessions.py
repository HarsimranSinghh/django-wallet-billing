from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from billing.services import bill_session
from consultations.models import ConsultationSession


class Command(BaseCommand):
    help = "Settle all consultations currently in progress."

    def handle(self, *args, **options):
        session_ids = ConsultationSession.objects.filter(
            state=ConsultationSession.State.IN_PROGRESS
        ).values_list("pk", flat=True)
        charged = failures = 0
        for session_id in session_ids.iterator():
            try:
                charged += bill_session(session_id).newly_billed_minutes
            except DatabaseError as exc:
                failures += 1
                self.stderr.write(
                    f"Billing failed for {session_id}: {type(exc).__name__}"
                )
        self.stdout.write(f"Newly billed minutes: {charged}")
        if failures:
            raise CommandError(f"Failed to settle {failures} session(s).")
