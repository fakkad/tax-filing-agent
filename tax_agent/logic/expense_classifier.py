"""Expense classification for IRS Schedule C mapping."""

from decimal import Decimal
from typing import Optional

from tax_agent.config import IRS_CATEGORY_MAP, MEALS_DEDUCTION_PERCENTAGE
from tax_agent.models import Transaction, Expense, TaxContext
from tax_agent.models.transactions import ExpenseCategory


def classify_expense(transaction: Transaction) -> Expense:
    """
    Classify a transaction as a Schedule C expense.

    Maps QuickBooks categories to IRS Schedule C line numbers.

    Args:
        transaction: Transaction to classify

    Returns:
        Expense object with IRS categorization
    """
    category = transaction.category.strip()
    irs_line = _find_irs_line(category)

    # Determine if it's a meal expense
    is_meal = _is_meal_expense(category, transaction.description)

    # Create expense
    expense = Expense(
        description=transaction.description,
        amount=abs(transaction.amount),  # Expenses stored as positive
        category=category,
        irs_line=irs_line,
        date=transaction.date,
        entity=transaction.entity,
        state=transaction.state,
        is_meal=is_meal,
        source_file=transaction.source_file,
    )

    # Set IRS category enum
    expense.irs_category = _get_expense_category(irs_line)

    # Flag for review if uncategorized
    if irs_line == "27a" and category:
        expense.needs_review = True
        expense.review_reason = f"Category '{category}' mapped to Other Expenses"

    return expense


def classify_all_expenses(ctx: TaxContext) -> list[Expense]:
    """
    Classify all transactions in context as expenses.

    Args:
        ctx: TaxContext with transactions

    Returns:
        List of classified Expense objects
    """
    expenses = []

    for tx in ctx.transactions:
        # Only process expense transactions (negative amounts in QuickBooks)
        if tx.amount < 0 or _looks_like_expense(tx):
            expense = classify_expense(tx)
            expenses.append(expense)

    return expenses


def _find_irs_line(category: str) -> str:
    """
    Find the IRS Schedule C line for a category.

    Args:
        category: QuickBooks category string

    Returns:
        IRS Schedule C line number (e.g., "8", "17", "27a")
    """
    if not category:
        return "27a"  # Default to Other Expenses

    # Direct match
    if category in IRS_CATEGORY_MAP:
        return IRS_CATEGORY_MAP[category]

    # Case-insensitive search
    category_lower = category.lower()
    for qb_cat, irs_line in IRS_CATEGORY_MAP.items():
        if qb_cat.lower() == category_lower:
            return irs_line

    # Partial match
    for qb_cat, irs_line in IRS_CATEGORY_MAP.items():
        if qb_cat.lower() in category_lower or category_lower in qb_cat.lower():
            return irs_line

    # Keyword matching
    keywords = {
        "advertis": "8",
        "market": "8",
        "car": "9",
        "vehicle": "9",
        "auto": "9",
        "gas": "9",
        "fuel": "9",
        "bank": "10",
        "fee": "10",
        "commission": "10",
        "contractor": "11",
        "1099": "11",
        "subcontract": "11",
        "depreci": "13",
        "insurance": "15",
        "interest": "16a",
        "legal": "17",
        "account": "17",
        "profession": "17",
        "bookkeep": "17",
        "consult": "17",
        "office": "18",
        "supplies": "22",
        "postage": "18",
        "rent": "20b",
        "lease": "20b",
        "repair": "21",
        "mainten": "21",
        "tax": "23",
        "license": "23",
        "travel": "24a",
        "airfare": "24a",
        "hotel": "24a",
        "lodging": "24a",
        "meal": "24b",
        "food": "24b",
        "dining": "24b",
        "restaur": "24b",
        "utilit": "25",
        "electric": "25",
        "phone": "25",
        "internet": "25",
        "wage": "26",
        "payroll": "26",
        "salary": "26",
        "software": "27a",
        "subscript": "27a",
        "cloud": "27a",
        "hosting": "27a",
        "domain": "27a",
        "education": "27a",
        "training": "27a",
        "book": "27a",
        "dues": "27a",
        "member": "27a",
    }

    for keyword, irs_line in keywords.items():
        if keyword in category_lower:
            return irs_line

    return "27a"  # Default to Other Expenses


