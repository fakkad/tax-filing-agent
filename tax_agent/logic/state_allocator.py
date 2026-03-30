"""Multi-state income and expense allocation."""

from decimal import Decimal
from datetime import date
from typing import Optional

from tax_agent.config import (
    CA_TAX_BRACKETS_MFJ,
    VA_TAX_BRACKETS,
)
from tax_agent.models import Transaction, TaxContext, W2Income


def allocate_state(
    transaction: Transaction,
    move_date: Optional[date] = None,
    default_state: str = "CA"
) -> str:
    """
    Allocate a transaction to a state based on date.

    Args:
        transaction: Transaction to allocate
        move_date: Date of move from VA to CA
        default_state: Default state if no move date

    Returns:
        State code ("VA" or "CA")
    """
    if not move_date or not transaction.date:
        return default_state

    if transaction.date < move_date:
        return "VA"
    else:
        return "CA"


def allocate_all_transactions(
    ctx: TaxContext,
    move_date: Optional[date] = None
) -> None:
    """
    Allocate all transactions to states.

    Updates each transaction's state field in place.

    Args:
        ctx: TaxContext with transactions
        move_date: Date of state move (uses ctx.move_date if not provided)
    """
    move = move_date or ctx.move_date

    for tx in ctx.transactions:
        tx.state = allocate_state(tx, move, ctx.primary_state)

    # Calculate state totals
    ctx.va_income = Decimal("0")
    ctx.ca_income = Decimal("0")
    ctx.va_expenses = Decimal("0")
    ctx.ca_expenses = Decimal("0")

    for tx in ctx.transactions:
        if tx.amount > 0:  # Income
            if tx.state == "VA":
                ctx.va_income += tx.amount
            else:
                ctx.ca_income += tx.amount
        else:  # Expense
            if tx.state == "VA":
                ctx.va_expenses += abs(tx.amount)
            else:
                ctx.ca_expenses += abs(tx.amount)


def split_income_by_state(
    income: Decimal,
    move_date: date,
    year_start: date = None,
    year_end: date = None
) -> dict[str, Decimal]:
    """
    Split income by state based on days of residency.

    Args:
        income: Total income to split
        move_date: Date of move from VA to CA
        year_start: Start of tax year (default Jan 1)
        year_end: End of tax year (default Dec 31)

    Returns:
        Dictionary with state allocations
    """
    if year_start is None:
        year_start = date(move_date.year, 1, 1)
    if year_end is None:
        year_end = date(move_date.year, 12, 31)

    total_days = (year_end - year_start).days + 1
    va_days = (move_date - year_start).days
    ca_days = total_days - va_days

    va_ratio = Decimal(str(va_days)) / Decimal(str(total_days))
    ca_ratio = Decimal(str(ca_days)) / Decimal(str(total_days))

    return {
        "VA": income * va_ratio,
        "CA": income * ca_ratio,
        "va_days": va_days,
        "ca_days": ca_days,
        "va_ratio": va_ratio,
        "ca_ratio": ca_ratio,
    }


def split_w2_by_state(
    w2: W2Income,
    move_date: date
) -> dict[str, Decimal]:
    """
    Split W-2 income by state.

    If W-2 has state-specific info, use it. Otherwise prorate.

    Args:
        w2: W2Income to split
        move_date: Date of state move

    Returns:
        Dictionary with state allocations
    """
    # If W-2 already has state-specific wages, use those
    if w2.state and w2.state_wages > 0:
        if w2.state == "VA":
            return {
                "VA": w2.state_wages,
                "CA": w2.wages - w2.state_wages,
            }
        elif w2.state == "CA":
            return {
                "VA": w2.wages - w2.state_wages,
                "CA": w2.state_wages,
            }

    # Otherwise prorate by days
    return split_income_by_state(w2.wages, move_date)


