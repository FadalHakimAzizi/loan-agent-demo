"""Deterministic installment and debt-service calculations in whole rupiah."""

from decimal import Decimal, localcontext

RATIO_PRECISION = 28


def annuity_installment(principal: Decimal, monthly_rate: Decimal, months: int) -> Decimal:
    """Round the annuity up to whole rupiah, including any positive remainder."""
    if not monthly_rate:
        whole, remainder = divmod(principal, Decimal(months))
        return whole + bool(remainder)

    # Keep the power and numerator exact before dividing. Rounding the quotient first can
    # erase a tiny positive remainder and give an installment one rupiah too low.
    rate_places = max(0, -int(monthly_rate.as_tuple().exponent))
    exact_digits = (rate_places + 1) * (months + 1) + len(principal.as_tuple().digits) + 2
    with localcontext(prec=max(RATIO_PRECISION, exact_digits)):
        growth = (1 + monthly_rate) ** months
        whole, remainder = divmod(principal * monthly_rate * growth, growth - 1)
        return whole + bool(remainder)


def debt_service_ratio(existing: Decimal, installment: Decimal, income: Decimal) -> Decimal:
    with localcontext(prec=RATIO_PRECISION):
        return (existing + installment) / income


def ratio_within_limit(
    existing: Decimal, installment: Decimal, income: Decimal, maximum: Decimal
) -> bool:
    product_digits = len(income.as_tuple().digits) + len(maximum.as_tuple().digits)
    with localcontext(prec=max(RATIO_PRECISION, product_digits)):
        return existing + installment <= maximum * income
