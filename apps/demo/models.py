"""Isolated visitor demo session models kept completely separate from staff organizations."""

from __future__ import annotations

import uuid

from django.db import models

from apps.reconciliation.models import Case


class DemoSession(models.Model):
    """Ephemeral server-side sandbox state for one visitor session."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_key_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=["expires_at"], name="idx_demosession_expires"),
        ]

    def __str__(self) -> str:
        return f"DemoSession {self.id}"


class DemoAction(models.Model):
    """Simulated visitor note scoped strictly to one DemoSession on synthetic cases."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    demo_session = models.ForeignKey(
        DemoSession,
        on_delete=models.CASCADE,
        related_name="actions",
    )
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="demo_actions",
    )
    action = models.CharField(max_length=24, default="START_REVIEW")
    note = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["demo_session", "case"],
                name="idx_demoaction_sess_case",
            ),
        ]

    def __str__(self) -> str:
        return f"DemoAction {self.action} ({self.case_id})"
