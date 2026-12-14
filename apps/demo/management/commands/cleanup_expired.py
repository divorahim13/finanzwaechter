"""Retention cleanup command for expired previews, demo sessions, and idempotency keys (07).

Never deletes the active synthetic demo baseline Run or any confirmed staff Runs.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import IdempotencyRecord
from apps.demo.models import DemoSession
from apps.imports.models import DuplicateRowRecord, ImportPair, ImportPairStatus, SourceRow


class Command(BaseCommand):
    help = (
        "Clean up expired unconfirmed import previews (>30m), expired visitor demo sessions "
        "(>30m), and expired idempotency records (>24h) without touching active baselines."
    )

    def handle(self, *args: Any, **options: Any) -> None:
        now = timezone.now()

        with transaction.atomic():
            expired_demo_count, _ = DemoSession.objects.filter(expires_at__lte=now).delete()
            expired_idem_count, _ = IdempotencyRecord.objects.filter(expires_at__lte=now).delete()

            # Delete only expired/unconfirmed previews that have NO linked Run.
            expired_preview_ids = list(
                ImportPair.objects.filter(
                    status__in=[ImportPairStatus.PREVIEW, ImportPairStatus.EXPIRED],
                    expires_at__lte=now,
                    run__isnull=True,
                ).values_list("id", flat=True)
            )
            deleted_previews = 0
            if expired_preview_ids:
                DuplicateRowRecord.objects.filter(import_pair_id__in=expired_preview_ids).delete()
                SourceRow.objects.filter(import_pair_id__in=expired_preview_ids).delete()
                deleted_previews, _ = ImportPair.objects.filter(id__in=expired_preview_ids).delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Cleanup complete: demo_sessions={expired_demo_count}, "
                f"idempotency_records={expired_idem_count}, "
                f"expired_previews={deleted_previews}."
            )
        )
