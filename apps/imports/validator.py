"""Strict DE-1 CSV parsing, vectorized Pandas validation, and cent conversion.

Money values are parsed directly from validated German decimal strings into signed
64-bit integer cents without ever passing through IEEE 754 floating-point values.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np
import pandas as pd

from apps.imports.models import SourceSide

EXPECTED_HEADERS: tuple[str, ...] = (
    "source_id",
    "booking_date",
    "reference",
    "amount",
    "currency",
)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_DATA_ROWS = 10_000
MAX_PERIOD_DAYS = 31
MAX_ERROR_EXAMPLES = 20
MAX_ABS_AMOUNT_CENTS = 9_999_999_999  # 99.999.999,99 EUR

BANK_SOURCE_ID_RE = re.compile(r"^B-[0-9]{3,20}$")
LEDGER_SOURCE_ID_RE = re.compile(r"^H-[0-9]{3,20}$")
DATE_FORMAT_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
REFERENCE_NORM_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,34}$")
AMOUNT_DE_RE = re.compile(r"^(-?)(?:(?:\d{1,3}(?:\.\d{3})+)|\d+),(\d{2})(?: €)?$")

ARCHIVE_PREFIXES: tuple[bytes, ...] = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"\x1f\x8b",
    b"%PDF-",
    b"Rar!",
    b"\x89PNG",
    b"\xff\xd8\xff",
)


@dataclass(frozen=True)
class ValidationErrorItem:
    side: str
    line_number: int | None
    column: str | None
    code: str
    message_de: str
    message_en: str


@dataclass(frozen=True)
class DuplicateRowInfo:
    side: str
    source_id: str
    line_number: int
    kept_line_number: int


@dataclass(frozen=True)
class SideValidationResult:
    side: str
    sha256: str
    input_rows: int
    duplicate_rows: int
    unique_rows: int
    dataframe: pd.DataFrame
    duplicates: tuple[DuplicateRowInfo, ...]
    errors: tuple[ValidationErrorItem, ...]
    error_counts: dict[str, int]

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0


@dataclass(frozen=True)
class PairValidationResult:
    bank: SideValidationResult
    ledger: SideValidationResult
    errors: tuple[ValidationErrorItem, ...]
    error_counts: dict[str, int]

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0 and self.bank.is_valid and self.ledger.is_valid

    @property
    def has_duplicates(self) -> bool:
        return (self.bank.duplicate_rows + self.ledger.duplicate_rows) > 0


def compute_sha256(raw_bytes: bytes) -> str:
    """Compute SHA-256 fingerprint of raw uploaded CSV bytes."""
    return hashlib.sha256(raw_bytes).hexdigest()


def parse_german_amount_to_cents(raw_value: str) -> int | None:
    """Parse strict DE-1 EUR string into signed 64-bit integer cents without floats.

    Valid examples: '1.250,50 €', '1.250,50', '-120,00', '245,50', '0,00'.
    Invalid examples: '80.00', '1,250.50', '12.34,56', '10,5', '10,505', ''.
    """
    match = AMOUNT_DE_RE.match(raw_value)
    if match is None:
        return None
    sign_str = match.group(1)
    cents_part = match.group(2)
    # Remove optional euro suffix and sign, split decimal comma cleanly.
    cleaned = raw_value.removesuffix(" €")
    if sign_str == "-":
        cleaned = cleaned[1:]
    euros_part, _ = cleaned.split(",")
    euros_digits = euros_part.replace(".", "")
    total_abs = int(euros_digits) * 100 + int(cents_part)
    if total_abs > MAX_ABS_AMOUNT_CENTS:
        return None
    return -total_abs if sign_str == "-" else total_abs


def _empty_side_dataframe() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "line_number": pd.Series(dtype="int64"),
            "source_id": pd.Series(dtype="string"),
            "booking_date": pd.Series(dtype="object"),
            "reference": pd.Series(dtype="string"),
            "raw_reference": pd.Series(dtype="string"),
            "raw_amount": pd.Series(dtype="string"),
            "amount_cents": pd.Series(dtype="int64"),
            "currency": pd.Series(dtype="string"),
        }
    )


def _side_label(side: str, lang: str) -> str:
    if side == SourceSide.BANK:
        return "Bank"
    return "Hauptbuch" if lang == "de" else "Ledger"


def _make_amount_hint(raw_value: str, side: str, line_number: int) -> tuple[str, str]:
    """Provide actionable DE/EN hint; explicitly suggests DE comma for dot-decimal values."""
    dot_match = re.match(r"^(-?\d+)\.(\d{2})$", raw_value.strip())
    side_de = _side_label(side, "de")
    side_en = _side_label(side, "en")
    if dot_match is not None:
        suggested = f"{dot_match.group(1)},{dot_match.group(2)}"
        return (
            f"{side_de}, Zeile {line_number}. Bitte {suggested} eingeben.",
            f"{side_en}, row {line_number}. Enter {suggested} in the German CSV format.",
        )
    return (
        f"{side_de}, Zeile {line_number}. Betrag im deutschen Format mit zwei Dezimalstellen "
        "(z. B. 1.250,50) eingeben.",
        f"{side_en}, row {line_number}. Enter amount in German format with two decimals "
        "(e.g. 1.250,50).",
    )


def _decode_and_parse_csv_lines(
    raw_bytes: bytes,
    side: str,
) -> tuple[list[tuple[int, list[str]]], list[ValidationErrorItem]]:
    """Verify byte size, UTF-8 text, header order, blank-line rules, and row count."""
    errors: list[ValidationErrorItem] = []
    side_de = _side_label(side, "de")
    side_en = _side_label(side, "en")

    if len(raw_bytes) == 0:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="EMPTY_FILE",
                message_de=f"{side_de}: Datei ist leer.",
                message_en=f"{side_en}: File is empty.",
            )
        )
        return [], errors

    if len(raw_bytes) > MAX_FILE_BYTES:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="FILE_TOO_LARGE",
                message_de=f"{side_de}: Datei überschreitet das Limit von 5 MiB.",
                message_en=f"{side_en}: File exceeds the 5 MiB limit.",
            )
        )
        return [], errors

    if b"\x00" in raw_bytes or any(raw_bytes.startswith(sig) for sig in ARCHIVE_PREFIXES):
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="BINARY_OR_ARCHIVE_CONTENT",
                message_de=f"{side_de}: Binärdaten oder Archive sind nicht zulässig.",
                message_en=f"{side_en}: Binary data or archive files are not allowed.",
            )
        )
        return [], errors

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="INVALID_ENCODING",
                message_de=f"{side_de}: Datei muss gültiges UTF-8 sein.",
                message_en=f"{side_en}: File must be valid UTF-8.",
            )
        )
        return [], errors

    raw_lines = text.splitlines()
    if not raw_lines:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="EMPTY_FILE",
                message_de=f"{side_de}: Datei enthält keine Zeilen.",
                message_en=f"{side_en}: File contains no lines.",
            )
        )
        return [], errors

    # Trailing blank lines at EOF are permitted; blank lines in the middle are rejected.
    while raw_lines and raw_lines[-1] == "":
        raw_lines.pop()

    if not raw_lines:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="EMPTY_FILE",
                message_de=f"{side_de}: Datei enthält keine Kopfzeile.",
                message_en=f"{side_en}: File contains no header.",
            )
        )
        return [], errors

    # Parse line-by-line to preserve exact physical line numbers and reject mid-file blank lines.
    try:
        header_row = next(csv.reader(io.StringIO(raw_lines[0]), delimiter=";", quotechar='"'))
    except csv.Error:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=1,
                column=None,
                code="MALFORMED_CSV",
                message_de=f"{side_de}, Zeile 1: Kopfzeile ist kein gültiges CSV.",
                message_en=f"{side_en}, row 1: Header is not valid CSV.",
            )
        )
        return [], errors

    if tuple(header_row) != EXPECTED_HEADERS:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=1,
                column=None,
                code="INVALID_HEADER",
                message_de=(
                    f"{side_de}, Zeile 1: Erwartete Spalten exakt "
                    "source_id;booking_date;reference;amount;currency."
                ),
                message_en=(
                    f"{side_en}, row 1: Expected exact columns "
                    "source_id;booking_date;reference;amount;currency."
                ),
            )
        )
        return [], errors

    data_lines = raw_lines[1:]
    if not data_lines:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="NO_DATA_ROWS",
                message_de=f"{side_de}: Datei enthält keine Transaktionszeilen.",
                message_en=f"{side_en}: File contains no transaction rows.",
            )
        )
        return [], errors

    if len(data_lines) > MAX_DATA_ROWS:
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=None,
                column=None,
                code="TOO_MANY_ROWS",
                message_de=f"{side_de}: Maximal {MAX_DATA_ROWS} Datenzeilen zulässig.",
                message_en=f"{side_en}: Maximum {MAX_DATA_ROWS} data rows allowed.",
            )
        )
        return [], errors

    parsed_rows: list[tuple[int, list[str]]] = []
    for idx, line in enumerate(data_lines, start=2):
        if line.strip() == "":
            errors.append(
                ValidationErrorItem(
                    side=side,
                    line_number=idx,
                    column=None,
                    code="BLANK_LINE",
                    message_de=f"{side_de}, Zeile {idx}: Leerzeile innerhalb der Datei unzulässig.",
                    message_en=f"{side_en}, row {idx}: Blank line inside file is not allowed.",
                )
            )
            continue
        try:
            fields = next(csv.reader(io.StringIO(line), delimiter=";", quotechar='"'))
        except csv.Error:
            errors.append(
                ValidationErrorItem(
                    side=side,
                    line_number=idx,
                    column=None,
                    code="MALFORMED_CSV",
                    message_de=f"{side_de}, Zeile {idx}: Ungültige CSV-Syntax.",
                    message_en=f"{side_en}, row {idx}: Malformed CSV syntax.",
                )
            )
            continue

        if len(fields) != len(EXPECTED_HEADERS):
            errors.append(
                ValidationErrorItem(
                    side=side,
                    line_number=idx,
                    column=None,
                    code="COLUMN_COUNT_MISMATCH",
                    message_de=(
                        f"{side_de}, Zeile {idx}: Erwartet 5 Spalten, gefunden {len(fields)}."
                    ),
                    message_en=f"{side_en}, row {idx}: Expected 5 columns, found {len(fields)}.",
                )
            )
            continue
        parsed_rows.append((idx, fields))

    return parsed_rows, errors


def _parse_calendar_date(raw_value: str) -> date | None:
    if DATE_FORMAT_RE.match(raw_value) is None:
        return None
    try:
        return datetime.strptime(raw_value, "%d.%m.%Y").date()
    except ValueError:
        return None


def validate_side_csv(
    raw_bytes: bytes,
    *,
    side: str,
    period_start: date,
    period_end: date,
) -> SideValidationResult:
    """Validate one CSV side against DE-1 and return typed Pandas DataFrame + diagnostics."""
    sha = compute_sha256(raw_bytes)
    parsed_rows, structural_errors = _decode_and_parse_csv_lines(raw_bytes, side)
    if structural_errors or not parsed_rows:
        counts = dict(Counter(err.code for err in structural_errors))
        return SideValidationResult(
            side=side,
            sha256=sha,
            input_rows=len(parsed_rows),
            duplicate_rows=0,
            unique_rows=0,
            dataframe=_empty_side_dataframe(),
            duplicates=(),
            errors=tuple(structural_errors),
            error_counts=counts,
        )

    # Read all fields strictly as strings first (02: "Baca sebagai string terlebih dahulu").
    raw_df = pd.DataFrame(
        {
            "line_number": np.array([row[0] for row in parsed_rows], dtype=np.int64),
            "source_id": pd.Series([row[1][0] for row in parsed_rows], dtype="string"),
            "booking_date_raw": pd.Series([row[1][1] for row in parsed_rows], dtype="string"),
            "reference_raw": pd.Series([row[1][2] for row in parsed_rows], dtype="string"),
            "amount_raw": pd.Series([row[1][3] for row in parsed_rows], dtype="string"),
            "currency_raw": pd.Series([row[1][4] for row in parsed_rows], dtype="string"),
        }
    )

    side_de = _side_label(side, "de")
    side_en = _side_label(side, "en")
    errors: list[ValidationErrorItem] = []

    # 1. Vectorized source_id validation
    src_pattern = BANK_SOURCE_ID_RE if side == SourceSide.BANK else LEDGER_SOURCE_ID_RE
    src_valid = raw_df["source_id"].str.match(src_pattern.pattern, na=False)
    expected_prefix = "B-" if side == SourceSide.BANK else "H-"
    for ln in raw_df.loc[~src_valid, "line_number"].tolist():
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=int(ln),
                column="source_id",
                code="INVALID_SOURCE_ID",
                message_de=(
                    f"{side_de}, Zeile {int(ln)}: source_id muss mit {expected_prefix} und "
                    "3–20 Ziffern beginnen."
                ),
                message_en=(
                    f"{side_en}, row {int(ln)}: source_id must start with {expected_prefix} "
                    "followed by 3–20 digits."
                ),
            )
        )

    # 2. Calendar date parsing and period bounds (no timezone conversion)
    parsed_dates = [_parse_calendar_date(str(v)) for v in raw_df["booking_date_raw"].tolist()]
    for ln, parsed_dt, raw_dt in zip(
        raw_df["line_number"].tolist(),
        parsed_dates,
        raw_df["booking_date_raw"].tolist(),
        strict=True,
    ):
        if parsed_dt is None:
            errors.append(
                ValidationErrorItem(
                    side=side,
                    line_number=int(ln),
                    column="booking_date",
                    code="INVALID_DATE",
                    message_de=(
                        f"{side_de}, Zeile {int(ln)}: Ungültiges Kalenderdatum '{raw_dt}' "
                        "(Format DD.MM.YYYY)."
                    ),
                    message_en=(
                        f"{side_en}, row {int(ln)}: Invalid calendar date '{raw_dt}' "
                        "(format DD.MM.YYYY)."
                    ),
                )
            )
        elif parsed_dt < period_start or parsed_dt > period_end:
            errors.append(
                ValidationErrorItem(
                    side=side,
                    line_number=int(ln),
                    column="booking_date",
                    code="DATE_OUT_OF_PERIOD",
                    message_de=(
                        f"{side_de}, Zeile {int(ln)}: Datum {raw_dt} liegt außerhalb des "
                        f"Zeitraums {period_start:%d.%m.%Y}–{period_end:%d.%m.%Y}."
                    ),
                    message_en=(
                        f"{side_en}, row {int(ln)}: Date {raw_dt} is outside period "
                        f"{period_start:%Y-%m-%d}–{period_end:%Y-%m-%d}."
                    ),
                )
            )

    # 3. Vectorized reference normalization & validation
    ref_norm = raw_df["reference_raw"].str.strip().str.upper()
    ref_empty = ref_norm == ""
    ref_forbidden = ref_norm == "NOTPROVIDED"
    ref_pattern_ok = ref_norm.str.match(REFERENCE_NORM_RE.pattern, na=False)

    for ln in raw_df.loc[ref_empty, "line_number"].tolist():
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=int(ln),
                column="reference",
                code="MISSING_REFERENCE",
                message_de=f"{side_de}, Zeile {int(ln)}: Referenz darf nicht leer sein.",
                message_en=f"{side_en}, row {int(ln)}: Reference must not be empty.",
            )
        )
    for ln in raw_df.loc[ref_forbidden, "line_number"].tolist():
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=int(ln),
                column="reference",
                code="FORBIDDEN_REFERENCE",
                message_de=(
                    f"{side_de}, Zeile {int(ln)}: Generische Referenz 'NOTPROVIDED' "
                    "ist nicht zulässig."
                ),
                message_en=(
                    f"{side_en}, row {int(ln)}: Generic reference 'NOTPROVIDED' is not allowed."
                ),
            )
        )
    ref_bad_format = (~ref_empty) & (~ref_forbidden) & (~ref_pattern_ok)
    for ln in raw_df.loc[ref_bad_format, "line_number"].tolist():
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=int(ln),
                column="reference",
                code="INVALID_REFERENCE",
                message_de=(
                    f"{side_de}, Zeile {int(ln)}: Referenz muss 1–35 ASCII-Zeichen "
                    "(A–Z, 0–9, -) enthalten."
                ),
                message_en=(
                    f"{side_en}, row {int(ln)}: Reference must be 1–35 ASCII characters "
                    "(A–Z, 0–9, -)."
                ),
            )
        )

    # 4. Exact cent parsing (zero float usage)
    parsed_cents = [parse_german_amount_to_cents(str(v)) for v in raw_df["amount_raw"].tolist()]
    for ln, cents_val, raw_amt in zip(
        raw_df["line_number"].tolist(),
        parsed_cents,
        raw_df["amount_raw"].tolist(),
        strict=True,
    ):
        if cents_val is None:
            msg_de, msg_en = _make_amount_hint(str(raw_amt), side, int(ln))
            errors.append(
                ValidationErrorItem(
                    side=side,
                    line_number=int(ln),
                    column="amount",
                    code="INVALID_AMOUNT",
                    message_de=msg_de,
                    message_en=msg_en,
                )
            )

    # 5. Vectorized currency validation (EUR only)
    currency_norm = raw_df["currency_raw"].str.strip()
    currency_ok = currency_norm == "EUR"
    for ln, raw_cur in zip(
        raw_df.loc[~currency_ok, "line_number"].tolist(),
        raw_df.loc[~currency_ok, "currency_raw"].tolist(),
        strict=True,
    ):
        errors.append(
            ValidationErrorItem(
                side=side,
                line_number=int(ln),
                column="currency",
                code="INVALID_CURRENCY",
                message_de=(
                    f"{side_de}, Zeile {int(ln)}: Währung '{raw_cur}' nicht unterstützt. "
                    "Nur EUR zulässig."
                ),
                message_en=(
                    f"{side_en}, row {int(ln)}: Currency '{raw_cur}' not supported. Only EUR."
                ),
            )
        )

    # 6. Duplicate vs conflict check per source_id (even when other rows have errors, report all)
    duplicates: list[DuplicateRowInfo] = []
    kept_indices: list[int] = []
    seen_by_source_id: dict[str, tuple[int, tuple[object, ...]]] = {}
    line_numbers: list[int] = [int(v) for v in raw_df["line_number"].tolist()]
    source_ids: list[str] = [str(v) for v in raw_df["source_id"].tolist()]
    raw_references: list[str] = [str(v) for v in raw_df["reference_raw"].tolist()]
    raw_amounts: list[str] = [str(v) for v in raw_df["amount_raw"].tolist()]
    norm_references: list[str] = [str(v) for v in ref_norm.tolist()]
    norm_currencies: list[str] = [str(v) for v in currency_norm.tolist()]
    src_valid_flags: list[bool] = [bool(v) for v in src_valid.tolist()]

    for pos in range(len(raw_df)):
        src_id = source_ids[pos]
        ln = line_numbers[pos]
        signature = (
            parsed_dates[pos],
            norm_references[pos],
            parsed_cents[pos],
            norm_currencies[pos],
        )
        if not src_valid_flags[pos]:
            continue
        if src_id not in seen_by_source_id:
            seen_by_source_id[src_id] = (ln, signature)
            kept_indices.append(pos)
        else:
            first_line, first_sig = seen_by_source_id[src_id]
            if signature == first_sig:
                duplicates.append(
                    DuplicateRowInfo(
                        side=side,
                        source_id=src_id,
                        line_number=ln,
                        kept_line_number=first_line,
                    )
                )
            else:
                errors.append(
                    ValidationErrorItem(
                        side=side,
                        line_number=ln,
                        column="source_id",
                        code="SOURCE_ID_CONFLICT",
                        message_de=(
                            f"{side_de}, Zeile {ln}: source_id '{src_id}' widerspricht "
                            f"Zeile {first_line} mit abweichendem Inhalt."
                        ),
                        message_en=(
                            f"{side_en}, row {ln}: source_id '{src_id}' conflicts with "
                            f"row {first_line} due to differing content."
                        ),
                    )
                )

    errors.sort(key=lambda item: (item.line_number or 0, item.code))
    error_counts = dict(Counter(err.code for err in errors))

    if errors:
        return SideValidationResult(
            side=side,
            sha256=sha,
            input_rows=len(raw_df),
            duplicate_rows=len(duplicates),
            unique_rows=0,
            dataframe=_empty_side_dataframe(),
            duplicates=tuple(duplicates),
            errors=tuple(errors),
            error_counts=error_counts,
        )

    # Build clean typed DataFrame of unique rows only.
    clean_cents: list[int] = []
    for i in kept_indices:
        cents_item = parsed_cents[i]
        if cents_item is None:
            raise ValueError("Validated row missing parsed integer cents.")
        clean_cents.append(cents_item)

    clean_df = pd.DataFrame(
        {
            "line_number": np.array([line_numbers[i] for i in kept_indices], dtype=np.int64),
            "source_id": pd.Series([source_ids[i] for i in kept_indices], dtype="string"),
            "booking_date": pd.Series([parsed_dates[i] for i in kept_indices], dtype="object"),
            "reference": pd.Series([norm_references[i] for i in kept_indices], dtype="string"),
            "raw_reference": pd.Series([raw_references[i] for i in kept_indices], dtype="string"),
            "raw_amount": pd.Series([raw_amounts[i] for i in kept_indices], dtype="string"),
            "amount_cents": np.array(clean_cents, dtype=np.int64),
            "currency": pd.Series([norm_currencies[i] for i in kept_indices], dtype="string"),
        }
    )

    return SideValidationResult(
        side=side,
        sha256=sha,
        input_rows=len(raw_df),
        duplicate_rows=len(duplicates),
        unique_rows=len(clean_df),
        dataframe=clean_df,
        duplicates=tuple(duplicates),
        errors=(),
        error_counts={},
    )


def validate_import_pair(
    *,
    bank_bytes: bytes,
    ledger_bytes: bytes,
    period_start: date,
    period_end: date,
) -> PairValidationResult:
    """Validate period bounds and both CSV files together; reject whole pair on any error."""
    pair_errors: list[ValidationErrorItem] = []

    if period_start > period_end:
        pair_errors.append(
            ValidationErrorItem(
                side="PAIR",
                line_number=None,
                column="period",
                code="INVALID_PERIOD_ORDER",
                message_de="Startdatum darf nicht nach dem Enddatum liegen.",
                message_en="Start date must not be after end date.",
            )
        )
    elif (period_end - period_start).days + 1 > MAX_PERIOD_DAYS:
        pair_errors.append(
            ValidationErrorItem(
                side="PAIR",
                line_number=None,
                column="period",
                code="PERIOD_TOO_LONG",
                message_de=f"Zeitraum darf maximal {MAX_PERIOD_DAYS} Tage umfassen.",
                message_en=f"Period must not exceed {MAX_PERIOD_DAYS} days.",
            )
        )

    bank_res = validate_side_csv(
        bank_bytes,
        side=SourceSide.BANK,
        period_start=period_start,
        period_end=period_end,
    )
    ledger_res = validate_side_csv(
        ledger_bytes,
        side=SourceSide.LEDGER,
        period_start=period_start,
        period_end=period_end,
    )

    all_errors = tuple(pair_errors + list(bank_res.errors) + list(ledger_res.errors))
    all_counts = dict(Counter(err.code for err in all_errors))

    return PairValidationResult(
        bank=bank_res,
        ledger=ledger_res,
        errors=all_errors,
        error_counts=all_counts,
    )