def _is_meal_expense(category: str, description: str) -> bool:
    """Check if expense is meal-related (subject to 50% limit)."""
    text = f"{category} {description}".lower()

    meal_keywords = [
        "meal", "food", "lunch", "dinner", "breakfast",
        "restaurant", "dining", "catering", "snack",
        "coffee", "cafe", "doordash", "ubereats", "grubhub",
    ]

    # Staff party / company event exceptions (100% deductible)
    exception_keywords = [
        "holiday party", "company party", "team event",
        "staff meeting", "company meeting", "all hands",
    ]

    for exception in exception_keywords:
        if exception in text:
            return False

    for keyword in meal_keywords:
        if keyword in text:
            return True

    return False


def _get_expense_category(irs_line: str) -> ExpenseCategory:
    """Map IRS line to ExpenseCategory enum."""
    line_map = {
        "8": ExpenseCategory.ADVERTISING,
        "9": ExpenseCategory.CAR_TRUCK,
        "10": ExpenseCategory.COMMISSIONS_FEES,
        "11": ExpenseCategory.CONTRACT_LABOR,
        "12": ExpenseCategory.DEPLETION,
        "13": ExpenseCategory.DEPRECIATION,
        "14": ExpenseCategory.EMPLOYEE_BENEFITS,
        "15": ExpenseCategory.INSURANCE,
        "16a": ExpenseCategory.INTEREST_MORTGAGE,
        "16b": ExpenseCategory.INTEREST_OTHER,
        "17": ExpenseCategory.LEGAL_PROFESSIONAL,
        "18": ExpenseCategory.OFFICE,
        "19": ExpenseCategory.PENSION_PROFIT_SHARING,
        "20a": ExpenseCategory.RENT_EQUIPMENT,
        "20b": ExpenseCategory.RENT_OTHER,
        "21": ExpenseCategory.REPAIRS,
        "22": ExpenseCategory.SUPPLIES,
        "23": ExpenseCategory.TAXES_LICENSES,
        "24a": ExpenseCategory.TRAVEL,
        "24b": ExpenseCategory.MEALS,
        "25": ExpenseCategory.UTILITIES,
        "26": ExpenseCategory.WAGES,
        "27a": ExpenseCategory.OTHER,
    }
    return line_map.get(irs_line, ExpenseCategory.OTHER)


def _looks_like_expense(tx: Transaction) -> bool:
    """Heuristic to identify expense transactions."""
    # Expense keywords in description
    expense_keywords = [
        "payment", "purchase", "paid", "expense", "fee",
        "charge", "debit", "withdrawal",
    ]

    desc_lower = tx.description.lower()
    for keyword in expense_keywords:
        if keyword in desc_lower:
            return True

    return False


def apply_meals_limit(expense: Expense) -> Expense:
    """
    Apply the 50% meals deduction limit.

    Args:
        expense: Expense to adjust

    Returns:
        Expense with meal adjustment applied
    """
    if expense.is_meal:
        expense.meal_adjustment = expense.amount * (1 - MEALS_DEDUCTION_PERCENTAGE)

    return expense


def aggregate_by_irs_line(expenses: list[Expense]) -> dict[str, Decimal]:
    """
    Aggregate expenses by IRS Schedule C line.

    Args:
        expenses: List of classified expenses

    Returns:
        Dictionary mapping IRS line to total amount
    """
    totals: dict[str, Decimal] = {}

    for expense in expenses:
        line = expense.irs_line
        amount = expense.deductible_amount

        if line not in totals:
            totals[line] = Decimal("0")
        totals[line] += amount

    return totals


def get_expenses_needing_review(expenses: list[Expense]) -> list[Expense]:
    """Get expenses flagged for manual review."""
    return [e for e in expenses if e.needs_review]