def calculate_state_tax(
    taxable_income: Decimal,
    state: str,
    filing_status: str = "MFJ"
) -> Decimal:
    """
    Calculate state income tax.

    Args:
        taxable_income: State taxable income
        state: State code ("CA" or "VA")
        filing_status: Filing status

    Returns:
        Calculated state tax
    """
    if state == "CA":
        return _calculate_ca_tax(taxable_income, filing_status)
    elif state == "VA":
        return _calculate_va_tax(taxable_income)
    else:
        return Decimal("0")


def _calculate_ca_tax(income: Decimal, filing_status: str = "MFJ") -> Decimal:
    """Calculate California state tax using brackets."""
    brackets = CA_TAX_BRACKETS_MFJ  # TODO: Add other filing statuses

    tax = Decimal("0")
    remaining = income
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


def _calculate_va_tax(income: Decimal) -> Decimal:
    """Calculate Virginia state tax using brackets."""
    brackets = VA_TAX_BRACKETS

    tax = Decimal("0")
    remaining = income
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


def calculate_state_credit(
    primary_state: str,
    secondary_state: str,
    primary_tax: Decimal,
    secondary_tax: Decimal,
    income_in_secondary: Decimal,
    total_income: Decimal
) -> Decimal:
    """
    Calculate credit for taxes paid to another state.

    Most states allow a credit for taxes paid to other states
    on income earned in those states.

    Args:
        primary_state: State of residence at year end
        secondary_state: Other state
        primary_tax: Tax calculated for primary state
        secondary_tax: Tax paid to secondary state
        income_in_secondary: Income earned in secondary state
        total_income: Total income

    Returns:
        Credit amount
    """
    if total_income == 0:
        return Decimal("0")

    # Calculate proportion of income from secondary state
    income_ratio = income_in_secondary / total_income

    # Calculate tax on secondary state income (prorated primary tax)
    tax_on_secondary_income = primary_tax * income_ratio

    # Credit is lesser of: taxes paid to other state, or
    # primary state tax on that income
    credit = min(secondary_tax, tax_on_secondary_income)

    return credit


def calculate_multistate_taxes(ctx: TaxContext) -> dict:
    """
    Calculate taxes for multi-state filer.

    Args:
        ctx: TaxContext with state-allocated income

    Returns:
        Dictionary with state tax calculations
    """
    # Calculate state-specific taxable income
    va_income = ctx.va_income
    ca_income = ctx.ca_income

    # Calculate taxes for each state
    va_tax = calculate_state_tax(va_income, "VA")
    ca_tax = calculate_state_tax(ca_income, "CA")

    # Determine primary state (where you lived at year end)
    primary = ctx.primary_state
    secondary = ctx.secondary_state

    # Calculate credit
    if primary == "CA":
        # CA resident, credit for VA taxes paid
        credit = calculate_state_credit(
            "CA", "VA",
            ca_tax, va_tax,
            va_income, ctx.total_income
        )
        ca_tax_after_credit = ca_tax - credit
        result = {
            "primary_state": "CA",
            "ca_income": ca_income,
            "ca_tax_before_credit": ca_tax,
            "va_credit": credit,
            "ca_tax_after_credit": ca_tax_after_credit,
            "va_income": va_income,
            "va_tax": va_tax,
            "total_state_tax": ca_tax_after_credit + va_tax,
        }
    else:
        # VA resident, credit for CA taxes paid
        credit = calculate_state_credit(
            "VA", "CA",
            va_tax, ca_tax,
            ca_income, ctx.total_income
        )
        va_tax_after_credit = va_tax - credit
        result = {
            "primary_state": "VA",
            "va_income": va_income,
            "va_tax_before_credit": va_tax,
            "ca_credit": credit,
            "va_tax_after_credit": va_tax_after_credit,
            "ca_income": ca_income,
            "ca_tax": ca_tax,
            "total_state_tax": va_tax_after_credit + ca_tax,
        }

    # Store in context
    ctx.state_taxes["VA"] = va_tax if primary == "CA" else va_tax - credit
    ctx.state_taxes["CA"] = ca_tax if primary == "VA" else ca_tax - credit

    return result
