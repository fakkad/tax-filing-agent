"""Document type classification for Tax Agent."""

import re
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

from tax_agent.config import DOCUMENT_PATTERNS


class DocumentType:
    """Document type constants."""
    W2 = "W-2"
    K1 = "K-1"
    INT_1099 = "1099-INT"
    DIV_1099 = "1099-DIV"
    NEC_1099 = "1099-NEC"
    B_1099 = "1099-B"
    MISC_1099 = "1099-MISC"
    K_1099 = "1099-K"
    QUICKBOOKS_PNL = "QuickBooks P&L"
    QUICKBOOKS_BS = "QuickBooks Balance Sheet"
    UNKNOWN = "Unknown"


def classify_document(file_path: Path) -> str:
    """
    Classify a document based on its content.

    Args:
        file_path: Path to the document file

    Returns:
        Document type string (e.g., "W-2", "K-1", "1099-INT")
    """
    suffix = file_path.suffix.lower()

    if suffix == ".pdf":
        return _classify_pdf(file_path)
    elif suffix in [".csv", ".xlsx", ".xls"]:
        return _classify_spreadsheet(file_path)
    else:
        return DocumentType.UNKNOWN


def _classify_pdf(file_path: Path) -> str:
    """
    Classify a PDF document by extracting and analyzing text.

    Args:
        file_path: Path to PDF file

    Returns:
        Document type string
    """
    try:
        doc = fitz.open(file_path)
        text = ""

        # Extract text from first few pages
        for page_num in range(min(3, len(doc))):
            page = doc[page_num]
            text += page.get_text()

        doc.close()

        # Normalize text for matching
        text_upper = text.upper()

        # Check against known patterns
        for doc_type, patterns in DOCUMENT_PATTERNS.items():
            for pattern in patterns:
                if pattern.upper() in text_upper:
                    return doc_type

        return DocumentType.UNKNOWN

    except Exception:
        return DocumentType.UNKNOWN


def _classify_spreadsheet(file_path: Path) -> str:
    """
    Classify a spreadsheet (CSV/Excel) based on content.

    Args:
        file_path: Path to spreadsheet file

    Returns:
        Document type string
    """
    try:
        import pandas as pd

        # Read first few rows
        if file_path.suffix.lower() == ".csv":
            df = pd.read_csv(file_path, nrows=20, header=None)
        else:
            df = pd.read_excel(file_path, nrows=20, header=None)

        # Convert to string for pattern matching
        content = df.to_string().upper()

        # Check for QuickBooks patterns
        if any(kw in content for kw in ["PROFIT AND LOSS", "PROFIT & LOSS", "P&L", "INCOME STATEMENT"]):
            return DocumentType.QUICKBOOKS_PNL

        if any(kw in content for kw in ["BALANCE SHEET", "ASSETS", "LIABILITIES", "EQUITY"]):
            return DocumentType.QUICKBOOKS_BS

        # Check for transaction export patterns
        if all(kw in content for kw in ["DATE", "AMOUNT"]):
            return DocumentType.QUICKBOOKS_PNL  # Treat as P&L

        return DocumentType.UNKNOWN

    except Exception:
        return DocumentType.UNKNOWN


def extract_entity_name_from_path(file_path: Path) -> Optional[str]:
    """
    Try to extract LLC/entity name from file path.

    Looks for patterns like:
    - Company Name - P&L.csv
    - LLC_Name_2025.pdf
    - [Entity] Balance Sheet.xlsx

    Args:
        file_path: Path to the file

    Returns:
        Entity name if found, None otherwise
    """
    filename = file_path.stem

    # Pattern: "Entity Name - Document Type"
    match = re.match(r"^(.+?)\s*[-_]\s*(P&L|Profit|Balance|K-1|W-2)", filename, re.I)
    if match:
        return match.group(1).strip()

    # Pattern: "[Entity Name] Document"
    match = re.match(r"^\[(.+?)\]", filename)
    if match:
        return match.group(1).strip()

    # Pattern: "Entity_Name_2025"
    match = re.match(r"^(.+?)_\d{4}", filename)
    if match:
        entity = match.group(1).replace("_", " ").strip()
        return entity

    return None


def get_document_metadata(file_path: Path) -> dict:
    """
    Extract metadata from a document file.

    Args:
        file_path: Path to the document

    Returns:
        Dictionary with document metadata
    """
    doc_type = classify_document(file_path)
    entity_name = extract_entity_name_from_path(file_path)

    metadata = {
        "file_path": str(file_path),
        "file_name": file_path.name,
        "document_type": doc_type,
        "entity_name": entity_name,
        "file_size": file_path.stat().st_size if file_path.exists() else 0,
    }

    if file_path.suffix.lower() == ".pdf":
        try:
            doc = fitz.open(file_path)
            metadata["page_count"] = len(doc)
            doc.close()
        except Exception:
            metadata["page_count"] = 0

    return metadata
