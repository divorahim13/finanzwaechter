"""Pure Pandas FW-1 reconciliation engine (zero Django HTTP/HTML dependencies).

Groups bank and ledger transactions separately by normalized reference before performing
a 1-to-1 full outer merge, ensuring multi-row groups like FFM-1006 are never double-counted.
All arithmetic runs in exact signed 64-bit integer cents.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from apps.reconciliation.models import CaseReason

RULE_VERSION_FW1 = "FW-1"


class ReconciliationControlError(ValueError):
    """Raised when post-reconciliation arithmetic or membership controls fail."""


@dataclass(frozen=True)
class ReconciledCaseResult:
    reference: str
    reason: str
    is_exception: bool
    has_date_mismatch: bool
    bank_row_count: int
    ledger_row_count: int
    bank_total_cents: int | None
    ledger_total_cents: int | None
    delta_cents: int
    bank_booking_date: date | None
    ledger_booking_date: date | None
    bank_source_ids: tuple[str, ...]
    ledger_source_ids: tuple[str, ...]
    currency: str = "EUR"


@dataclass(frozen=True)
class ReconciliationEngineOutput:
    rule_version: str
    cases: tuple[ReconciledCaseResult, ...]
    bank_unique_rows: int
    ledger_unique_rows: int
    total_cases: int
    matched_cases: int
    exception_cases: int
    bank_total_cents: int
    ledger_total_cents: int
    net_delta_cents: int
    abs_delta_sum_cents: int
    control_passed: bool


def _group_side_dataframe(df: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """Group one side by reference into unique per-reference summaries before merging.

    Uses pure vectorized Pandas grouping for integer cent totals and row counts, plus a
    single linear pass over the sorted reference column for dates and source_id tuples
    (avoiding slow per-group Python callbacks in GroupBy.agg at 10,000+ rows).
    """
    if df.empty:
        return pd.DataFrame(
            {
                "reference": pd.Series(dtype="string"),
                f"{prefix}_row_count": pd.Series(dtype="int64"),
                f"{prefix}_total_cents": pd.Series(dtype="int64"),
                f"{prefix}_min_date": pd.Series(dtype="object"),
                f"{prefix}_max_date": pd.Series(dtype="object"),
                f"{prefix}_source_ids": pd.Series(dtype="object"),
            }
        )

    # Guard explicitly against empty/null join keys before grouping (Pandas merge docs).
    if df["reference"].isna().any() or (df["reference"].str.strip() == "").any():
        raise ReconciliationControlError("Empty or null reference key detected before grouping.")

    ordered = df.sort_values(["reference", "line_number"], kind="mergesort")

    # Fast Cython vectorized aggregation for counts and exact signed 64-bit cent sums.
    numeric_grouped = (
        ordered.groupby("reference", sort=False, as_index=False)
        .agg(
            row_count=("amount_cents", "count"),
            total_cents=("amount_cents", "sum"),
        )
        .rename(
            columns={
                "row_count": f"{prefix}_row_count",
                "total_cents": f"{prefix}_total_cents",
            }
        )
    )

    # Single O(N) pass over already-sorted columns for min/max calendar dates and source_ids.
    refs = ordered["reference"].tolist()
    sids = ordered["source_id"].tolist()
    dates = ordered["booking_date"].tolist()

    min_dates: list[date] = []
    max_dates: list[date] = []
    source_id_groups: list[tuple[str, ...]] = []

    idx = 0
    total_len = len(refs)
    while idx < total_len:
        cur_ref = refs[idx]
        d_min = dates[idx]
        d_max = d_min
        group_sids = [str(sids[idx])]
        idx += 1
        while idx < total_len and refs[idx] == cur_ref:
            d_val = dates[idx]
            if d_val < d_min:
                d_min = d_val
            if d_val > d_max:
                d_max = d_val
            group_sids.append(str(sids[idx]))
            idx += 1
        min_dates.append(d_min)
        max_dates.append(d_max)
        source_id_groups.append(tuple(group_sids))

    numeric_grouped[f"{prefix}_min_date"] = min_dates
    numeric_grouped[f"{prefix}_max_date"] = max_dates
    numeric_grouped[f"{prefix}_source_ids"] = source_id_groups
    return numeric_grouped


def _classify_fw1_case(
    *,
    bank_row_count: int,
    ledger_row_count: int,
    delta_cents: int,
    bank_date: date | None,
    ledger_date: date | None,
) -> tuple[str, bool]:
    """Apply FW-1 decision table top-down (1 -> 6) and return (reason, has_date_mismatch)."""
    # 1. Ambiguous: either side has more than one unique row, even if other side is empty.
    if bank_row_count > 1 or ledger_row_count > 1:
        dates_differ = (
            bank_date is not None and ledger_date is not None and bank_date != ledger_date
        )
        return CaseReason.AMBIGUOUS, dates_differ

    # 2. Missing ledger side
    if ledger_row_count == 0:
        return CaseReason.BANK_ONLY, False

    # 3. Missing bank side
    if bank_row_count == 0:
        return CaseReason.LEDGER_ONLY, False

    # Both sides have exactly 1 unique row from here on.
    dates_differ = bank_date != ledger_date

    # 4. Non-zero delta (amount takes precedence; preserve date mismatch as secondary flag)
    if delta_cents != 0:
        return CaseReason.AMOUNT_MISMATCH, dates_differ

    # 5. Date mismatch with zero-day tolerance
    if dates_differ:
        return CaseReason.DATE_MISMATCH, True

    # 6. Exact 1-to-1 match on date and cent value
    return CaseReason.MATCHED, False


def reconcile_dataframes_fw1(
    bank_df: pd.DataFrame,
    ledger_df: pd.DataFrame,
) -> ReconciliationEngineOutput:
    """Execute FW-1 reconciliation on validated unique bank and ledger DataFrames."""
    bank_groups = _group_side_dataframe(bank_df, "bank")
    ledger_groups = _group_side_dataframe(ledger_df, "ledger")

    # Full outer merge on unique per-reference summaries with explicit 1:1 cardinality validation.
    merged = pd.merge(
        bank_groups,
        ledger_groups,
        on="reference",
        how="outer",
        validate="one_to_one",
        indicator="_merge_origin",
    ).sort_values("reference", kind="mergesort")

    cases: list[ReconciledCaseResult] = []
    for (
        ref_val,
        origin_val,
        b_cnt,
        l_cnt,
        b_tot,
        l_tot,
        b_min,
        b_max,
        l_min,
        l_max,
        b_sids,
        l_sids,
    ) in zip(
        merged["reference"].tolist(),
        merged["_merge_origin"].tolist(),
        merged["bank_row_count"].tolist(),
        merged["ledger_row_count"].tolist(),
        merged["bank_total_cents"].tolist(),
        merged["ledger_total_cents"].tolist(),
        merged["bank_min_date"].tolist(),
        merged["bank_max_date"].tolist(),
        merged["ledger_min_date"].tolist(),
        merged["ledger_max_date"].tolist(),
        merged["bank_source_ids"].tolist(),
        merged["ledger_source_ids"].tolist(),
        strict=True,
    ):
        origin = str(origin_val)
        has_bank = origin in ("left_only", "both")
        has_ledger = origin in ("right_only", "both")

        bank_count = int(b_cnt) if has_bank else 0
        ledger_count = int(l_cnt) if has_ledger else 0
        bank_cents = int(b_tot) if has_bank else None
        ledger_cents = int(l_tot) if has_ledger else None

        # Missing side is treated as 0 ONLY for delta arithmetic; stored as None for display.
        delta_cents = (bank_cents if bank_cents is not None else 0) - (
            ledger_cents if ledger_cents is not None else 0
        )

        bank_date: date | None = (
            b_min if has_bank and isinstance(b_min, date) and b_min == b_max else None
        )
        ledger_date: date | None = (
            l_min if has_ledger and isinstance(l_min, date) and l_min == l_max else None
        )
        bank_ids: tuple[str, ...] = tuple(str(s) for s in b_sids) if has_bank else ()
        ledger_ids: tuple[str, ...] = tuple(str(s) for s in l_sids) if has_ledger else ()

        reason, has_date_mismatch = _classify_fw1_case(
            bank_row_count=bank_count,
            ledger_row_count=ledger_count,
            delta_cents=delta_cents,
            bank_date=bank_date,
            ledger_date=ledger_date,
        )
        cases.append(
            ReconciledCaseResult(
                reference=str(ref_val),
                reason=reason,
                is_exception=(reason != CaseReason.MATCHED),
                has_date_mismatch=has_date_mismatch,
                bank_row_count=bank_count,
                ledger_row_count=ledger_count,
                bank_total_cents=bank_cents,
                ledger_total_cents=ledger_cents,
                delta_cents=delta_cents,
                bank_booking_date=bank_date,
                ledger_booking_date=ledger_date,
                bank_source_ids=bank_ids,
                ledger_source_ids=ledger_ids,
            )
        )

    # Mandatory arithmetic & membership controls (02: "Kontrol wajib").
    expected_bank_total = int(bank_df["amount_cents"].sum()) if not bank_df.empty else 0
    expected_ledger_total = int(ledger_df["amount_cents"].sum()) if not ledger_df.empty else 0
    computed_bank_total = sum(c.bank_total_cents or 0 for c in cases)
    computed_ledger_total = sum(c.ledger_total_cents or 0 for c in cases)
    net_delta = expected_bank_total - expected_ledger_total
    sum_case_deltas = sum(c.delta_cents for c in cases)
    abs_delta_sum = sum(abs(c.delta_cents) for c in cases)

    assigned_bank_ids = [sid for c in cases for sid in c.bank_source_ids]
    assigned_ledger_ids = [sid for c in cases for sid in c.ledger_source_ids]
    input_bank_ids = set(bank_df["source_id"].tolist())
    input_ledger_ids = set(ledger_df["source_id"].tolist())

    if computed_bank_total != expected_bank_total:
        raise ReconciliationControlError("Bank total cent control mismatch.")
    if computed_ledger_total != expected_ledger_total:
        raise ReconciliationControlError("Ledger total cent control mismatch.")
    if sum_case_deltas != net_delta:
        raise ReconciliationControlError("Sum of case deltas does not equal net total delta.")
    if len(assigned_bank_ids) != len(bank_df) or set(assigned_bank_ids) != input_bank_ids:
        raise ReconciliationControlError("Bank row membership control failed (missing/duplicate).")
    if len(assigned_ledger_ids) != len(ledger_df) or set(assigned_ledger_ids) != input_ledger_ids:
        raise ReconciliationControlError(
            "Ledger row membership control failed (missing/duplicate)."
        )

    matched_count = sum(1 for c in cases if not c.is_exception)
    exception_count = len(cases) - matched_count

    return ReconciliationEngineOutput(
        rule_version=RULE_VERSION_FW1,
        cases=tuple(cases),
        bank_unique_rows=len(bank_df),
        ledger_unique_rows=len(ledger_df),
        total_cases=len(cases),
        matched_cases=matched_count,
        exception_cases=exception_count,
        bank_total_cents=expected_bank_total,
        ledger_total_cents=expected_ledger_total,
        net_delta_cents=net_delta,
        abs_delta_sum_cents=abs_delta_sum,
        control_passed=True,
    )
