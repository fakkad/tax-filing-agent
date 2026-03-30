"""PDF parsing for tax documents (W-2, K-1, 1099s)."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

from tax_agent.config import SUPPORTED_PDF_EXTENSIONS
from tax_agent.ingest.classifier import classify_document, DocumentType
from tax_agent.models import TaxContext, W2Income, K1Income, Interest1099, Dividend1099, NEC1099


def process_pdf_documents(
    input_dir: Path,
    ctx: TaxContext,
    verbose: bool = False
) -> dict:
    """
    Process all PDF documents in a directory.

    Args:
        input_dir: Directory containing PDF files
        ctx: TaxContext to populate with extracted data
        verbose: Enable verbose output

    Returns:
        Dictionary with processing results
    """
    results = {"total": 0, "success": 0, "failed": 0, "errors": []}

    pdf_files = list(input_dir.glob("**/*.pdf"))
    results["total"] = len(pdf_files)

    for pdf_path in pdf_files:
        try:
            doc_type = classify_document(pdf_path)

            if doc_type == DocumentType.W2:
                w2 = extract_w2(pdf_path)
                if w2:
                    ctx.w2_income.append(w2)
                    ctx.processed_files.append(str(pdf_path))
                    results["success"] += 1

            elif doc_type == DocumentType.K1:
                k1 = extract_k1(pdf_path)
                if k1:
                    ctx.k1_income.append(k1)
                    ctx.processed_files.append(str(pdf_path))
                    results["success"] += 1

            elif doc_type == DocumentType.INT_1099:
                int_1099 = extract_1099_int(pdf_path)
                if int_1099:
                    ctx.interest_1099s.append(int_1099)
                    ctx.processed_files.append(str(pdf_path))
                    results["success"] += 1

            elif doc_type == DocumentType.DIV_1099:
                div_1099 = extract_1099_div(pdf_path)
                if div_1099:
                    ctx.dividend_1099s.append(div_1099)
                    ctx.processed_files.append(str(pdf_path))
                    results["success"] += 1

            elif doc_type == DocumentType.NEC_1099:
                nec_1099 = extract_1099_nec(pdf_path)
                if nec_1099:
                    ctx.nec_1099s.append(nec_1099)
                    ctx.processed_files.append(str(pdf_path))
                    results["success"] += 1

            else:
                # Unknown document type
                ctx.add_data_quality_issue(
                    f"Could not classify PDF: {pdf_path.name}"
                )
                results["failed"] += 1

        except Exception as e:
            results["failed"] += 1
            results["errors"].append(f"{pdf_path.name}: {str(e)}")
            ctx.add_data_quality_issue(f"Error processing {pdf_path.name}: {str(e)}")

    return results


def _parse_amount(text: str) -> Decimal:
    """Parse a monetary amount from text."""
    if not text:
        return Decimal("0")

    # Remove common formatting
    cleaned = text.replace("$", "").replace(",", "").replace(" ", "").strip()

    # Handle parentheses for negative numbers
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]

    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0")


def _extract_text_near_label(text: str, label: str, max_distance: int = 100) -> str:
    """
    Extract text that appears near a label.

    Args:
        text: Full document text
        label: Label to search for
        max_distance: Maximum characters to look ahead

    Returns:
        Extracted value or empty string
    """
    pattern = re.compile(
        rf"{re.escape(label)}\s*[:\.]?\s*\$?([\d,]+\.?\d*)",
        re.IGNORECASE
    )
    match = pattern.search(text)
    if match:
        return match.group(1)
    return ""


def _extract_box_value(text: str, box_patterns: list[str]) -> str:
    """
    Extract value for a form box using multiple patterns.

    Args:
        text: Document text
        box_patterns: List of patterns to try

    Returns:
        Extracted value or empty string
    """
    for pattern in box_patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).strip()
    return ""


def extract_w2(pdf_path: Path) -> Optional[W2Income]:
    """
    Extract W-2 data from a PDF.

    Args:
        pdf_path: Path to W-2 PDF

    Returns:
        W2Income object or None if extraction fails
    """
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()

        w2 = W2Income(
            employer_name="",
            source_file=str(pdf_path)
        )

        # Extract employer name (Box c)
        employer_patterns = [
            r"employer.*?name.*?address.*?\n(.+?)\n",
            r"c\s+employer.*?\n(.+?)\n",
            r"employer\s*[:\s]+(.+?)\n",
        ]
        employer = _extract_box_value(text, employer_patterns)
        if employer:
            # Take first line as employer name
            w2.employer_name = employer.split("\n")[0].strip()

        # Extract employer EIN (Box b)
        ein_patterns = [
            r"employer.*?identification.*?number.*?(\d{2}[-\s]?\d{7})",
            r"EIN[:\s]+(\d{2}[-\s]?\d{7})",
            r"b\s+.*?(\d{2}-\d{7})",
        ]
        ein = _extract_box_value(text, ein_patterns)
        if ein:
            w2.employer_ein = ein.replace(" ", "-")

        # Box 1: Wages, tips, other compensation
        w2.wages = _parse_amount(_extract_text_near_label(text, "Wages"))
        if w2.wages == 0:
            w2.wages = _parse_amount(_extract_text_near_label(text, "Box 1"))

        # Box 2: Federal income tax withheld
        w2.federal_tax_withheld = _parse_amount(
            _extract_text_near_label(text, "Federal income tax withheld")
        )
        if w2.federal_tax_withheld == 0:
            w2.federal_tax_withheld = _parse_amount(
                _extract_text_near_label(text, "Box 2")
            )

        # Box 3: Social security wages
        w2.social_security_wages = _parse_amount(
            _extract_text_near_label(text, "Social security wages")
        )

        # Box 4: Social security tax withheld
        w2.social_security_tax = _parse_amount(
            _extract_text_near_label(text, "Social security tax")
        )

        # Box 5: Medicare wages
        w2.medicare_wages = _parse_amount(
            _extract_text_near_label(text, "Medicare wages")
        )

        # Box 6: Medicare tax withheld
        w2.medicare_tax = _parse_amount(
            _extract_text_near_label(text, "Medicare tax")
        )

        # Box 15: State
        state_patterns = [
            r"15\s+State\s+([A-Z]{2})",
            r"State\s+([A-Z]{2})\s+",
        ]
        state = _extract_box_value(text, state_patterns)
        if state and len(state) == 2:
            w2.state = state.upper()

        # Box 16: State wages
        w2.state_wages = _parse_amount(
            _extract_text_near_label(text, "State wages")
        )

        # Box 17: State income tax
        w2.state_tax_withheld = _parse_amount(
            _extract_text_near_label(text, "State income tax")
        )

        return w2

    except Exception:
        return None


def extract_k1(pdf_path: Path) -> Optional[K1Income]:
    """
    Extract Schedule K-1 data from a PDF.

    Args:
        pdf_path: Path to K-1 PDF

    Returns:
        K1Income object or None if extraction fails
    """
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()

        k1 = K1Income(
            entity_name="",
            source_file=str(pdf_path)
        )

        # Extract partnership/S-Corp name
        name_patterns = [
            r"partnership.*?name.*?\n(.+?)\n",
            r"A\s+partnership.*?\n(.+?)\n",
            r"S corporation.*?name.*?\n(.+?)\n",
        ]
        name = _extract_box_value(text, name_patterns)
        if name:
            k1.entity_name = name.strip()

        # Extract EIN
        ein_patterns = [
            r"B\s+.*?EIN.*?(\d{2}[-\s]?\d{7})",
            r"employer.*?identification.*?(\d{2}[-\s]?\d{7})",
        ]
        ein = _extract_box_value(text, ein_patterns)
        if ein:
            k1.entity_ein = ein.replace(" ", "-")

        # Determine entity type
        if "S CORPORATION" in text.upper() or "FORM 1120-S" in text.upper():
            k1.entity_type = "S-Corp"
        else:
            k1.entity_type = "Partnership"

        # Box 1: Ordinary business income (loss)
        k1.ordinary_income = _parse_amount(
            _extract_text_near_label(text, "Ordinary business income")
        )
        if k1.ordinary_income == 0:
            k1.ordinary_income = _parse_amount(
                _extract_text_near_label(text, "1 Ordinary")
            )

        # Box 2: Net rental real estate income (loss)
        k1.net_rental_income = _parse_amount(
            _extract_text_near_label(text, "Net rental real estate")
        )

        # Box 4: Guaranteed payments
        k1.guaranteed_payments = _parse_amount(
            _extract_text_near_label(text, "Guaranteed payments")
        )

        # Box 5: Interest income
        k1.interest_income = _parse_amount(
            _extract_text_near_label(text, "Interest income")
        )

        # Box 6a: Ordinary dividends
        k1.dividends = _parse_amount(
            _extract_text_near_label(text, "Ordinary dividends")
        )

        # Box 6b: Qualified dividends
        k1.qualified_dividends = _parse_amount(
            _extract_text_near_label(text, "Qualified dividends")
        )

        # Box 8: Net short-term capital gain
        k1.net_short_term_capital_gain = _parse_amount(
            _extract_text_near_label(text, "short-term capital gain")
        )

        # Box 9a: Net long-term capital gain
        k1.net_long_term_capital_gain = _parse_amount(
            _extract_text_near_label(text, "long-term capital gain")
        )

        # Box 12: Section 179 deduction
        k1.section_179_deduction = _parse_amount(
            _extract_text_near_label(text, "Section 179")
        )

        # Box 14: Self-employment earnings
        k1.self_employment_earnings = _parse_amount(
            _extract_text_near_label(text, "Self-employment")
        )

        # Box 19: Distributions
        k1.distributions = _parse_amount(
            _extract_text_near_label(text, "Distributions")
        )

        return k1

    except Exception:
        return None


def extract_1099_int(pdf_path: Path) -> Optional[Interest1099]:
    """
    Extract 1099-INT data from a PDF.

    Args:
        pdf_path: Path to 1099-INT PDF

    Returns:
        Interest1099 object or None if extraction fails
    """
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()

        int_1099 = Interest1099(
            payer_name="",
            source_file=str(pdf_path)
        )

        # Extract payer name
        payer_patterns = [
            r"payer.*?name.*?\n(.+?)\n",
            r"PAYER'S name.*?\n(.+?)\n",
        ]
        payer = _extract_box_value(text, payer_patterns)
        if payer:
            int_1099.payer_name = payer.strip()

        # Box 1: Interest income
        int_1099.interest_income = _parse_amount(
            _extract_text_near_label(text, "Interest income")
        )
        if int_1099.interest_income == 0:
            int_1099.interest_income = _parse_amount(
                _extract_text_near_label(text, "Box 1")
            )

        # Box 2: Early withdrawal penalty
        int_1099.early_withdrawal_penalty = _parse_amount(
            _extract_text_near_label(text, "Early withdrawal penalty")
        )

        # Box 3: Interest on U.S. Savings Bonds
        int_1099.interest_on_savings_bonds = _parse_amount(
            _extract_text_near_label(text, "savings bonds")
        )

        # Box 4: Federal income tax withheld
        int_1099.federal_tax_withheld = _parse_amount(
            _extract_text_near_label(text, "Federal income tax withheld")
        )

        # Box 8: Tax-exempt interest
        int_1099.tax_exempt_interest = _parse_amount(
            _extract_text_near_label(text, "Tax-exempt interest")
        )

        return int_1099

    except Exception:
        return None


def extract_1099_div(pdf_path: Path) -> Optional[Dividend1099]:
    """
    Extract 1099-DIV data from a PDF.

    Args:
        pdf_path: Path to 1099-DIV PDF

    Returns:
        Dividend1099 object or None if extraction fails
    """
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()

        div_1099 = Dividend1099(
            payer_name="",
            source_file=str(pdf_path)
        )

        # Extract payer name
        payer_patterns = [
            r"payer.*?name.*?\n(.+?)\n",
            r"PAYER'S name.*?\n(.+?)\n",
        ]
        payer = _extract_box_value(text, payer_patterns)
        if payer:
            div_1099.payer_name = payer.strip()

        # Box 1a: Total ordinary dividends
        div_1099.total_ordinary_dividends = _parse_amount(
            _extract_text_near_label(text, "Total ordinary dividends")
        )
        if div_1099.total_ordinary_dividends == 0:
            div_1099.total_ordinary_dividends = _parse_amount(
                _extract_text_near_label(text, "1a")
            )

        # Box 1b: Qualified dividends
        div_1099.qualified_dividends = _parse_amount(
            _extract_text_near_label(text, "Qualified dividends")
        )

        # Box 2a: Total capital gain distributions
        div_1099.total_capital_gain = _parse_amount(
            _extract_text_near_label(text, "Total capital gain")
        )

        # Box 3: Nondividend distributions
        div_1099.nondividend_distributions = _parse_amount(
            _extract_text_near_label(text, "Nondividend distributions")
        )

        # Box 4: Federal income tax withheld
        div_1099.federal_tax_withheld = _parse_amount(
            _extract_text_near_label(text, "Federal income tax withheld")
        )

        # Box 7: Foreign tax paid
        div_1099.foreign_tax_paid = _parse_amount(
            _extract_text_near_label(text, "Foreign tax paid")
        )

        return div_1099

    except Exception:
        return None


def extract_1099_nec(pdf_path: Path) -> Optional[NEC1099]:
    """
    Extract 1099-NEC data from a PDF.

    Args:
        pdf_path: Path to 1099-NEC PDF

    Returns:
        NEC1099 object or None if extraction fails
    """
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()

        nec_1099 = NEC1099(
            payer_name="",
            source_file=str(pdf_path)
        )

        # Extract payer name
        payer_patterns = [
            r"payer.*?name.*?\n(.+?)\n",
            r"PAYER'S name.*?\n(.+?)\n",
        ]
        payer = _extract_box_value(text, payer_patterns)
        if payer:
            nec_1099.payer_name = payer.strip()

        # Box 1: Nonemployee compensation
        nec_1099.nonemployee_compensation = _parse_amount(
            _extract_text_near_label(text, "Nonemployee compensation")
        )
        if nec_1099.nonemployee_compensation == 0:
            nec_1099.nonemployee_compensation = _parse_amount(
                _extract_text_near_label(text, "Box 1")
            )

        # Box 4: Federal income tax withheld
        nec_1099.federal_tax_withheld = _parse_amount(
            _extract_text_near_label(text, "Federal income tax withheld")
        )

        # Box 5: State tax withheld
        nec_1099.state_tax_withheld = _parse_amount(
            _extract_text_near_label(text, "State tax withheld")
        )

        # Box 6: State
        state_patterns = [r"State\s+([A-Z]{2})"]
        state = _extract_box_value(text, state_patterns)
        if state and len(state) == 2:
            nec_1099.state = state.upper()

        return nec_1099

    except Exception:
        return None


def get_form_fields(pdf_path: Path) -> list[dict]:
    """
    List all form fields in a PDF (for form filling).

    Args:
        pdf_path: Path to PDF form

    Returns:
        List of field dictionaries with name, type, and value
    """
    fields = []
    try:
        doc = fitz.open(pdf_path)
        for page in doc:
            widgets = page.widgets()
            if widgets:
                for widget in widgets:
                    fields.append({
                        "name": widget.field_name,
                        "type": widget.field_type_string,
                        "value": widget.field_value,
                        "rect": list(widget.rect),
                        "page": page.number,
                    })
        doc.close()
    except Exception:
        pass

    return fields
