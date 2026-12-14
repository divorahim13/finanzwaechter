"""Django Forms for staff CSV upload and preview confirmation (DE-1 profile)."""

from __future__ import annotations

from typing import Any

from django import forms

from apps.accounts.models import Account
from apps.accounts.services import get_scoped_accounts
from apps.imports.validator import MAX_FILE_BYTES, MAX_PERIOD_DAYS


class ImportUploadForm(forms.Form):
    """Staff-only form selecting a scoped active account, period, and two DE-1 CSV files."""

    account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        required=True,
        widget=forms.Select(attrs={"class": "form-select fw-select"}),
    )
    period_start = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control fw-search-input"}),
    )
    period_end = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control fw-search-input"}),
    )
    bank_file = forms.FileField(
        required=True,
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".csv,text/csv"}),
    )
    ledger_file = forms.FileField(
        required=True,
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".csv,text/csv"}),
    )

    def __init__(self, *args: Any, user: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        scoped_qs = get_scoped_accounts(user)
        account_field = self.fields["account"]
        if isinstance(account_field, forms.ModelChoiceField):
            account_field.queryset = scoped_qs

    def clean_bank_file(self) -> Any:
        uploaded = self.cleaned_data.get("bank_file")
        if uploaded is not None and uploaded.size > MAX_FILE_BYTES:
            raise forms.ValidationError("Bank CSV exceeds the 5 MiB limit.")
        return uploaded

    def clean_ledger_file(self) -> Any:
        uploaded = self.cleaned_data.get("ledger_file")
        if uploaded is not None and uploaded.size > MAX_FILE_BYTES:
            raise forms.ValidationError("Ledger CSV exceeds the 5 MiB limit.")
        return uploaded

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean() or {}
        start = cleaned.get("period_start")
        end = cleaned.get("period_end")
        if start is not None and end is not None:
            if start > end:
                self.add_error("period_end", "End date must not be before start date.")
            elif (end - start).days + 1 > MAX_PERIOD_DAYS:
                self.add_error("period_end", f"Period must not exceed {MAX_PERIOD_DAYS} days.")
        return cleaned


class ImportConfirmForm(forms.Form):
    """Preview confirmation form carrying optimistic version, idempotency key, and dup consent."""

    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput())
    idempotency_key = forms.CharField(
        max_length=128,
        required=True,
        widget=forms.HiddenInput(),
    )
    approve_duplicates = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
