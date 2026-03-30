"""Deduction optimization and tax calculation."""

from decimal import Decimal
from typing import Optional

from tax_agent.config import (
    STANDARD_DEDUCTION,
    FEDERAL_TAX_BRACKETS_MFJ,
)
from tax_agent.models import TaxContext, Deduction


def calculate_standard_deduction(filing_status: str) -> Decimal:
    """
    Get standard deduction for filing status.

    Args:
        filing_status: IRS filing status code

    Returns:
        Standard deduction amount
    """
    return STANDARD_DEDUCTION.get(filing_status, STANDARD_DEDUCTION["S"])


def calculate_itemized_deductions(ctx: TaxContext) -> Decimal:
    """
    Calculate total itemized deductions.

    Applies limitations where applicable (e.g., SALT cap).

    Args:
        ctx: TaxContext with deductions

    Returns:
        Total itemized deduction amount
    """
    total = Decimal("0")

    # SALT cap ($10,000 for MFJ)
    salt_cap = Decimal("10000")
    salt_total = Decimal("0")

    for deduction in ctx.itemized_deductions:
        category = deduction.category.lower()

        # Track SALT deductions
        if any(kw in category for kw in ["state tax", "local tax", "property tax"]):
            salt_total += deduction.amount
        else:
            total += deduction.deductible_amount

    # Apply SALT cap
    total += min(salt_total, salt_cap)

    return total


def compare_standard_vs_itemized(ctx: TaxContext) -> dict:
    """
    Compare standard vs itemized deductions.

    Recommends the better option based on amounts.

    Args:
        ctx: TaxContext with deduction info

    Returns:
        Dictionary with comparison and recommendation
    """
    standard = calculate_standard_deduction(ctx.filing_status.value)
    itemized = calculate_itemized_deductions(ctx)

    difference = itemized - standard
    use_itemized = itemized > standard

    recommendation = {
        "standard_deduction": standard,
        "itemized_deduction": itemized,
        "difference": abs(difference),
        "recommendation": "ITEMIZE" if use_itemized else "STANDARD",
        "savings": difference if use_itemized else -difference,
        "rationale": None,
    }

    if use_itemized:
        recommendation["rationale"] = (
            f"Itemizing saves ${difference:,.2f} compared to standard deduction"
        )
    else:
        recommendation["rationale"] = (
            f"Standard deduction is ${abs(difference):,.2f} more than itemized"
        )

    # Update context
    ctx.standard_deduction = standard
    ctx.total_itemized_deductions = itemized
    ctx.use_standard_deduction = not use_itemized

    return recommendation


def calculate_federal_tax(
    taxable_income: Decimal,
    filing_status: str = "MFJ"
) -> Decimal:
    """
    Calculate federal income tax.

    Args:
        taxable_income: Taxable income after deductions
        filing_status: IRS filing status

    Returns:
        Federal income tax amount
    """
    # Get brackets for filing status
    # TODO: Add brackets for other filing statuses
    brackets = FEDERAL_TAX_BRACKETS_MFJ

    if taxable_income <= 0:
        return Decimal("0")

    tax = Decimal("0")
    remaining = taxable_income
    prev_limit = Decimal("0")

    for limit, rate in brackets:
        if limit is None:
            # Top bracket
            tax += remaining * rate
            break

        bracket_income = min(remaining, limit - prev_limit)
        if bracket_income <= 0:
            break

        tax += bracket_income * rate
        remaining -= bracket_income
        prev_limit = limit

    return tax


def calculate_self_employment_tax(self_employment_income: Decimal) -> Decimal:
    """
    Calculate self-employment tax.

    SE tax = 15.3% (12.4% Social Security + 2.9% Medicare)
    - Social Security applies to first $168,600 (2025)
    - Medicare applies to all SE income
    - Additional 0.9% Medicare for income over $250,000 (MFJ)

    Args:
        self_employment_income: Net self-employment income

    Returns:
        Self-employment tax amount
    """
    if self_employment_income <= 0:
        return Decimal("0")

    # Calculate net earnings subject to SE tax (92.35% of net SE income)
    se_earnings = self_employment_income * Decimal("0.9235")

    # Social Security portion
    ss_wage_base = Decimal("168600")  # 2025
    ss_income = min(se_earnings, ss_wage_base)
    ss_tax = ss_income * Decimal("0.124")

    # Medicare portion
    medicare_tax = se_earnings * Decimal("0.029")

    # Additional Medicare (0.9% over $250,000 for MFJ)
    additional_medicare_threshold = Decimal("250000")
    if se_earnings > additional_medicare_threshold:
        additional_medicare = (
            (se_earnings - additional_medicare_threshold) * Decimal("0.009")
        )
    else:
        additional_medicare = Decimal("0")

    total_se_tax = ss_tax + medicare_tax + additional_medicare

    return total_se_tax


def calculate_se_deduction(self_employment_tax: Decimal) -> Decimal:
    """
    Calculate deductible portion of SE tax.

    Taxpayers can deduct the employer-equivalent portion (50%) of SE tax.

    Args:
        self_employment_tax: Total SE tax

    Returns:
        Deductible amount
    """
    return self_employment_tax * Decimal("0.5")


