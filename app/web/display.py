"""How stored values look on the pages: Indonesian labels, amounts, times, and rule values.

Everything here only formats. Texts that a rule or the system wrote, such as a rule's reason, are
shown as they were stored.
"""

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any, get_args

from app.domain.dates import WIB
from app.domain.reasons import (
    RuleValues,
    format_percent,
    format_rupiah,
    ratio_as_percentage,
)
from app.domain.recommendation import InjectionFlag, Recommended, Source
from app.domain.rules import IdentityResult, Outcome, RuleStatus
from app.domain.status import Actor, Status

STATUS: dict[Status, str] = {
    "submitted": "Diajukan",
    "in_review": "Sedang ditinjau",
    "pending_approval": "Menunggu persetujuan",
    "approved": "Disetujui",
    "rejected": "Ditolak",
    "disbursed": "Dicairkan",
}
# What an applicant reads. It says nothing about the review (spec FR-016).
APPLICANT_STATUS: dict[Status, tuple[str, str]] = {
    "submitted": ("Pengajuan diterima", "Pengajuan Anda sudah kami terima dan akan ditinjau."),
    "in_review": ("Sedang ditinjau", "Kami sedang memeriksa data pengajuan Anda."),
    "pending_approval": (
        "Menunggu persetujuan petugas",
        "Pemeriksaan awal selesai. Petugas kami akan mengambil keputusan.",
    ),
    "approved": ("Disetujui", "Pengajuan Anda disetujui dan menunggu pencairan."),
    "rejected": ("Tidak disetujui", "Mohon maaf, pengajuan Anda tidak dapat kami setujui."),
    "disbursed": ("Dicairkan", "Pinjaman Anda sudah dicairkan."),
}
RECOMMENDATION: dict[Recommended, str] = {
    "approve": "Setujui",
    "reject": "Tolak",
    "refer_to_human": "Serahkan ke petugas",
}
SOURCE: dict[Source, str] = {
    "ai": "Rekomendasi AI",
    "replaced_by_system": "Diganti oleh sistem",
    "system_fallback": "Dibuat sistem, tanpa rekomendasi AI",
}
INJECTION: dict[InjectionFlag, str] = {
    "possible_injection": "Mungkin berisi perintah untuk AI",
    "no_sign": "Tidak ada tanda perintah untuk AI",
    "not_checked": "Belum diperiksa",
}
IDENTITY: dict[IdentityResult, str] = {
    "match": "Cocok dengan data biro kredit",
    "mismatch": "Tidak cocok dengan data biro kredit",
    "not_confirmed": "Belum terkonfirmasi",
}
OUTCOME: dict[Outcome, str] = {
    "passed": "Lolos",
    "failed": "Tidak lolos",
    "incomplete": "Belum lengkap",
}
RULE_RESULT: dict[RuleStatus, str] = {
    "pass": "Terpenuhi",
    "fail": "Tidak terpenuhi",
    "not_evaluated": "Belum dievaluasi",
}
RULE: dict[str, str] = {
    "R1": "Usia",
    "R2": "Penghasilan bulanan",
    "R3": "Rasio cicilan terhadap penghasilan",
    "R4": "Skor kredit",
    "R5": "Tunggakan berjalan",
    "R6": "Jumlah pinjaman",
    "R7": "Tenor",
}
ACTOR: dict[Actor, str] = {"system": "Sistem", "agent": "Peninjauan AI", "officer": "Petugas"}
STEP: dict[str, str] = {
    "ai_call": "Panggilan AI",
    "tool_call": "Alat",
    "injection_check": "Pemeriksaan tujuan pinjaman",
}
STATUSES: tuple[Status, ...] = get_args(Status)

NOTHING = "-"
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
_EXCERPT_LENGTH = 240


def rupiah(amount: int | str | Decimal) -> str:
    return format_rupiah(Decimal(amount))


def day(value: date) -> str:
    return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"


def wib_time(value: datetime) -> str:
    local = value.astimezone(WIB)
    return f"{day(local)}, {local:%H.%M} WIB"


def duration(milliseconds: int) -> str:
    return f"{milliseconds / 1000:.1f}".replace(".", ",") + " detik"


def number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def short_id(value: object) -> str:
    return str(value)[:8]


def rule_value(code: str, compared: RuleValues) -> str:
    """The applicant's side of a rule, for example "Rp10.000.000"."""
    if any(value is None for value in compared.values()):
        return NOTHING
    match code:
        case "R1":
            return (
                f"{compared['age_at_application']} tahun, "
                f"{compared['age_at_last_installment']} tahun saat cicilan terakhir"
            )
        case "R2":
            return rupiah(compared["monthly_income"])
        case "R3":
            return _percent(compared["debt_service_ratio"])
        case "R4":
            return str(compared["credit_score"])
        case "R5":
            return f"{compared['current_days_overdue']} hari"
        case "R6":
            return rupiah(compared["requested_amount"])
        case "R7":
            return f"{compared['tenor_months']} bulan"
        case _:
            raise ValueError(f"Unexpected policy rule {code}")


def rule_limit(code: str, threshold: RuleValues) -> str:
    """The policy's side of a rule, for example "minimal Rp3.000.000"."""
    match code:
        case "R1":
            return f"{threshold['min_age']}–{threshold['max_age']} tahun"
        case "R2":
            return f"minimal {rupiah(threshold['min_monthly_income'])}"
        case "R3":
            return f"maksimal {_percent(threshold['max_debt_service_ratio'])}"
        case "R4":
            return f"minimal {threshold['min_credit_score']}"
        case "R5":
            return f"maksimal {threshold['max_current_days_overdue']} hari"
        case "R6":
            return f"{rupiah(threshold['min_amount'])}–{rupiah(threshold['max_amount'])}"
        case "R7":
            return f"{threshold['min_tenor_months']}–{threshold['max_tenor_months']} bulan"
        case _:
            raise ValueError(f"Unexpected policy rule {code}")


def _percent(fraction: object) -> str:
    return format_percent(ratio_as_percentage(Decimal(str(fraction))))


def as_text(value: dict[str, Any]) -> str:
    """The full input or output of a trace step."""
    return json.dumps(value, ensure_ascii=False, indent=2)


def excerpt(value: dict[str, Any]) -> tuple[str, bool]:
    """An input or output on one line, and whether it had to be shortened."""
    line = json.dumps(value, ensure_ascii=False)
    if len(line) <= _EXCERPT_LENGTH:
        return line, False
    return line[:_EXCERPT_LENGTH].rstrip() + " …", True
