"""Question bank for tax interview."""

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from tax_agent.models import TaxContext


class QuestionType(Enum):
    """Types of interview questions."""
    PERSONAL_INFO = "personal_info"
    BUSINESS_PURPOSE = "business_purpose"
    ENTITY_MAPPING = "entity_mapping"
    EXPENSE_CATEGORY = "expense_category"
    ASSET_CONFIRMATION = "asset_confirmation"
    STATE_ALLOCATION = "state_allocation"
    DEDUCTION_CHOICE = "deduction_choice"
    INCOME_VERIFICATION = "income_verification"
    LLC_STATUS = "llc_status"
    FILING_STATUS = "filing_status"


@dataclass
class Question:
    """Represents an interview question."""

    id: str
    text: str
    question_type: QuestionType
    choices: list[str] | None = None  # For multiple choice
    default: str | None = None
    help_text: str | None = None
    required: bool = True

    # Trigger function - returns True if question should be asked
    trigger: Callable[[TaxContext], bool] | None = None

    # Validation function - returns True if answer is valid
    validator: Callable[[str], bool] | None = None

    # Processing function - applies answer to context
    processor: Callable[[TaxContext, str], None] | None = None


# Question trigger functions
def _has_llcs(ctx: TaxContext) -> bool:
    return len(ctx.llcs) > 0


def _has_dissolved_llcs(ctx: TaxContext) -> bool:
    return any(llc.is_dissolved for llc in ctx.llcs)


def _has_multistate(ctx: TaxContext) -> bool:
    return ctx.move_date is not None or (ctx.va_income > 0 and ctx.ca_income > 0)


def _has_itemized_potential(ctx: TaxContext) -> bool:
    return len(ctx.itemized_deductions) > 0


def _missing_taxpayer_info(ctx: TaxContext) -> bool:
    return ctx.taxpayer is None or not ctx.taxpayer.ssn


def _missing_spouse_info(ctx: TaxContext) -> bool:
    return (
        ctx.filing_status.value == "MFJ"
        and (ctx.spouse is None or not ctx.spouse.ssn)
    )


def _has_assets(ctx: TaxContext) -> bool:
    return len(ctx.assets) > 0


def _has_unclassified_expenses(ctx: TaxContext) -> bool:
    return any(e.needs_review for e in ctx.business_expenses)