def calculate_qbi_deduction(
    qualified_business_income: Decimal,
    taxable_income: Decimal,
    filing_status: str = "MFJ"
) -> Decimal:
    """
    Calculate Qualified Business Income (Section 199A) deduction.

    QBI deduction is generally 20% of QBI, subject to limitations.

    Args:
        qualified_business_income: QBI from pass-through entities
        taxable_income: Total taxable income
        filing_status: Filing status

    Returns:
        QBI deduction amount
    """
    if qualified_business_income <= 0:
        return Decimal("0")

    # Threshold for phase-out (2025 MFJ)
    threshold = Decimal("383900")

    # Basic deduction is 20% of QBI
    qbi_deduction = qualified_business_income * Decimal("0.20")

    # Also limited to 20% of taxable income (before QBI deduction)
    taxable_limit = taxable_income * Decimal("0.20")

    # Take the lesser
    deduction = min(qbi_deduction, taxable_limit)

    # TODO: Add W-2 wage and capital limitations for high income

    return deduction


def optimize_tuition_benefits(
    tuition_paid: Decimal,
    magi: Decimal,
    filing_status: str = "MFJ"
) -> dict:
    """
    Compare tuition credit vs deduction options.

    Options:
    1. American Opportunity Credit (up to $2,500/student)
    2. Lifetime Learning Credit (up to $2,000)
    3. Tuition and Fees Deduction (expired, but may be retroactive)

    Args:
        tuition_paid: Qualified education expenses
        magi: Modified AGI
        filing_status: Filing status

    Returns:
        Dictionary with best option and savings
    """
    result = {
        "tuition_paid": tuition_paid,
        "options": [],
        "recommendation": None,
        "max_benefit": Decimal("0"),
    }

    # American Opportunity Credit
    # $2,500 max (100% of first $2,000 + 25% of next $2,000)
    # Phase out: $160,000-$180,000 MFJ
    aoc_limit = Decimal("4000")
    aoc_amount = min(tuition_paid, aoc_limit)

    if aoc_amount <= Decimal("2000"):
        aoc_credit = aoc_amount
    else:
        aoc_credit = Decimal("2000") + (aoc_amount - Decimal("2000")) * Decimal("0.25")

    # Phase out
    aoc_phase_start = Decimal("160000")
    aoc_phase_end = Decimal("180000")

    if magi > aoc_phase_end:
        aoc_credit = Decimal("0")
    elif magi > aoc_phase_start:
        phase_ratio = (aoc_phase_end - magi) / (aoc_phase_end - aoc_phase_start)
        aoc_credit = aoc_credit * phase_ratio

    result["options"].append({
        "name": "American Opportunity Credit",
        "benefit": aoc_credit,
        "type": "credit",
        "refundable": True,  # 40% refundable
    })

    # Lifetime Learning Credit
    # 20% of up to $10,000 = $2,000 max
    # Phase out: $80,000-$90,000 MFJ (2025)
    llc_limit = Decimal("10000")
    llc_amount = min(tuition_paid, llc_limit)
    llc_credit = llc_amount * Decimal("0.20")

    llc_phase_start = Decimal("80000")
    llc_phase_end = Decimal("90000")

    if magi > llc_phase_end:
        llc_credit = Decimal("0")
    elif magi > llc_phase_start:
        phase_ratio = (llc_phase_end - magi) / (llc_phase_end - llc_phase_start)
        llc_credit = llc_credit * phase_ratio

    result["options"].append({
        "name": "Lifetime Learning Credit",
        "benefit": llc_credit,
        "type": "credit",
        "refundable": False,
    })

    # Find best option
    best = max(result["options"], key=lambda x: x["benefit"])
    result["recommendation"] = best["name"]
    result["max_benefit"] = best["benefit"]

    return result


def full_tax_calculation(ctx: TaxContext) -> dict:
    """
    Perform full federal tax calculation.

    Args:
        ctx: TaxContext with all income and deduction info

    Returns:
        Dictionary with complete tax calculation
    """
    # Calculate totals
    ctx.calculate_totals()

    # Determine deduction
    deduction_analysis = compare_standard_vs_itemized(ctx)

    # Set deduction
    if ctx.use_standard_deduction:
        ctx.total_deductions = ctx.standard_deduction
    else:
        ctx.total_deductions = ctx.total_itemized_deductions

    # Calculate taxable income
    ctx.taxable_income = max(
        Decimal("0"),
        ctx.adjusted_gross_income - ctx.total_deductions
    )

    # Calculate federal tax
    ctx.federal_tax = calculate_federal_tax(
        ctx.taxable_income,
        ctx.filing_status.value
    )

    # Calculate SE tax if applicable
    se_income = ctx.total_business_income + ctx.total_nec_income
    if se_income > 0:
        ctx.self_employment_tax = calculate_self_employment_tax(se_income)
    else:
        ctx.self_employment_tax = Decimal("0")

    # Total tax liability
    ctx.total_tax_liability = ctx.federal_tax + ctx.self_employment_tax

    # Amount owed or refund
    if ctx.total_payments >= ctx.total_tax_liability:
        ctx.refund_amount = ctx.total_payments - ctx.total_tax_liability
        ctx.amount_owed = Decimal("0")
    else:
        ctx.amount_owed = ctx.total_tax_liability - ctx.total_payments
        ctx.refund_amount = Decimal("0")

    return {
        "total_income": ctx.total_income,
        "agi": ctx.adjusted_gross_income,
        "deduction_type": "standard" if ctx.use_standard_deduction else "itemized",
        "deduction_amount": ctx.total_deductions,
        "taxable_income": ctx.taxable_income,
        "federal_tax": ctx.federal_tax,
        "se_tax": ctx.self_employment_tax,
        "total_tax": ctx.total_tax_liability,
        "total_payments": ctx.total_payments,
        "amount_owed": ctx.amount_owed,
        "refund": ctx.refund_amount,
    }
