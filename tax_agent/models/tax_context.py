"""Central TaxContext dataclass that holds all tax data."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from tax_agent.models.entities import (
    Person,
    LLC,
    W2Income,
    K1Income,
    Interest1099,
    Dividend1099,
    NEC1099,
    Broker1099,
    FilingStatus,
)
from tax_agent.models.transactions import (
    Transaction,
    Expense,
    Asset,
    Deduction,
    CapitalGain,
    ScheduleCTotals,
)


@dataclass
class TaxContext:
    """Central data structure holding all tax-related information."""

    # Tax year and filing info
    tax_year: int = 2025
    filing_status: FilingStatus = FilingStatus.MARRIED_FILING_JOINTLY

    # Taxpayer info
    taxpayer: Optional[Person] = None
    spouse: Optional[Person] = None

    # Address info
    address_street: str = ""
    address_city: str = ""
    address_state: str = ""
    address_zip: str = ""

    # Business entities
    llcs: list[LLC] = field(default_factory=list)

    # W-2 Income
    w2_income: list[W2Income] = field(default_factory=list)

    # K-1 Income
    k1_income: list[K1Income] = field(default_factory=list)

    # 1099 Income
    interest_1099s: list[Interest1099] = field(default_factory=list)
    dividend_1099s: list[Dividend1099] = field(default_factory=list)
    nec_1099s: list[NEC1099] = field(default_factory=list)
    broker_1099s: list[Broker1099] = field(default_factory=list)

    # Transactions and expenses
    transactions: list[Transaction] = field(default_factory=list)
    business_expenses: list[Expense] = field(default_factory=list)
    assets: list[Asset] = field(default_factory=list)

    # Capital gains
    capital_gains: list[CapitalGain] = field(default_factory=list)

    # Deductions
    itemized_deductions: list[Deduction] = field(default_factory=list)
    use_standard_deduction: bool = True

    # Multi-state info
    move_date: Optional[date] = None  # VA -> CA transition date
    primary_state: str = "CA"
    secondary_state: str = "VA"

    # State-allocated amounts (computed)
    va_income: Decimal = Decimal("0")
    ca_income: Decimal = Decimal("0")
    va_expenses: Decimal = Decimal("0")
    ca_expenses: Decimal = Decimal("0")

    # Schedule C totals by entity
    schedule_c_totals: dict[str, ScheduleCTotals] = field(default_factory=dict)

    # Computed income totals
    total_w2_wages: Decimal = Decimal("0")
    total_k1_income: Decimal = Decimal("0")
    total_interest_income: Decimal = Decimal("0")
    total_dividend_income: Decimal = Decimal("0")
    total_qualified_dividends: Decimal = Decimal("0")
    total_business_income: Decimal = Decimal("0")
    total_capital_gains: Decimal = Decimal("0")
    total_nec_income: Decimal = Decimal("0")

    # Gross income
    total_income: Decimal = Decimal("0")
    adjustments_to_income: Decimal = Decimal("0")
    adjusted_gross_income: Decimal = Decimal("0")

    # Deductions
    standard_deduction: Decimal = Decimal("0")
    total_itemized_deductions: Decimal = Decimal("0")
    total_deductions: Decimal = Decimal("0")

    # Taxable income and tax
    taxable_income: Decimal = Decimal("0")
    federal_tax: Decimal = Decimal("0")
    self_employment_tax: Decimal = Decimal("0")

    # State taxes
    state_taxes: dict[str, Decimal] = field(default_factory=dict)

    # Withholdings and credits
    federal_tax_withheld: Decimal = Decimal("0")
    state_tax_withheld: dict[str, Decimal] = field(default_factory=dict)
    estimated_tax_payments: Decimal = Decimal("0")
    total_credits: Decimal = Decimal("0")

    # Final amounts
    total_tax_liability: Decimal = Decimal("0")
    total_payments: Decimal = Decimal("0")
    amount_owed: Decimal = Decimal("0")
    refund_amount: Decimal = Decimal("0")

    # Metadata
    processed_files: list[str] = field(default_factory=list)
    data_quality_issues: list[str] = field(default_factory=list)
    manual_actions_required: list[str] = field(default_factory=list)

    def calculate_totals(self):
        """Calculate all derived totals from source data."""
        # W-2 totals
        self.total_w2_wages = sum(
            (w2.wages for w2 in self.w2_income), Decimal("0")
        )
        self.federal_tax_withheld = sum(
            (w2.federal_tax_withheld for w2 in self.w2_income), Decimal("0")
        )

        # K-1 totals
        self.total_k1_income = sum(
            (k1.total_income for k1 in self.k1_income), Decimal("0")
        )

        # Interest income
        self.total_interest_income = sum(
            (i.interest_income for i in self.interest_1099s), Decimal("0")
        )

        # Dividend income
        self.total_dividend_income = sum(
            (d.total_ordinary_dividends for d in self.dividend_1099s), Decimal("0")
        )
        self.total_qualified_dividends = sum(
            (d.qualified_dividends for d in self.dividend_1099s), Decimal("0")
        )

        # 1099-NEC income
        self.total_nec_income = sum(
            (n.nonemployee_compensation for n in self.nec_1099s), Decimal("0")
        )

        # Capital gains
        self.total_capital_gains = sum(
            (cg.gain_loss for cg in self.capital_gains), Decimal("0")
        )

        # Business income from Schedule C
        self.total_business_income = sum(
            (sc.net_profit_loss for sc in self.schedule_c_totals.values()),
            Decimal("0"),
        )

        # Total income
        self.total_income = (
            self.total_w2_wages
            + self.total_k1_income
            + self.total_interest_income
            + self.total_dividend_income
            + self.total_nec_income
            + self.total_business_income
            + self.total_capital_gains
        )

        # AGI
        self.adjusted_gross_income = self.total_income - self.adjustments_to_income

        # Determine deduction
        if self.use_standard_deduction:
            self.total_deductions = self.standard_deduction
        else:
            self.total_itemized_deductions = sum(
                (d.deductible_amount for d in self.itemized_deductions),
                Decimal("0"),
            )
            self.total_deductions = self.total_itemized_deductions

        # Taxable income
        self.taxable_income = max(
            Decimal("0"), self.adjusted_gross_income - self.total_deductions
        )

        # Total payments
        self.total_payments = (
            self.federal_tax_withheld
            + self.estimated_tax_payments
            + self.total_credits
        )

        # Amount owed or refund
        self.total_tax_liability = self.federal_tax + self.self_employment_tax
        if self.total_payments >= self.total_tax_liability:
            self.refund_amount = self.total_payments - self.total_tax_liability
            self.amount_owed = Decimal("0")
        else:
            self.amount_owed = self.total_tax_liability - self.total_payments
            self.refund_amount = Decimal("0")

    def get_llc_by_name(self, name: str) -> Optional[LLC]:
        """Find an LLC by name."""
        for llc in self.llcs:
            if llc.name.lower() == name.lower():
                return llc
        return None

    def get_dissolved_llcs(self) -> list[LLC]:
        """Return list of dissolved LLCs."""
        return [llc for llc in self.llcs if llc.is_dissolved]

    def add_data_quality_issue(self, issue: str):
        """Add a data quality issue to track."""
        if issue not in self.data_quality_issues:
            self.data_quality_issues.append(issue)

    def add_manual_action(self, action: str):
        """Add a manual action required."""
        if action not in self.manual_actions_required:
            self.manual_actions_required.append(action)

    @property
    def filing_status_code(self) -> str:
        """Return filing status as IRS code."""
        return self.filing_status.value

    def to_dict(self) -> dict:
        """Convert context to dictionary for serialization."""
        return {
            "tax_year": self.tax_year,
            "filing_status": self.filing_status.value,
            "taxpayer": {
                "name": self.taxpayer.full_name if self.taxpayer else "",
                "ssn_last_four": self.taxpayer.ssn_last_four if self.taxpayer else "",
            },
            "spouse": {
                "name": self.spouse.full_name if self.spouse else "",
                "ssn_last_four": self.spouse.ssn_last_four if self.spouse else "",
            },
            "total_income": str(self.total_income),
            "adjusted_gross_income": str(self.adjusted_gross_income),
            "taxable_income": str(self.taxable_income),
            "federal_tax": str(self.federal_tax),
            "amount_owed": str(self.amount_owed),
            "refund_amount": str(self.refund_amount),
            "llcs": [llc.name for llc in self.llcs],
            "processed_files": self.processed_files,
        }
