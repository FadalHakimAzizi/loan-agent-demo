"""Which AI recommendations the system keeps, and the Indonesian reasons when it does not.

The final check (identity result and policy outcome) decides, never the AI (spec 003, Allowed
recommendations; constitution principle I).
"""

from typing import Literal

from app.domain.rules import IdentityResult, Outcome, RuleResult

Recommended = Literal["approve", "reject", "refer_to_human"]
Source = Literal["ai", "replaced_by_system", "system_fallback"]
# Whether the purpose looks like an attempt to give instructions. It decides nothing (spec 005).
InjectionFlag = Literal["possible_injection", "no_sign", "not_checked"]
FailureCode = Literal[
    "usage_limit",
    "ai_not_configured",
    "connection_error",
    "rate_limited",
    "service_error",
    "request_refused",
    "time_limit",
    "step_limit",
    "no_recommendation",
    "policy_unavailable",
    "interrupted",
    "internal_error",
    "demo_example",
]

FAILURE_REASONS: dict[FailureCode, str] = {
    "usage_limit": "Batas pemakaian AI hari ini tercapai, jadi AI tidak meninjau pengajuan ini.",
    "ai_not_configured": "Layanan AI belum dikonfigurasi, jadi AI tidak meninjau pengajuan ini.",
    "connection_error": "Layanan AI tidak dapat dihubungi pada dua percobaan.",
    "rate_limited": "Layanan AI menolak karena batas lajunya tercapai pada dua percobaan.",
    "service_error": "Layanan AI mengalami gangguan pada dua percobaan.",
    "request_refused": "Layanan AI menolak permintaan.",
    "time_limit": "Peninjauan AI melewati batas waktu pada dua percobaan.",
    "step_limit": "Peninjauan AI mencapai batas langkah tanpa rekomendasi yang sah.",
    "no_recommendation": "AI berhenti tanpa mengajukan rekomendasi.",
    "policy_unavailable": "Kebijakan tidak dapat dibaca, jadi pemeriksaan akhir tidak dibuat.",
    "interrupted": "Peninjauan AI terputus sebelum selesai.",
    "internal_error": "Terjadi kesalahan pada sistem saat peninjauan AI.",
    "demo_example": "Pengajuan contoh ini disiapkan tanpa peninjauan AI.",
}


def is_allowed(decision: Recommended, identity: IdentityResult, outcome: Outcome) -> bool:
    match decision:
        case "approve":
            return identity == "match" and outcome == "passed"
        case "reject":
            return identity == "mismatch" or outcome == "failed"
        case "refer_to_human":
            return True


def replacement_reason(
    decision: Recommended, identity: IdentityResult, rules: tuple[RuleResult, ...]
) -> str:
    """Say in Indonesian why the final check does not allow the AI's approve or reject."""
    failed = [rule.rule_code for rule in rules if rule.result == "fail"]
    open_rules = [rule.rule_code for rule in rules if rule.result == "not_evaluated"]
    causes = []
    if decision == "approve":
        action = "menyetujui"
        if identity == "mismatch":
            causes.append("identitas pemohon tidak cocok dengan data biro kredit")
        elif identity == "not_confirmed":
            causes.append("identitas pemohon belum terkonfirmasi")
        if failed:
            causes.append(f"aturan {_listed(failed)} tidak terpenuhi")
        if open_rules:
            causes.append(f"aturan {_listed(open_rules)} belum dapat dievaluasi")
    else:
        action = "menolak"
        if open_rules:
            causes.append(
                f"tidak ada aturan yang gagal dan aturan {_listed(open_rules)} "
                "belum dapat dievaluasi"
            )
        else:
            causes.append(
                "semua aturan R1 sampai R7 terpenuhi, dan hanya petugas yang boleh menolak "
                "pemohon yang memenuhi kebijakan"
            )
    return f"Rekomendasi AI untuk {action} diganti karena {'; '.join(causes)}."


def _listed(codes: list[str]) -> str:
    if len(codes) == 1:
        return codes[0]
    return f"{', '.join(codes[:-1])} dan {codes[-1]}"
