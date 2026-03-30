"""LLC liquidation and loss calculation."""

from decimal import Decimal
from datetime import date
from typing import Optional

from tax_agent.models import LLC, TaxContext
from tax_agent.models.entities import EntityStatus


def detect_closed_llc(ctx: TaxContext) -> list[LLC]:
    """
    Detect dissolved or closed LLCs.

    Args:
        ctx: TaxContext with LLC list

    Returns:
        List of dissolved LLCs
    """
    return [llc for llc in ctx.llcs if llc.is_dissolved]


def mark_llc_dissolved(
    llc: LLC,
    dissolution_date: date,
    final_basis: Optional[Decimal] = None
) -> LLC:
    """
    Mark an LLC as dissolved.

    Args:
        llc: LLC to mark as dissolved
        dissolution_date: Date of dissolution
        final_basis: Final tax basis in the LLC

    Returns:
        Updated LLC object
    """
    llc.status = EntityStatus.DISSOLVED
    llc.dissolution_date = dissolution_date

    if final_basis is not None:
        llc.final_basis = final_basis

    return llc


def calculate_abandonment_loss(llc: LLC) -> Decimal:
    """
    Calculate Section 165 abandonment loss for a dissolved LLC.

    An abandonment loss occurs when an owner permanently gives up
    all rights in an LLC with remaining tax basis.

    Requirements:
    - Must be a bona fide abandonment (permanently give up rights)
    - Must have basis remaining in the interest
    - Loss is ordinary (not capital)

    Args:
        llc: Dissolved LLC

    Returns:
        Abandonment loss amount (ordinary loss)
    """
    if not llc.is_dissolved:
        return Decimal("0")

    # Abandonment loss equals remaining basis
    # This creates an ordinary loss under Section 165
    loss = llc.final_basis

    llc.abandonment_loss = loss

    return loss


def calculate_capital_loss(llc: LLC) -> Decimal:
    """
    Calculate capital loss for a liquidated LLC.

    If the LLC makes a final distribution less than basis,
    the difference is a capital loss.

    Args:
        llc: Dissolved LLC

    Returns:
        Capital loss amount
    """
    if not llc.is_dissolved:
        return Decimal("0")

    # Capital loss = basis - final distribution
    # If no distribution, loss equals basis
    loss = llc.final_basis

    llc.capital_loss = loss

    return loss


def recommend_loss_treatment(llc: LLC) -> dict:
    """
    Recommend optimal loss treatment for a dissolved LLC.

    Compares abandonment loss (ordinary) vs capital loss treatment.

    Args:
        llc: Dissolved LLC

    Returns:
        Dictionary with recommendation and analysis
    """
    if not llc.is_dissolved:
        return {
            "applicable": False,
            "reason": "LLC is not dissolved",
        }

    abandonment_loss = calculate_abandonment_loss(llc)
    capital_loss = calculate_capital_loss(llc)

    recommendation = {
        "applicable": True,
        "llc_name": llc.name,
        "basis": llc.final_basis,
        "abandonment_loss": abandonment_loss,
        "capital_loss": capital_loss,
        "recommendation": None,
        "rationale": None,
        "documentation_needed": [],
    }

    # Ordinary loss (abandonment) is generally better because:
    # 1. Can offset any type of income
    # 2. No $3,000 annual limitation like capital losses
    # 3. Fully deductible in year of abandonment

    if abandonment_loss > 0:
        recommendation["recommendation"] = "ABANDONMENT_LOSS"
        recommendation["rationale"] = (
            "Abandonment loss treatment is typically more beneficial. "
            "It creates an ordinary loss that can offset any income type "
            "without the $3,000 annual capital loss limitation."
        )
        recommendation["documentation_needed"] = [
            "Evidence of intent to abandon (board resolution, written statement)",
            "Proof LLC has no value and no prospect of future value",
            "Documentation of original investment and adjusted basis",
            "State dissolution/cancellation documents",
        ]
    else:
        recommendation["recommendation"] = "NO_LOSS"
        recommendation["rationale"] = "No remaining basis to create a loss."

    return recommendation


def process_all_dissolved_llcs(ctx: TaxContext) -> list[dict]:
    """
    Process all dissolved LLCs and calculate losses.

    Args:
        ctx: TaxContext with LLC list

    Returns:
        List of loss recommendations for each dissolved LLC
    """
    results = []

    dissolved = detect_closed_llc(ctx)

    for llc in dissolved:
        recommendation = recommend_loss_treatment(llc)
        results.append(recommendation)

        # Add manual action for documentation
        if recommendation["applicable"]:
            ctx.add_manual_action(
                f"Document abandonment of {llc.name} LLC - "
                f"potential ${llc.final_basis:,.2f} ordinary loss"
            )

    return results


def calculate_total_llc_losses(ctx: TaxContext) -> dict:
    """
    Calculate total losses from dissolved LLCs.

    Args:
        ctx: TaxContext with processed LLCs

    Returns:
        Dictionary with total losses by type
    """
    dissolved = detect_closed_llc(ctx)

    total_abandonment = Decimal("0")
    total_capital = Decimal("0")

    for llc in dissolved:
        if llc.abandonment_loss:
            total_abandonment += llc.abandonment_loss
        elif llc.capital_loss:
            total_capital += llc.capital_loss

    return {
        "ordinary_losses": total_abandonment,
        "capital_losses": total_capital,
        "total_losses": total_abandonment + total_capital,
        "dissolved_llcs": len(dissolved),
    }


def get_section_165_requirements() -> list[str]:
    """Return documentation requirements for Section 165 abandonment."""
    return [
        "1. The taxpayer must have a tax basis in the LLC interest",
        "2. The abandonment must be a bona fide abandonment of rights",
        "3. There must be an identifiable event of abandonment",
        "4. The taxpayer must not receive any consideration for the interest",
        "5. Documentation of intent to abandon (resolution, letter, etc.)",
        "6. Evidence that the LLC has no value and no prospect of value",
        "7. State filing showing dissolution or cancellation",
    ]
