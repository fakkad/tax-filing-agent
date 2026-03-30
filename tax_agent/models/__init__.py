"""Data models for Tax Agent."""

from tax_agent.models.entities import (
    Person,
    LLC,
    W2Income,
    K1Income,
    Interest1099,
    Dividend1099,
    NEC1099,
)
from tax_agent.models.transactions import (
    Transaction,
    Expense,
    Asset,
    Deduction,
)
from tax_agent.models.tax_context import TaxContext

__all__ = [
    "Person",
    "LLC",
    "W2Income",
    "K1Income",
    "Interest1099",
    "Dividend1099",
    "NEC1099",
    "Transaction",
    "Expense",
    "Asset",
    "Deduction",
    "TaxContext",
]
