"""Tests for business logic module."""

import pytest
from decimal import Decimal
from datetime import date

from tax_agent.models import TaxContext, Transaction, LLC
from tax_agent.models.entities import EntityStatus, FilingStatus
from tax_agent.models.transactions import Expense, Asset, ExpenseCategory

from tax_agent.logic.expense_classifier import (
    classify_expense,
    _find_irs_line,
    _is_meal_expense,
)
from tax_agent.logic.asset_detector import (
    _looks_like_asset,
    calculate_section_179,
)
from tax_agent.logic.state_allocator import (
    allocate_state,
    split_income_by_state,
    calculate_state_tax,
)
from tax_agent.logic.llc_liquidation import (
    calculate_abandonment_loss,
    recommend_loss_treatment,
)
from tax_agent.logic.deduction_optimizer import (
    calculate_standard_deduction,
    calculate_federal_tax,
    calculate_self_employment_tax,
)


class TestExpenseClassifier:
    """Tests for expense classification."""

    def test_find_irs_line_advertising(self):
        """Test advertising category mapping."""
        assert _find_irs_line("Advertising") == "8"
        assert _find_irs_line("Marketing") == "8"

    def test_find_irs_line_legal(self):
        """Test legal category mapping."""
        assert _find_irs_line("Legal Fees") == "17"
        assert _find_irs_line("Legal & Professional") == "17"
        assert _find_irs_line("Accounting Fees") == "17"

    def test_find_irs_line_meals(self):
        """Test meals category mapping."""
        assert _find_irs_line("Meals") == "24b"
        assert _find_irs_line("Business Meals") == "24b"

    def test_find_irs_line_unknown(self):
        """Test unknown category defaults to Other."""
        assert _find_irs_line("Random Category XYZ") == "27a"
        assert _find_irs_line("") == "27a"

    def test_is_meal_expense(self):
        """Test meal expense detection."""
        assert _is_meal_expense("Meals", "Client lunch")
        assert _is_meal_expense("Food", "Team dinner")
        assert _is_meal_expense("", "DoorDash order")
        assert not _is_meal_expense("Office", "Supplies purchase")

    def test_is_meal_expense_party_exception(self):
        """Test holiday party exception (100% deductible)."""
        assert not _is_meal_expense("Meals", "Holiday party catering")
        assert not _is_meal_expense("Food", "Company party food")

    def test_classify_expense(self):
        """Test full expense classification."""
        tx = Transaction(
            date=date(2025, 3, 15),
            description="Website hosting",
            amount=Decimal("-99.00"),
            category="Software",
            entity="My LLC",
        )

        expense = classify_expense(tx)

        assert expense.irs_line == "27a"
        assert expense.amount == Decimal("99.00")  # Positive
        assert expense.entity == "My LLC"


class TestAssetDetector:
    """Tests for asset detection."""

    def test_looks_like_asset_computer(self):
        """Test computer detection."""
        tx = Transaction(
            date=date(2025, 1, 1),
            description="MacBook Pro",
            amount=Decimal("-3000"),
            category="Equipment",
        )
        assert _looks_like_asset(tx)

    def test_looks_like_asset_furniture(self):
        """Test furniture detection."""
        tx = Transaction(
            date=date(2025, 1, 1),
            description="Standing desk",
            amount=Decimal("-1500"),
            category="Furniture",
        )
        assert _looks_like_asset(tx)

    def test_not_asset_supplies(self):
        """Test non-asset items."""
        tx = Transaction(
            date=date(2025, 1, 1),
            description="Printer paper",
            amount=Decimal("-50"),
            category="Office Supplies",
        )
        assert not _looks_like_asset(tx)

    def test_calculate_section_179(self):
        """Test Section 179 deduction calculation."""
        from tax_agent.models.transactions import DepreciationMethod

        asset = Asset(
            description="Server",
            amount=Decimal("10000"),
            purchase_date=date(2025, 6, 1),
            depreciation_method=DepreciationMethod.SECTION_179,
        )

        deduction = calculate_section_179(asset)
        assert deduction == Decimal("10000")
        assert asset.section_179_deduction == Decimal("10000")


