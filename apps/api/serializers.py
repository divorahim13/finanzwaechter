"""Strict DRF v1 serializers for runs, cases, source rows, reviews, imports, and demo."""

from __future__ import annotations

from rest_framework import serializers


class SourceRowSerializer(serializers.Serializer):
    source_id = serializers.CharField()
    side = serializers.CharField()
    line_number = serializers.IntegerField()
    booking_date = serializers.DateField()
    reference = serializers.CharField()
    amount_cents = serializers.IntegerField()
    currency = serializers.CharField()


class ReviewEventSerializer(serializers.Serializer):
    id = serializers.CharField()
    version = serializers.IntegerField()
    actor = serializers.CharField()
    actor_role = serializers.CharField()
    from_state = serializers.CharField()
    to_state = serializers.CharField()
    to_state_label = serializers.CharField()
    note = serializers.CharField()
    created_at_utc = serializers.CharField()
    created_at_display = serializers.CharField()


class RunSummarySerializer(serializers.Serializer):
    id = serializers.CharField()
    organization = serializers.CharField()
    account_code = serializers.CharField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    period_display = serializers.CharField()
    profile = serializers.CharField()
    currency = serializers.CharField()
    rule_version = serializers.CharField()
    status = serializers.CharField()
    is_demo = serializers.BooleanField()
    bank_input_rows = serializers.IntegerField()
    ledger_input_rows = serializers.IntegerField()
    bank_duplicate_rows = serializers.IntegerField()
    ledger_duplicate_rows = serializers.IntegerField()
    bank_unique_rows = serializers.IntegerField()
    ledger_unique_rows = serializers.IntegerField()
    total_cases = serializers.IntegerField()
    matched_cases = serializers.IntegerField()
    exception_cases = serializers.IntegerField()
    closed_cases = serializers.IntegerField()
    bank_total_cents = serializers.IntegerField()
    ledger_total_cents = serializers.IntegerField()
    net_delta_cents = serializers.IntegerField()
    abs_delta_sum_cents = serializers.IntegerField()
    control_passed = serializers.BooleanField()
    processing_duration_ms = serializers.IntegerField()
    completed_at_utc = serializers.CharField(allow_null=True)


class CaseSummarySerializer(serializers.Serializer):
    id = serializers.CharField()
    run_id = serializers.CharField()
    reference = serializers.CharField()
    reason = serializers.CharField()
    reason_label = serializers.CharField()
    is_exception = serializers.BooleanField()
    has_date_mismatch = serializers.BooleanField()
    review_state = serializers.CharField(allow_blank=True)
    review_state_label = serializers.CharField(allow_blank=True)
    bank_row_count = serializers.IntegerField()
    ledger_row_count = serializers.IntegerField()
    bank_total_cents = serializers.IntegerField(allow_null=True)
    ledger_total_cents = serializers.IntegerField(allow_null=True)
    delta_cents = serializers.IntegerField()
    delta_display = serializers.CharField()
    currency = serializers.CharField()


class CaseListResponseSerializer(serializers.Serializer):
    results = CaseSummarySerializer(many=True)
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    sort = serializers.CharField()
    run_totals = serializers.DictField()


class CaseDetailSerializer(serializers.Serializer):
    id = serializers.CharField()
    run_id = serializers.CharField()
    reference = serializers.CharField()
    reason = serializers.CharField()
    reason_label = serializers.CharField()
    is_exception = serializers.BooleanField()
    has_date_mismatch = serializers.BooleanField()
    explanation = serializers.CharField()
    bank_row_count = serializers.IntegerField()
    ledger_row_count = serializers.IntegerField()
    bank_total_cents = serializers.IntegerField(allow_null=True)
    ledger_total_cents = serializers.IntegerField(allow_null=True)
    bank_total_display = serializers.CharField()
    ledger_total_display = serializers.CharField()
    delta_cents = serializers.IntegerField()
    delta_display = serializers.CharField()
    delta_cents_display = serializers.CharField()
    currency = serializers.CharField()
    review_state = serializers.CharField(allow_blank=True)
    review_state_label = serializers.CharField(allow_blank=True)
    review_version = serializers.IntegerField()
    allowed_actions = serializers.ListField(child=serializers.CharField())
    is_demo = serializers.BooleanField()
    bank_rows = SourceRowSerializer(many=True)
    ledger_rows = SourceRowSerializer(many=True)
    events = ReviewEventSerializer(many=True)


class ImportUploadApiSerializer(serializers.Serializer):
    account_id = serializers.UUIDField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    bank_file = serializers.FileField()
    ledger_file = serializers.FileField()


class ImportConfirmApiSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    approve_duplicates = serializers.BooleanField(default=False)
    idempotency_key = serializers.CharField(max_length=128)


class StaffReviewApiSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["START_REVIEW", "CLOSE_REVIEW", "REOPEN_REVIEW"])
    note = serializers.CharField(min_length=1, max_length=600)
    version = serializers.IntegerField(min_value=1)
    idempotency_key = serializers.CharField(max_length=128)


class DemoReviewApiSerializer(serializers.Serializer):
    case_id = serializers.UUIDField()
    note = serializers.CharField(min_length=1, max_length=600)


class ApiErrorEnvelopeSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    trace_id = serializers.CharField()
    field_errors = serializers.DictField(required=False)
