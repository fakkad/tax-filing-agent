"""Business logic module for Tax Agent."""

from tax_agent.logic.expense_classifier import (
    classify_expense,
    classify_all_expenses,
    apply_meals_limit,
)
from tax_agent.logic.asset_detector import (
    detect_assets,
    calculate_section_179,
    calculate_depreciation,
)
from tax_agent.logic.state_allocator import (
    allocate_state,
    allocate_all_transactions,
    calculate_state_credit,
    split_income_by_state,
)
from tax_agent.logic.llc_liquidation import (
    detect_closed_llc,
    calculate_abandonment_loss,
    calculate_capital_loss,
)
from tax_agent.logic.deduction_optimizer import (
    compare_standard_vs_itemized,
    calculate_standard_deduction,
    calculate_federal_tax,
)

__all__ = [
    "classify_expense",
    "classify_all_expenses",
    "apply_meals_limit",
    "detect_assets",
    "calculate_section_179",
    "calculate_depreciation",
    "allocate_state",
    "allocate_all_transactions",
    "calculate_state_credit",
    "split_income_by_state",
    "detect_closed_llc",
    "calculate_abandonment_loss",
    "calculate_capital_loss",
    "compare_standard_vs_itemized",
    "calculate_standard_deduction",
    "calculate_federal_tax",
]