class TestStateAllocator:
    """Tests for state allocation."""

    def test_allocate_state_before_move(self):
        """Test allocation before move date."""
        tx = Transaction(
            date=date(2025, 3, 15),
            description="Test",
            amount=Decimal("100"),
        )
        move_date = date(2025, 6, 1)

        state = allocate_state(tx, move_date)
        assert state == "VA"

    def test_allocate_state_after_move(self):
        """Test allocation after move date."""
        tx = Transaction(
            date=date(2025, 8, 15),
            description="Test",
            amount=Decimal("100"),
        )
        move_date = date(2025, 6, 1)

        state = allocate_state(tx, move_date)
        assert state == "CA"

    def test_split_income_by_state(self):
        """Test income splitting by residency days."""
        move_date = date(2025, 7, 1)  # Move July 1 (half year)
        income = Decimal("120000")

        result = split_income_by_state(income, move_date)

        # Should be roughly half and half
        assert result["VA"] > Decimal("50000")
        assert result["CA"] > Decimal("50000")
        assert result["VA"] + result["CA"] == income

    def test_calculate_ca_tax(self):
        """Test California tax calculation."""
        tax = calculate_state_tax(Decimal("100000"), "CA", "MFJ")
        assert tax > Decimal("0")

    def test_calculate_va_tax(self):
        """Test Virginia tax calculation."""
        tax = calculate_state_tax(Decimal("100000"), "VA", "MFJ")
        assert tax > Decimal("0")


class TestLLCLiquidation:
    """Tests for LLC liquidation logic."""

    def test_abandonment_loss_dissolved(self):
        """Test abandonment loss for dissolved LLC."""
        llc = LLC(
            name="Old Ventures LLC",
            status=EntityStatus.DISSOLVED,
            dissolution_date=date(2025, 6, 30),
            final_basis=Decimal("25000"),
        )

        loss = calculate_abandonment_loss(llc)
        assert loss == Decimal("25000")
        assert llc.abandonment_loss == Decimal("25000")

    def test_abandonment_loss_active(self):
        """Test no abandonment loss for active LLC."""
        llc = LLC(
            name="Active LLC",
            status=EntityStatus.ACTIVE,
            final_basis=Decimal("25000"),
        )

        loss = calculate_abandonment_loss(llc)
        assert loss == Decimal("0")

    def test_recommend_loss_treatment(self):
        """Test loss treatment recommendation."""
        llc = LLC(
            name="Closed LLC",
            status=EntityStatus.DISSOLVED,
            dissolution_date=date(2025, 6, 30),
            final_basis=Decimal("10000"),
        )

        result = recommend_loss_treatment(llc)

        assert result["applicable"]
        assert result["recommendation"] == "ABANDONMENT_LOSS"
        assert len(result["documentation_needed"]) > 0


class TestDeductionOptimizer:
    """Tests for deduction optimization."""

    def test_standard_deduction_mfj(self):
        """Test MFJ standard deduction."""
        deduction = calculate_standard_deduction("MFJ")
        assert deduction == Decimal("29200")

    def test_standard_deduction_single(self):
        """Test single standard deduction."""
        deduction = calculate_standard_deduction("S")
        assert deduction == Decimal("14600")

    def test_federal_tax_low_income(self):
        """Test federal tax for low income (10% bracket)."""
        tax = calculate_federal_tax(Decimal("20000"), "MFJ")
        # Should be in 10% bracket
        assert tax == Decimal("20000") * Decimal("0.10")

    def test_federal_tax_medium_income(self):
        """Test federal tax for medium income."""
        tax = calculate_federal_tax(Decimal("100000"), "MFJ")
        assert tax > Decimal("10000")

    def test_self_employment_tax(self):
        """Test self-employment tax calculation."""
        se_tax = calculate_self_employment_tax(Decimal("100000"))
        # SE tax should be approximately 15.3% of 92.35% of income
        expected_base = Decimal("100000") * Decimal("0.9235")
        expected_tax = expected_base * Decimal("0.153")
        assert abs(se_tax - expected_tax) < Decimal("100")  # Allow small variance

    def test_self_employment_tax_zero(self):
        """Test SE tax on zero income."""
        assert calculate_self_employment_tax(Decimal("0")) == Decimal("0")
        assert calculate_self_employment_tax(Decimal("-1000")) == Decimal("0")


class TestIntegration:
    """Integration tests for business logic."""

    def test_full_context_calculation(self):
        """Test full tax context calculation."""
        from tax_agent.models import W2Income, K1Income
        from tax_agent.logic.deduction_optimizer import full_tax_calculation

        ctx = TaxContext()
        ctx.filing_status = FilingStatus.MARRIED_FILING_JOINTLY

        # Add W-2 income
        ctx.w2_income.append(W2Income(
            employer_name="Big Corp",
            wages=Decimal("150000"),
            federal_tax_withheld=Decimal("25000"),
        ))

        # Add K-1 income
        ctx.k1_income.append(K1Income(
            entity_name="Side Business LLC",
            ordinary_income=Decimal("50000"),
        ))

        # Calculate
        result = full_tax_calculation(ctx)

        # Verify results
        assert ctx.total_income == Decimal("200000")
        assert ctx.federal_tax > Decimal("0")
        assert result["taxable_income"] > Decimal("0")
