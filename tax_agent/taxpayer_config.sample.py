"""
Taxpayer configuration — edit this file with your personal information.

SETUP INSTRUCTIONS:
  1. Copy this file:  cp taxpayer_config.sample.py taxpayer_config.py
  2. Fill in your details below (or let a coding agent do it by reading your documents)
  3. Run the pipeline:  python -m tax_agent.summary.run

If you're using a coding agent (Claude Code, Cursor, etc.), it can auto-populate
most of these fields by reading your W-2s and 1099s from the Tax Documents/ folder.
Just tell it to "set up the project" and it will follow the instructions in AGENTS.md.

IMPORTANT: This file contains PII. It is listed in .gitignore and
should NEVER be committed to version control.
"""

from decimal import Decimal


# ---------------------------------------------------------------------------
# Taxpayer & Spouse
# ---------------------------------------------------------------------------
# These names are used to attribute documents (W-2s, 1099s) to the correct person.
# The parser searches for these name fragments in PDF text to determine ownership.
# Use the names exactly as they appear on your tax documents.

TAXPAYER_FIRST = "Jane"          # First name as it appears on W-2s
TAXPAYER_LAST = "Doe"            # Last name as it appears on W-2s
TAXPAYER_FULL = f"{TAXPAYER_FIRST} {TAXPAYER_LAST}"

# If filing jointly, set spouse info. If filing single, leave as empty strings.
SPOUSE_FIRST = "John"            # Spouse's first name (or "" if single)
SPOUSE_LAST = "Doe"              # Spouse's last name (or "" if single)
SPOUSE_FULL = f"{SPOUSE_FIRST} {SPOUSE_LAST}"

# Filing status: S (Single), MFJ (Married Filing Jointly),
# MFS (Married Filing Separately), HOH (Head of Household), QSS
FILING_STATUS = "MFJ"

# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------

FILING_ADDRESS = "123 Main Street, Anytown USA 00000"

# ---------------------------------------------------------------------------
# Employer names (CRITICAL for document attribution)
# ---------------------------------------------------------------------------
# Map each employer name fragment (as it appears in the PDF text) to a tuple of
# (Display Name, person_key). The person_key must be "taxpayer" or "spouse".
#
# HOW TO FILL THIS IN:
#   - Open each W-2 PDF and find the employer name in the text
#   - Use a distinctive fragment that uniquely identifies the employer
#   - The parser will search for this fragment (case-insensitive) in the PDF
#
# Example for a household where Jane works at Google and John works at Kaiser:
#   EMPLOYER_MAP = {
#       "Google":     ("Google LLC", "taxpayer"),
#       "Alphabet":   ("Google LLC", "taxpayer"),        # alternate fragment
#       "Kaiser":     ("Kaiser Permanente", "spouse"),
#   }

EMPLOYER_MAP = {
    # "Employer Fragment": ("Display Name", "taxpayer" or "spouse"),
}

# ---------------------------------------------------------------------------
# Home Office (leave as empty dict {} to skip home office deduction)
# ---------------------------------------------------------------------------
# If you used part of your home exclusively for business, fill this in.
# Uses the IRS Regular Method (actual expenses prorated by square footage).
#
# To calculate business_use_ratio: office_sqft / total_sqft
# The pipeline does this calculation automatically.

HOME_OFFICE = {
    # "period_label": "Jan 1 – Dec 31, 2025",   # Period the office was active
    # "months": 12,                               # Number of months used
    # "address": "456 Oak Ave, Sometown VA 00000", # Office address
    # "office_sqft": Decimal("150.00"),            # Dedicated office space sq ft
    # "total_sqft": Decimal("900.00"),             # Total home sq ft
    # "monthly_rent": Decimal("1800.00"),          # Monthly rent or mortgage payment
}

# Additional utility expenses during the home office period.
# These are prorated by the business use ratio automatically.
HOME_OFFICE_UTILITIES = [
    # {"description": "Electric Bill (Jan)", "amount": Decimal("120.00")},
    # {"description": "Internet (Jan)", "amount": Decimal("79.99")},
]

# ---------------------------------------------------------------------------
# Business credit card
# ---------------------------------------------------------------------------
# If you have a dedicated business credit card whose statements are in
# Business Expenses/, identify it here for display purposes.

BUSINESS_CARD_LABEL = "Business Credit Card"    # e.g., "Chase Ink Business"
BUSINESS_CARD_LAST4 = "XXXX"                    # Last 4 digits of card number

# ---------------------------------------------------------------------------
# LLC / Business Entity name
# ---------------------------------------------------------------------------
# If you have an LLC or business entity that receives K-1s or 1099s,
# set its name here. Used for K-1 parsing and display.

BUSINESS_ENTITY_NAME = "My Business LLC"

# ---------------------------------------------------------------------------
# States involved in filing
# ---------------------------------------------------------------------------
# If you lived in multiple states during the tax year, set both.
# If you only lived in one state, set both to the same value.

PRIMARY_STATE = "CA"      # State you lived in at year-end (or only state)
SECONDARY_STATE = "VA"    # Previous state if you moved mid-year (or same as PRIMARY)

# ---------------------------------------------------------------------------
# Standing open questions
# ---------------------------------------------------------------------------
# Items that should ALWAYS appear in the Open Questions section of the summary.
# Use these for known issues that need resolution before filing.
# The pipeline also auto-generates questions for unresolved parsing issues.

STANDING_OPEN_QUESTIONS = [
    # "Confirm whether IRA distribution was a backdoor Roth conversion (Form 8606 required if yes).",
    # "Verify 401(k) rollover was completed within the 60-day window.",
    # "Determine which brokerage accounts belong to taxpayer vs. spouse.",
]