# Question bank
QUESTION_BANK: list[Question] = [
    # Personal Information
    Question(
        id="Q001",
        text="What is the taxpayer's full legal name?",
        question_type=QuestionType.PERSONAL_INFO,
        help_text="Enter first and last name as shown on Social Security card",
        trigger=_missing_taxpayer_info,
    ),
    Question(
        id="Q002",
        text="What is the taxpayer's Social Security Number?",
        question_type=QuestionType.PERSONAL_INFO,
        help_text="Format: XXX-XX-XXXX",
        trigger=_missing_taxpayer_info,
    ),
    Question(
        id="Q003",
        text="What is the taxpayer's date of birth?",
        question_type=QuestionType.PERSONAL_INFO,
        help_text="Format: MM/DD/YYYY",
        trigger=_missing_taxpayer_info,
    ),
    Question(
        id="Q004",
        text="What is the spouse's full legal name?",
        question_type=QuestionType.PERSONAL_INFO,
        trigger=_missing_spouse_info,
    ),
    Question(
        id="Q005",
        text="What is the spouse's Social Security Number?",
        question_type=QuestionType.PERSONAL_INFO,
        help_text="Format: XXX-XX-XXXX",
        trigger=_missing_spouse_info,
    ),

    # Filing Status
    Question(
        id="Q010",
        text="What is your filing status for 2025?",
        question_type=QuestionType.FILING_STATUS,
        choices=[
            "Single",
            "Married Filing Jointly",
            "Married Filing Separately",
            "Head of Household",
            "Qualifying Surviving Spouse",
        ],
        default="Married Filing Jointly",
    ),

    # Multi-state Questions
    Question(
        id="Q020",
        text="Did you move between states during 2025?",
        question_type=QuestionType.STATE_ALLOCATION,
        choices=["Yes", "No"],
        default="No",
    ),
    Question(
        id="Q021",
        text="What date did you move from Virginia to California?",
        question_type=QuestionType.STATE_ALLOCATION,
        help_text="Format: MM/DD/YYYY",
        trigger=_has_multistate,
    ),
    Question(
        id="Q022",
        text="Which state was your primary residence at the end of 2025?",
        question_type=QuestionType.STATE_ALLOCATION,
        choices=["California", "Virginia"],
        default="California",
        trigger=_has_multistate,
    ),

    # LLC Questions
    Question(
        id="Q030",
        text="What is the primary business activity for {llc_name}?",
        question_type=QuestionType.BUSINESS_PURPOSE,
        help_text="This will be used for Schedule C. Be specific (e.g., 'Software development consulting')",
        trigger=_has_llcs,
    ),
    Question(
        id="Q031",
        text="Was {llc_name} dissolved or closed during 2025?",
        question_type=QuestionType.LLC_STATUS,
        choices=["Yes", "No"],
        trigger=_has_llcs,
    ),
    Question(
        id="Q032",
        text="What was your tax basis in {llc_name} at the time of dissolution?",
        question_type=QuestionType.LLC_STATUS,
        help_text="This is your remaining investment in the LLC for tax purposes",
        trigger=_has_dissolved_llcs,
    ),
    Question(
        id="Q033",
        text="Did you receive any distribution when {llc_name} was dissolved?",
        question_type=QuestionType.LLC_STATUS,
        choices=["Yes - received distribution", "No - complete abandonment"],
        trigger=_has_dissolved_llcs,
    ),

    # Asset Questions
    Question(
        id="Q040",
        text="For the purchase of '{asset_description}' (${amount}), confirm this is a business asset for Section 179:",
        question_type=QuestionType.ASSET_CONFIRMATION,
        choices=[
            "Yes - elect Section 179 (full deduction this year)",
            "Yes - depreciate over time (MACRS)",
            "No - this is not a business asset",
        ],
        trigger=_has_assets,
    ),
    Question(
        id="Q041",
        text="What percentage of '{asset_description}' is used for business?",
        question_type=QuestionType.ASSET_CONFIRMATION,
        help_text="Enter 0-100. Must be over 50% for Section 179.",
        default="100",
        trigger=_has_assets,
    ),

    # Expense Classification
    Question(
        id="Q050",
        text="Please categorize this expense: '{description}' (${amount}) from {entity}",
        question_type=QuestionType.EXPENSE_CATEGORY,
        choices=[
            "Advertising (Line 8)",
            "Car & Truck (Line 9)",
            "Commissions/Fees (Line 10)",
            "Contract Labor (Line 11)",
            "Insurance (Line 15)",
            "Legal & Professional (Line 17)",
            "Office Expense (Line 18)",
            "Rent (Line 20b)",
            "Supplies (Line 22)",
            "Travel (Line 24a)",
            "Meals (Line 24b - 50% deductible)",
            "Utilities (Line 25)",
            "Other Expense (Line 27a)",
        ],
        trigger=_has_unclassified_expenses,
    ),

    # Deduction Questions
    Question(
        id="Q060",
        text="Do you want to itemize deductions or take the standard deduction?",
        question_type=QuestionType.DEDUCTION_CHOICE,
        choices=[
            "Standard Deduction (${standard_amount})",
            "Itemize Deductions (${itemized_amount})",
            "Let the system calculate the best option",
        ],
        default="Let the system calculate the best option",
        trigger=_has_itemized_potential,
    ),

    # Income Verification
    Question(
        id="Q070",
        text="Confirm the W-2 wages from {employer}: ${wages}",
        question_type=QuestionType.INCOME_VERIFICATION,
        choices=["Correct", "Incorrect - will provide correct amount"],
    ),
    Question(
        id="Q071",
        text="Confirm the K-1 income from {entity}: ${amount}",
        question_type=QuestionType.INCOME_VERIFICATION,
        choices=["Correct", "Incorrect - will provide correct amount"],
    ),

    # Additional Questions
    Question(
        id="Q080",
        text="Did you make any estimated tax payments for 2025?",
        question_type=QuestionType.INCOME_VERIFICATION,
        choices=["Yes", "No"],
    ),
    Question(
        id="Q081",
        text="What is the total of your 2025 estimated tax payments?",
        question_type=QuestionType.INCOME_VERIFICATION,
        help_text="Enter the total amount paid across all quarters",
    ),

    Question(
        id="Q090",
        text="Did you have any cryptocurrency transactions in 2025?",
        question_type=QuestionType.INCOME_VERIFICATION,
        choices=["Yes", "No"],
        help_text="This includes buying, selling, exchanging, or receiving crypto as payment",
    ),

    Question(
        id="Q091",
        text="Did you have any foreign bank accounts or financial assets over $10,000?",
        question_type=QuestionType.INCOME_VERIFICATION,
        choices=["Yes", "No"],
        help_text="This may require FBAR filing",
    ),
]


def get_pending_questions(ctx: TaxContext) -> list[Question]:
    """
    Get questions that need to be asked based on context.

    Filters questions based on their trigger functions and
    whether they've already been answered.

    Args:
        ctx: TaxContext with current data

    Returns:
        List of pending Question objects
    """
    from tax_agent.interview.state_manager import get_answered_questions

    answered_ids = get_answered_questions()
    pending = []

    for question in QUESTION_BANK:
        # Skip if already answered
        if question.id in answered_ids:
            continue

        # Check trigger function
        if question.trigger is None:
            # No trigger = always ask
            pending.append(question)
        elif question.trigger(ctx):
            # Trigger returned True = ask
            pending.append(question)

    return pending


def get_question_by_id(question_id: str) -> Optional[Question]:
    """Get a question by its ID."""
    for question in QUESTION_BANK:
        if question.id == question_id:
            return question
    return None


def format_question_text(question: Question, ctx: TaxContext, **kwargs) -> str:
    """
    Format question text with dynamic values.

    Args:
        question: Question to format
        ctx: TaxContext for dynamic values
        **kwargs: Additional format values

    Returns:
        Formatted question text
    """
    text = question.text

    # Replace common placeholders
    replacements = {
        "llc_name": kwargs.get("llc_name", "the LLC"),
        "entity": kwargs.get("entity", "the entity"),
        "employer": kwargs.get("employer", "the employer"),
        "description": kwargs.get("description", "the item"),
        "amount": kwargs.get("amount", "0"),
        "wages": kwargs.get("wages", "0"),
        "asset_description": kwargs.get("asset_description", "the asset"),
        "standard_amount": str(ctx.standard_deduction),
        "itemized_amount": str(ctx.total_itemized_deductions),
    }

    for key, value in replacements.items():
        text = text.replace(f"{{{key}}}", str(value))

    return text
