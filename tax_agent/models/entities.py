"""Entity models for Tax Agent."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional


class EntityStatus(Enum):
    """Status of an LLC or business entity."""
    ACTIVE = "ACTIVE"
    DISSOLVED = "DISSOLVED"
    INACTIVE = "INACTIVE"


class FilingStatus(Enum):
    """IRS filing status options."""
    SINGLE = "S"
    MARRIED_FILING_JOINTLY = "MFJ"
    MARRIED_FILING_SEPARATELY = "MFS"
    HEAD_OF_HOUSEHOLD = "HOH"
    QUALIFYING_SURVIVING_SPOUSE = "QSS"


@dataclass
class Person:
    """Represents a taxpayer or spouse."""

    first_name: str
    last_name: str
    ssn: str = ""  # Format: XXX-XX-XXXX
    date_of_birth: Optional[date] = None
    occupation: str = ""
    email: str = ""
    phone: str = ""

    @property
    def full_name(self) -> str:
        """Return full name."""
        return f"{self.first_name} {self.last_name}"

    @property
    def ssn_last_four(self) -> str:
        """Return last 4 digits of SSN."""
        if self.ssn and len(self.ssn) >= 4:
            return self.ssn[-4:]
        return ""


@dataclass
class LLC:
    """Represents an LLC or business entity."""

    name: str
    ein: str = ""  # Format: XX-XXXXXXX
    status: EntityStatus = EntityStatus.ACTIVE
    state_of_formation: str = ""
    formation_date: Optional[date] = None
    dissolution_date: Optional[date] = None

    # Financial data
    initial_basis: Decimal = Decimal("0")
    current_basis: Decimal = Decimal("0")
    final_basis: Decimal = Decimal("0")

    # Loss calculations
    abandonment_loss: Decimal = Decimal("0")
    capital_loss: Decimal = Decimal("0")

    # QuickBooks data paths
    pnl_file: str = ""
    balance_sheet_file: str = ""

    @property
    def is_dissolved(self) -> bool:
        """Check if LLC has been dissolved."""
        return self.status == EntityStatus.DISSOLVED

    @property
    def ein_formatted(self) -> str:
        """Return EIN in XX-XXXXXXX format."""
        ein_clean = self.ein.replace("-", "")
        if len(ein_clean) == 9:
            return f"{ein_clean[:2]}-{ein_clean[2:]}"
        return self.ein


@dataclass
class W2Income:
    """Represents W-2 wage income."""

    employer_name: str
    employer_ein: str = ""

    # Box 1-6
    wages: Decimal = Decimal("0")  # Box 1
    federal_tax_withheld: Decimal = Decimal("0")  # Box 2
    social_security_wages: Decimal = Decimal("0")  # Box 3
    social_security_tax: Decimal = Decimal("0")  # Box 4
    medicare_wages: Decimal = Decimal("0")  # Box 5
    medicare_tax: Decimal = Decimal("0")  # Box 6

    # State info (Boxes 15-17)
    state: str = ""  # Box 15
    state_wages: Decimal = Decimal("0")  # Box 16
    state_tax_withheld: Decimal = Decimal("0")  # Box 17

    # Local info (Boxes 18-20)
    local_wages: Decimal = Decimal("0")  # Box 18
    local_tax_withheld: Decimal = Decimal("0")  # Box 19
    locality_name: str = ""  # Box 20

    # Additional boxes
    retirement_plan: bool = False  # Box 13
    third_party_sick_pay: bool = False  # Box 13
    allocated_tips: Decimal = Decimal("0")  # Box 8
    dependent_care_benefits: Decimal = Decimal("0")  # Box 10
    nonqualified_plans: Decimal = Decimal("0")  # Box 11

    # Metadata
    source_file: str = ""


@dataclass
class K1Income:
    """Represents Schedule K-1 income from partnership/S-Corp."""

    entity_name: str
    entity_ein: str = ""
    entity_type: str = "Partnership"  # Partnership or S-Corp

    # Part III - Partner's Share
    ordinary_income: Decimal = Decimal("0")  # Box 1
    net_rental_income: Decimal = Decimal("0")  # Box 2
    other_net_rental_income: Decimal = Decimal("0")  # Box 3
    guaranteed_payments: Decimal = Decimal("0")  # Box 4
    interest_income: Decimal = Decimal("0")  # Box 5
    dividends: Decimal = Decimal("0")  # Box 6a
    qualified_dividends: Decimal = Decimal("0")  # Box 6b
    royalties: Decimal = Decimal("0")  # Box 7
    net_short_term_capital_gain: Decimal = Decimal("0")  # Box 8
    net_long_term_capital_gain: Decimal = Decimal("0")  # Box 9a
    unrecaptured_section_1250: Decimal = Decimal("0")  # Box 9b
    net_section_1231_gain: Decimal = Decimal("0")  # Box 10
    other_income: Decimal = Decimal("0")  # Box 11

    # Deductions
    section_179_deduction: Decimal = Decimal("0")  # Box 12
    other_deductions: Decimal = Decimal("0")  # Box 13

    # Self-employment
    self_employment_earnings: Decimal = Decimal("0")  # Box 14

    # Credits
    credits: Decimal = Decimal("0")  # Box 15

    # Tax-exempt income
    tax_exempt_income: Decimal = Decimal("0")  # Box 18
    distributions: Decimal = Decimal("0")  # Box 19

    # Metadata
    tax_year: int = 2025
    source_file: str = ""

    @property
    def total_income(self) -> Decimal:
        """Calculate total income from K-1."""
        return (
            self.ordinary_income
            + self.net_rental_income
            + self.guaranteed_payments
            + self.interest_income
            + self.dividends
            + self.royalties
            + self.net_short_term_capital_gain
            + self.net_long_term_capital_gain
            + self.other_income
        )


@dataclass
class Interest1099:
    """Represents 1099-INT interest income."""

    payer_name: str
    payer_tin: str = ""

    interest_income: Decimal = Decimal("0")  # Box 1
    early_withdrawal_penalty: Decimal = Decimal("0")  # Box 2
    interest_on_savings_bonds: Decimal = Decimal("0")  # Box 3
    federal_tax_withheld: Decimal = Decimal("0")  # Box 4
    investment_expenses: Decimal = Decimal("0")  # Box 5
    foreign_tax_paid: Decimal = Decimal("0")  # Box 6
    tax_exempt_interest: Decimal = Decimal("0")  # Box 8
    private_activity_bond_interest: Decimal = Decimal("0")  # Box 9
    market_discount: Decimal = Decimal("0")  # Box 10
    bond_premium: Decimal = Decimal("0")  # Box 11

    source_file: str = ""


@dataclass
class Dividend1099:
    """Represents 1099-DIV dividend income."""

    payer_name: str
    payer_tin: str = ""

    total_ordinary_dividends: Decimal = Decimal("0")  # Box 1a
    qualified_dividends: Decimal = Decimal("0")  # Box 1b
    total_capital_gain: Decimal = Decimal("0")  # Box 2a
    unrecap_section_1250_gain: Decimal = Decimal("0")  # Box 2b
    section_1202_gain: Decimal = Decimal("0")  # Box 2c
    collectibles_gain: Decimal = Decimal("0")  # Box 2d
    section_897_ordinary_dividends: Decimal = Decimal("0")  # Box 2e
    section_897_capital_gain: Decimal = Decimal("0")  # Box 2f
    nondividend_distributions: Decimal = Decimal("0")  # Box 3
    federal_tax_withheld: Decimal = Decimal("0")  # Box 4
    investment_expenses: Decimal = Decimal("0")  # Box 5
    foreign_tax_paid: Decimal = Decimal("0")  # Box 7
    cash_liquidation: Decimal = Decimal("0")  # Box 9
    noncash_liquidation: Decimal = Decimal("0")  # Box 10
    exempt_interest_dividends: Decimal = Decimal("0")  # Box 12
    state_tax_withheld: Decimal = Decimal("0")  # Box 14

    source_file: str = ""


@dataclass
class NEC1099:
    """Represents 1099-NEC nonemployee compensation."""

    payer_name: str
    payer_tin: str = ""

    nonemployee_compensation: Decimal = Decimal("0")  # Box 1
    federal_tax_withheld: Decimal = Decimal("0")  # Box 4
    state_tax_withheld: Decimal = Decimal("0")  # Box 5
    state: str = ""  # Box 6
    state_income: Decimal = Decimal("0")  # Box 7

    source_file: str = ""


@dataclass
class Broker1099:
    """Represents 1099-B proceeds from broker transactions."""

    broker_name: str
    broker_tin: str = ""

    # Summary totals
    short_term_proceeds: Decimal = Decimal("0")
    short_term_cost_basis: Decimal = Decimal("0")
    short_term_gain_loss: Decimal = Decimal("0")

    long_term_proceeds: Decimal = Decimal("0")
    long_term_cost_basis: Decimal = Decimal("0")
    long_term_gain_loss: Decimal = Decimal("0")

    federal_tax_withheld: Decimal = Decimal("0")

    # Individual transactions stored separately
    transactions: list = field(default_factory=list)

    source_file: str = ""
