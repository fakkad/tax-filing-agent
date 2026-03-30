"""Home office deduction calculator."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from tax_agent.taxpayer_config import HOME_OFFICE


def _get_business_use_ratio(params: dict) -> Decimal:
    """Calculate business use ratio from office and total square footage."""
    if not params or not params.get("office_sqft") or not params.get("total_sqft"):
        return Decimal("0")
    return (
        params["office_sqft"] / params["total_sqft"]
    ).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def calculate_home_office(
    additional_expenses: Optional[list[dict]] = None,
) -> dict:
    """
    Calculate home office deduction using the IRS regular method.

    Reads parameters from taxpayer_config.HOME_OFFICE.
    additional_expenses: list of {"description": str, "amount": Decimal}
        representing utilities, internet, etc. paid during the period.

    Returns a dict with all calculated amounts, or empty dict if
    home office is not configured.
    """
    params = HOME_OFFICE
    if not params:
        return {}

    ratio = _get_business_use_ratio(params)
    if ratio == Decimal("0"):
        return {}

    months = params.get("months", 0)
    monthly_rent = params.get("monthly_rent", Decimal("0"))
    total_rent = monthly_rent * months

    deductible_rent = (total_rent * ratio).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    total_other = Decimal("0")
    deductible_other = Decimal("0")
    expense_lines = []

    if additional_expenses:
        for exp in additional_expenses:
            amt = exp["amount"]
            total_other += amt
            ded = (amt * ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            deductible_other += ded
            expense_lines.append({
                "description": exp["description"],
                "total": amt,
                "deductible": ded,
            })

    total_deductible = deductible_rent + deductible_other

    return {
        "period": params.get("period_label", ""),
        "address": params.get("address", ""),
        "office_sqft": params.get("office_sqft", Decimal("0")),
        "total_sqft": params.get("total_sqft", Decimal("0")),
        "business_use_ratio": ratio,
        "business_use_pct": f"{float(ratio) * 100:.1f}%",
        "months": months,
        "monthly_rent": monthly_rent,
        "total_rent_paid": total_rent,
        "deductible_rent": deductible_rent,
        "other_expenses": expense_lines,
        "total_other_expenses": total_other,
        "deductible_other": deductible_other,
        "total_deductible": total_deductible,
    }
