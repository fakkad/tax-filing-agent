"""Configuration constants for Tax Agent."""

from pathlib import Path
from decimal import Decimal

# Base paths
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"
TEMPLATES_DIR = PROJECT_ROOT / "templates"
FILLED_FORMS_DIR = OUTPUT_DIR / "filled_forms"

# Output files
DOC_MANIFEST_PATH = OUTPUT_DIR / "DOC_MANIFEST.md"
INTERVIEW_STATE_PATH = OUTPUT_DIR / "INTERVIEW_STATE.md"
EXECUTIVE_SUMMARY_PATH = OUTPUT_DIR / "TAX_EXECUTIVE_SUMMARY.md"

# Tax year configuration
TAX_YEAR = 2025
DEFAULT_FILING_STATUS = "MFJ"  # Married Filing Jointly

# Asset thresholds
DE_MINIMIS_THRESHOLD = Decimal("2500")
SECTION_179_LIMIT = Decimal("1160000")  # 2025 limit

# Meal deduction limits
MEALS_DEDUCTION_PERCENTAGE = Decimal("0.50")  # 50% deductible

# 2025 Federal Tax Brackets (MFJ - Married Filing Jointly)
FEDERAL_TAX_BRACKETS_MFJ = [
    (Decimal("23200"), Decimal("0.10")),    # 10% on first $23,200
    (Decimal("94300"), Decimal("0.12")),    # 12% on $23,201 to $94,300
    (Decimal("201050"), Decimal("0.22")),   # 22% on $94,301 to $201,050
    (Decimal("383900"), Decimal("0.24")),   # 24% on $201,051 to $383,900
    (Decimal("487450"), Decimal("0.32")),   # 32% on $383,901 to $487,450
    (Decimal("731200"), Decimal("0.35")),   # 35% on $487,451 to $731,200
    (None, Decimal("0.37")),                # 37% on $731,201+
]

# 2025 Standard Deduction
STANDARD_DEDUCTION = {
    "S": Decimal("14600"),     # Single
    "MFJ": Decimal("29200"),   # Married Filing Jointly
    "MFS": Decimal("14600"),   # Married Filing Separately
    "HOH": Decimal("21900"),   # Head of Household
}

# QuickBooks to IRS Schedule C Line Mapping
IRS_CATEGORY_MAP = {
    # Advertising & Marketing
    "Advertising": "8",
    "Marketing": "8",
    "Advertising & Marketing": "8",
    "Promotional": "8",

    # Car and Truck Expenses
    "Car & Truck": "9",
    "Vehicle": "9",
    "Auto": "9",
    "Mileage": "9",
    "Gas & Fuel": "9",

    # Commissions and Fees
    "Commissions": "10",
    "Bank Fees": "10",
    "Bank Service Charges": "10",
    "Payment Processing Fees": "10",
    "Stripe Fees": "10",
    "PayPal Fees": "10",

    # Contract Labor
    "Contract Labor": "11",
    "Contractors": "11",
    "Subcontractors": "11",
    "1099 Labor": "11",

    # Depreciation
    "Depreciation": "13",
    "Amortization": "13",

    # Insurance
    "Insurance": "15",
    "Business Insurance": "15",
    "Liability Insurance": "15",
    "Professional Liability": "15",
    "E&O Insurance": "15",

    # Interest
    "Interest Expense": "16a",
    "Loan Interest": "16a",
    "Credit Card Interest": "16a",
    "Mortgage Interest (Business)": "16b",

    # Legal and Professional Services
    "Legal & Professional": "17",
    "Legal Fees": "17",
    "Accounting Fees": "17",
    "Professional Fees": "17",
    "Bookkeeping": "17",
    "Tax Preparation": "17",
    "Consulting": "17",

    # Office Expense
    "Office Supplies": "18",
    "Office Expenses": "18",
    "Stationery": "18",
    "Postage": "18",

    # Rent or Lease - Vehicles, Machinery, Equipment
    "Equipment Rental": "20a",
    "Machinery Rental": "20a",

    # Rent or Lease - Other Business Property
    "Rent": "20b",
    "Office Rent": "20b",
    "Lease": "20b",

    # Repairs and Maintenance
    "Repairs": "21",
    "Maintenance": "21",
    "Repairs & Maintenance": "21",

    # Supplies
    "Supplies": "22",
    "Materials": "22",
    "Cost of Goods Sold": "22",

    # Taxes and Licenses
    "Taxes & Licenses": "23",
    "Business Taxes": "23",
    "Licenses": "23",
    "Permits": "23",
    "State Taxes": "23",

    # Travel
    "Travel": "24a",
    "Business Travel": "24a",
    "Airfare": "24a",
    "Lodging": "24a",
    "Hotels": "24a",

    # Meals (Subject to 50% limit)
    "Meals": "24b",
    "Meals & Entertainment": "24b",
    "Business Meals": "24b",
    "Client Meals": "24b",

    # Utilities
    "Utilities": "25",
    "Electric": "25",
    "Gas": "25",
    "Water": "25",
    "Internet": "25",
    "Phone": "25",
    "Telephone": "25",
    "Cell Phone": "25",

    # Wages
    "Wages": "26",
    "Payroll": "26",
    "Salaries": "26",
    "Employee Wages": "26",

    # Other Expenses (Line 27)
    "Software": "27a",
    "Subscriptions": "27a",
    "SaaS": "27a",
    "Cloud Services": "27a",
    "Web Hosting": "27a",
    "Domains": "27a",
    "Education": "27a",
    "Training": "27a",
    "Books": "27a",
    "Dues": "27a",
    "Memberships": "27a",
    "Other": "27a",
    "Miscellaneous": "27a",
}

# California State Tax Brackets (2025 - MFJ)
CA_TAX_BRACKETS_MFJ = [
    (Decimal("20824"), Decimal("0.01")),
    (Decimal("49368"), Decimal("0.02")),
    (Decimal("77918"), Decimal("0.04")),
    (Decimal("108162"), Decimal("0.06")),
    (Decimal("136700"), Decimal("0.08")),
    (Decimal("698274"), Decimal("0.093")),
    (Decimal("837922"), Decimal("0.103")),
    (Decimal("1396542"), Decimal("0.113")),
    (None, Decimal("0.123")),
]

# Virginia State Tax Brackets (2025 - flat structure)
VA_TAX_BRACKETS = [
    (Decimal("3000"), Decimal("0.02")),
    (Decimal("5000"), Decimal("0.03")),
    (Decimal("17000"), Decimal("0.05")),
    (None, Decimal("0.0575")),
]

# Document type identifiers for PDF classification
DOCUMENT_PATTERNS = {
    "W-2": ["Wage and Tax Statement", "Form W-2", "W-2"],
    "K-1": ["Schedule K-1", "Partner's Share", "Form 1065"],
    "1099-INT": ["Interest Income", "Form 1099-INT"],
    "1099-DIV": ["Dividends and Distributions", "Form 1099-DIV"],
    "1099-NEC": ["Nonemployee Compensation", "Form 1099-NEC"],
    "1099-B": ["Proceeds From Broker", "Form 1099-B"],
    "1099-MISC": ["Miscellaneous Information", "Form 1099-MISC"],
    "1099-K": ["Payment Card", "Form 1099-K"],
}

# Supported file extensions
SUPPORTED_PDF_EXTENSIONS = [".pdf"]
SUPPORTED_CSV_EXTENSIONS = [".csv", ".xlsx", ".xls"]
SUPPORTED_EXTENSIONS = SUPPORTED_PDF_EXTENSIONS + SUPPORTED_CSV_EXTENSIONS
