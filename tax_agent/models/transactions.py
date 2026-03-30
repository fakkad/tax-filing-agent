"""Transaction and expense models for Tax Agent."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional


class ExpenseCategory(Enum):
    """IRS Schedule C expense categories."""
    ADVERTISING = "8"
    CAR_TRUCK = "9"
    COMMISSIONS_FEES = "10"
    CONTRACT_LABOR = "11"
    DEPLETION = "12"
    DEPRECIATION = "13"
    EMPLOYEE_BENEFITS = "14"
    INSURANCE = "15"
    INTEREST_MORTGAGE = "16a"
    INTEREST_OTHER = "16b"
    LEGAL_PROFESSIONAL = "17"
    OFFICE = "18"
    PENSION_PROFIT_SHARING = "19"
    RENT_EQUIPMENT = "20a"
    RENT_OTHER = "20b"
    REPAIRS = "21"
    SUPPLIES = "22"
    TAXES_LICENSES = "23"
    TRAVEL = "24a"
    MEALS = "24b"
    UTILITIES = "25"
    WAGES = "26"
    OTHER = "27a"


class AssetType(Enum):
    """Types of depreciable assets."""
    EQUIPMENT = "equipment"
    FURNITURE = "furniture"
    COMPUTER = "computer"
    VEHICLE = "vehicle"
    SOFTWARE = "software"
    BUILDING_IMPROVEMENT = "building_improvement"
    OTHER = "other"


class DepreciationMethod(Enum):
    """Depreciation methods."""
    SECTION_179 = "section_179"
    DE_MINIMIS = "de_minimis"
    MACRS = "macrs"
    STRAIGHT_LINE = "straight_line"


@dataclass
class Transaction:
    """Represents a single financial transaction."""

    date: date
    description: str
    amount: Decimal
    category: str = ""  # Original QuickBooks category

    # Entity association
    entity: str = ""  # Which LLC/business

    # Computed fields
    state: str = ""  # "VA" | "CA" (computed based on date)
    irs_line: str = ""  # Schedule C line (computed)
    asset_flag: bool = False  # True if > $2,500 and potential asset

    # Metadata
    source_file: str = ""
    row_number: int = 0

    def __post_init__(self):
        """Ensure amount is Decimal."""
        if not isinstance(self.amount, Decimal):
            self.amount = Decimal(str(self.amount))


@dataclass
class Expense:
    """Represents a business expense for Schedule C."""

    description: str
    amount: Decimal
    category: str = ""  # Original category
    irs_category: ExpenseCategory = ExpenseCategory.OTHER
    irs_line: str = "27a"  # Schedule C line

    # Date and entity info
    date: Optional[date] = None
    entity: str = ""

    # State allocation
    state: str = ""  # "VA" | "CA"

    # Meals-specific
    is_meal: bool = False
    meal_adjustment: Decimal = Decimal("0")  # 50% reduction for meals

    # Metadata
    source_file: str = ""
    needs_review: bool = False
    review_reason: str = ""

    @property
    def deductible_amount(self) -> Decimal:
        """Return the deductible amount after any adjustments."""
        if self.is_meal:
            return self.amount * Decimal("0.50")
        return self.amount

    def __post_init__(self):
        """Ensure amount is Decimal."""
        if not isinstance(self.amount, Decimal):
            self.amount = Decimal(str(self.amount))


@dataclass
class Asset:
    """Represents a depreciable business asset."""

    description: str
    amount: Decimal
    purchase_date: date
    asset_type: AssetType = AssetType.OTHER

    # Depreciation info
    depreciation_method: DepreciationMethod = DepreciationMethod.SECTION_179
    useful_life_years: int = 5
    recovery_period: int = 5  # MACRS recovery period

    # Entity association
    entity: str = ""

    # Computed depreciation
    section_179_deduction: Decimal = Decimal("0")
    current_year_depreciation: Decimal = Decimal("0")
    accumulated_depreciation: Decimal = Decimal("0")

    # Metadata
    source_file: str = ""
    needs_review: bool = False
    review_reason: str = ""

    @property
    def is_section_179_eligible(self) -> bool:
        """Check if asset is eligible for Section 179 deduction."""
        return self.depreciation_method == DepreciationMethod.SECTION_179

    @property
    def is_de_minimis(self) -> bool:
        """Check if asset qualifies for de minimis safe harbor."""
        return self.amount <= Decimal("2500")

    def __post_init__(self):
        """Ensure amount is Decimal."""
        if not isinstance(self.amount, Decimal):
            self.amount = Decimal(str(self.amount))


@dataclass
class Deduction:
    """Represents an itemized deduction."""

    description: str
    amount: Decimal
    category: str = ""  # e.g., "Medical", "State Taxes", "Mortgage Interest"
    schedule_a_line: str = ""

    # Limitations
    subject_to_limit: bool = False
    limit_percentage: Decimal = Decimal("1.0")

    # State allocation
    state: str = ""

    # Metadata
    source_file: str = ""
    needs_documentation: bool = False

    @property
    def deductible_amount(self) -> Decimal:
        """Return deductible amount after any limitations."""
        if self.subject_to_limit:
            return self.amount * self.limit_percentage
        return self.amount

    def __post_init__(self):
        """Ensure amount is Decimal."""
        if not isinstance(self.amount, Decimal):
            self.amount = Decimal(str(self.amount))


@dataclass
class CapitalGain:
    """Represents a capital gain or loss transaction."""

    description: str
    date_acquired: Optional[date] = None
    date_sold: Optional[date] = None
    proceeds: Decimal = Decimal("0")
    cost_basis: Decimal = Decimal("0")
    adjustment: Decimal = Decimal("0")

    # Classification
    is_short_term: bool = False  # Held <= 1 year
    is_covered: bool = True  # Basis reported to IRS

    # Computed
    gain_loss: Decimal = Decimal("0")

    # Metadata
    source_file: str = ""
    broker_name: str = ""

    def __post_init__(self):
        """Calculate gain/loss and term."""
        self.gain_loss = self.proceeds - self.cost_basis + self.adjustment

        if self.date_acquired and self.date_sold:
            holding_days = (self.date_sold - self.date_acquired).days
            self.is_short_term = holding_days <= 365


@dataclass
class ScheduleCTotals:
    """Aggregated Schedule C totals by IRS line."""

    # Gross receipts and income
    gross_receipts: Decimal = Decimal("0")  # Line 1
    returns_allowances: Decimal = Decimal("0")  # Line 2
    cost_of_goods_sold: Decimal = Decimal("0")  # Line 4
    gross_profit: Decimal = Decimal("0")  # Line 5
    other_income: Decimal = Decimal("0")  # Line 6
    gross_income: Decimal = Decimal("0")  # Line 7

    # Expenses by line
    advertising: Decimal = Decimal("0")  # Line 8
    car_truck: Decimal = Decimal("0")  # Line 9
    commissions: Decimal = Decimal("0")  # Line 10
    contract_labor: Decimal = Decimal("0")  # Line 11
    depletion: Decimal = Decimal("0")  # Line 12
    depreciation: Decimal = Decimal("0")  # Line 13
    employee_benefits: Decimal = Decimal("0")  # Line 14
    insurance: Decimal = Decimal("0")  # Line 15
    interest_mortgage: Decimal = Decimal("0")  # Line 16a
    interest_other: Decimal = Decimal("0")  # Line 16b
    legal_professional: Decimal = Decimal("0")  # Line 17
    office: Decimal = Decimal("0")  # Line 18
    pension: Decimal = Decimal("0")  # Line 19
    rent_equipment: Decimal = Decimal("0")  # Line 20a
    rent_other: Decimal = Decimal("0")  # Line 20b
    repairs: Decimal = Decimal("0")  # Line 21
    supplies: Decimal = Decimal("0")  # Line 22
    taxes_licenses: Decimal = Decimal("0")  # Line 23
    travel: Decimal = Decimal("0")  # Line 24a
    meals: Decimal = Decimal("0")  # Line 24b (after 50% limit)
    utilities: Decimal = Decimal("0")  # Line 25
    wages: Decimal = Decimal("0")  # Line 26
    other_expenses: Decimal = Decimal("0")  # Line 27a

    # Totals
    total_expenses: Decimal = Decimal("0")  # Line 28
    net_profit_loss: Decimal = Decimal("0")  # Line 31

    def calculate_totals(self):
        """Calculate total expenses and net profit/loss."""
        self.total_expenses = (
            self.advertising
            + self.car_truck
            + self.commissions
            + self.contract_labor
            + self.depletion
            + self.depreciation
            + self.employee_benefits
            + self.insurance
            + self.interest_mortgage
            + self.interest_other
            + self.legal_professional
            + self.office
            + self.pension
            + self.rent_equipment
            + self.rent_other
            + self.repairs
            + self.supplies
            + self.taxes_licenses
            + self.travel
            + self.meals
            + self.utilities
            + self.wages
            + self.other_expenses
        )
        self.net_profit_loss = self.gross_income - self.total_expenses
