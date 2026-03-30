"""Tests for document ingestion module."""

import pytest
from decimal import Decimal
from pathlib import Path
from datetime import date

from tax_agent.models import TaxContext, W2Income, K1Income, Transaction
from tax_agent.ingest.classifier import classify_document, DocumentType
from tax_agent.ingest.csv_parser import clean_quickbooks_headers, _parse_amount


class TestClassifier:
    """Tests for document classifier."""

    def test_classify_unknown_file(self, tmp_path):
        """Test classification of unknown file type."""
        # Create a random text file
        test_file = tmp_path / "random.txt"
        test_file.write_text("This is just random text")

        result = classify_document(test_file)
        assert result == DocumentType.UNKNOWN

    def test_classify_nonexistent_file(self, tmp_path):
        """Test classification of non-existent file."""
        result = classify_document(tmp_path / "nonexistent.pdf")
        assert result == DocumentType.UNKNOWN


class TestCSVParser:
    """Tests for CSV parser."""

    def test_parse_amount_basic(self):
        """Test basic amount parsing."""
        assert _parse_amount("100.00") == Decimal("100.00")
        assert _parse_amount("1,234.56") == Decimal("1234.56")
        assert _parse_amount("$500.00") == Decimal("500.00")

    def test_parse_amount_negative(self):
        """Test negative amount parsing."""
        assert _parse_amount("(100.00)") == Decimal("-100.00")
        assert _parse_amount("-50.00") == Decimal("-50.00")

    def test_parse_amount_empty(self):
        """Test empty/null amount parsing."""
        assert _parse_amount("") == Decimal("0")
        assert _parse_amount(None) == Decimal("0")

    def test_parse_amount_numeric(self):
        """Test numeric input parsing."""
        assert _parse_amount(100) == Decimal("100")
        assert _parse_amount(99.99) == Decimal("99.99")


class TestTaxContext:
    """Tests for TaxContext model."""

    def test_create_empty_context(self):
        """Test creating empty tax context."""
        ctx = TaxContext()
        assert ctx.tax_year == 2025
        assert len(ctx.w2_income) == 0
        assert len(ctx.llcs) == 0

    def test_add_w2_income(self):
        """Test adding W-2 income to context."""
        ctx = TaxContext()

        w2 = W2Income(
            employer_name="Test Corp",
            wages=Decimal("100000"),
            federal_tax_withheld=Decimal("15000"),
        )
        ctx.w2_income.append(w2)

        assert len(ctx.w2_income) == 1
        assert ctx.w2_income[0].employer_name == "Test Corp"

    def test_calculate_totals(self):
        """Test total calculations."""
        ctx = TaxContext()

        # Add W-2 income
        ctx.w2_income.append(W2Income(
            employer_name="Employer 1",
            wages=Decimal("75000"),
            federal_tax_withheld=Decimal("10000"),
        ))
        ctx.w2_income.append(W2Income(
            employer_name="Employer 2",
            wages=Decimal("25000"),
            federal_tax_withheld=Decimal("3000"),
        ))

        ctx.calculate_totals()

        assert ctx.total_w2_wages == Decimal("100000")
        assert ctx.federal_tax_withheld == Decimal("13000")

    def test_get_dissolved_llcs(self):
        """Test getting dissolved LLCs."""
        from tax_agent.models import LLC
        from tax_agent.models.entities import EntityStatus

        ctx = TaxContext()

        ctx.llcs.append(LLC(name="Active LLC", status=EntityStatus.ACTIVE))
        ctx.llcs.append(LLC(name="Dissolved LLC", status=EntityStatus.DISSOLVED))

        dissolved = ctx.get_dissolved_llcs()
        assert len(dissolved) == 1
        assert dissolved[0].name == "Dissolved LLC"


class TestTransaction:
    """Tests for Transaction model."""

    def test_create_transaction(self):
        """Test creating a transaction."""
        tx = Transaction(
            date=date(2025, 6, 15),
            description="Office supplies",
            amount=Decimal("-150.00"),
            category="Office Expenses",
        )

        assert tx.date == date(2025, 6, 15)
        assert tx.amount == Decimal("-150.00")

    def test_transaction_amount_conversion(self):
        """Test amount is converted to Decimal."""
        tx = Transaction(
            date=date(2025, 1, 1),
            description="Test",
            amount=100.50,  # Float input
        )

        assert isinstance(tx.amount, Decimal)
        assert tx.amount == Decimal("100.5")
