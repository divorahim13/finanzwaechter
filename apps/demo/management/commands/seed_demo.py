"""Management command to compute and persist the synthetic Mainblick Demo baseline run."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from apps.demo.services import ensure_demo_baseline_run
from apps.reporting.evidence import ensure_security_evidence_records


class Command(BaseCommand):
    help = "Seed Mainblick Demo (DEMO-01, 07.12.-11.12.2026) via the real FW-1 Pandas engine."

    def handle(self, *args: Any, **options: Any) -> None:
        outcome = ensure_demo_baseline_run()
        evidence = ensure_security_evidence_records()
        run = outcome.run
        action = "Created" if outcome.created else "Reused existing"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} demo baseline Run {run.id}: "
                f"{run.total_cases} cases ({run.matched_cases} matched, "
                f"{run.exception_cases} exceptions), "
                f"bank={run.bank_total_cents}c, ledger={run.ledger_total_cents}c, "
                f"net={run.net_delta_cents}c, abs={run.abs_delta_sum_cents}c, "
                f"duration={run.processing_duration_ms}ms, "
                f"evidence_controls={len(evidence)}."
            )
        )
