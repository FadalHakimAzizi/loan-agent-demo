"""Indonesian explanations and number display for the policy results."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

type RuleValues = dict[str, int | str | None]


def format_rupiah(amount: Decimal) -> str:
    return "Rp" + f"{amount:,.0f}".replace(",", ".")


def format_percent_number(percentage: Decimal) -> str:
    rounded = percentage.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{rounded:.2f}"


def format_percent(percentage: Decimal) -> str:
    return format_percent_number(percentage).replace(".", ",") + "%"


def ratio_as_percentage(ratio: Decimal) -> Decimal:
    with localcontext(prec=max(28, len(ratio.as_tuple().digits))):
        return ratio.scaleb(2)


def explain_rule(code: str, result: str, compared: RuleValues, threshold: RuleValues) -> str:
    passed = result == "pass"
    bounds = "dalam batas" if passed else "di luar batas"
    minimum = "mencapai batas minimal" if passed else "di bawah batas minimal"
    maximum = "tidak melebihi" if passed else "melebihi"

    match code:
        case "R1":
            age = compared["age_at_application"]
            final_age = compared["age_at_last_installment"]
            return (
                f"Usia {age} tahun saat pengajuan dan {final_age} tahun saat cicilan terakhir, "
                f"{bounds} {threshold['min_age']}–{threshold['max_age']} tahun."
            )
        case "R2":
            income = format_rupiah(Decimal(str(compared["monthly_income"])))
            limit = format_rupiah(Decimal(str(threshold["min_monthly_income"])))
            return f"Penghasilan bulanan {income} {minimum} {limit}."
        case "R3":
            ratio = compared["debt_service_ratio"]
            limit = format_percent(
                ratio_as_percentage(Decimal(str(threshold["max_debt_service_ratio"])))
            )
            if result == "not_evaluated":
                return "Rasio belum dapat dihitung karena total cicilan berjalan belum tersedia."
            if ratio is None:
                return f"Rasio tidak dapat dihitung dengan penghasilan Rp0. Batas maksimal {limit}."
            actual = format_percent(ratio_as_percentage(Decimal(str(ratio))))
            return f"Rasio cicilan terhadap penghasilan {actual} {maximum} batas {limit}."
        case "R4":
            if result == "not_evaluated":
                return "Aturan belum dievaluasi karena skor kredit belum tersedia."
            return (
                f"Skor kredit {compared['credit_score']} {minimum} {threshold['min_credit_score']}."
            )
        case "R5":
            if result == "not_evaluated":
                return "Aturan belum dievaluasi karena jumlah hari tunggakan belum tersedia."
            return (
                f"Tunggakan berjalan {compared['current_days_overdue']} hari {maximum} "
                f"batas {threshold['max_current_days_overdue']} hari."
            )
        case "R6":
            amount = format_rupiah(Decimal(str(compared["requested_amount"])))
            low = format_rupiah(Decimal(str(threshold["min_amount"])))
            high = format_rupiah(Decimal(str(threshold["max_amount"])))
            return f"Jumlah pinjaman {amount} {bounds} {low}–{high}."
        case "R7":
            return (
                f"Tenor {compared['tenor_months']} bulan {bounds} "
                f"{threshold['min_tenor_months']}–{threshold['max_tenor_months']} bulan."
            )
        case _:
            raise ValueError(f"Unexpected policy rule {code}")
