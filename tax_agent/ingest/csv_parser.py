"""CSV/Excel parsing for QuickBooks exports."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import pandas as pd
from dateutil import parser as date_parser

from tax_agent.config import SUPPORTED_CSV_EXTENSIONS
from tax_agent.ingest.classifier import (
    classify_document,
    DocumentType,
    extract_entity_name_from_path,
)
from tax_agent.models import TaxContext, LLC, Transaction
from tax_agent.models.entities import EntityStatus


def process_csv_documents(
    input_dir: Path,
    ctx: TaxContext,
    verbose: bool = False
) -> dict:
    """
    Process all CSV/Excel documents in a directory.

    Args:
        input_dir: Directory containing spreadsheet files
        ctx: TaxContext to populate with extracted data
        verbose: Enable verbose output

    Returns:
        Dictionary with processing results
    """
    results = {"total": 0, "success": 0, "failed": 0, "errors": []}

    # Find all spreadsheet files
    csv_files = []
    for ext in SUPPORTED_CSV_EXTENSIONS:
        csv_files.extend(input_dir.glob(f"**/*{ext}"))

    results["total"] = len(csv_files)

    for csv_path in csv_files:
        try:
            doc_type = classify_document(csv_path)
            entity_name = extract_entity_name_from_path(csv_path)

            if doc_type == DocumentType.QUICKBOOKS_PNL:
                transactions = load_quickbooks_pnl(csv_path, entity_name)
                if transactions:
                    ctx.transactions.extend(transactions)
                    ctx.processed_files.append(str(csv_path))

                    # Ensure LLC exists
                    if entity_name:
                        _ensure_llc_exists(ctx, entity_name, csv_path)

                    results["success"] += 1

            elif doc_type == DocumentType.QUICKBOOKS_BS:
                # Process balance sheet for asset detection
                assets = load_balance_sheet(csv_path, entity_name)
                if assets:
                    ctx.processed_files.append(str(csv_path))
                    results["success"] += 1

            else:
                # Try generic transaction parsing
                transactions = _parse_generic_transactions(csv_path, entity_name)
                if transactions:
                    ctx.transactions.extend(transactions)
                    ctx.processed_files.append(str(csv_path))
                    results["success"] += 1
                else:
                    ctx.add_data_quality_issue(
                        f"Could not parse spreadsheet: {csv_path.name}"
                    )
                    results["failed"] += 1

        except Exception as e:
            results["failed"] += 1
            results["errors"].append(f"{csv_path.name}: {str(e)}")
            ctx.add_data_quality_issue(f"Error processing {csv_path.name}: {str(e)}")

    return results


def _ensure_llc_exists(ctx: TaxContext, entity_name: str, source_file: Path):
    """Ensure an LLC exists in the context, create if not."""
    existing = ctx.get_llc_by_name(entity_name)
    if not existing:
        llc = LLC(
            name=entity_name,
            status=EntityStatus.ACTIVE,
            pnl_file=str(source_file),
        )
        ctx.llcs.append(llc)


def clean_quickbooks_headers(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """
    Clean QuickBooks export by finding the real header row.

    QuickBooks exports often have metadata rows before the actual data.

    Args:
        df: Raw DataFrame from CSV/Excel

    Returns:
        Tuple of (cleaned DataFrame, header row index)
    """
    # Common header column names in QuickBooks exports
    header_indicators = [
        "date", "transaction", "amount", "account", "category",
        "description", "memo", "type", "num", "name", "split",
        "debit", "credit", "balance"
    ]

    header_row = 0

    # Search first 20 rows for header
    for idx in range(min(20, len(df))):
        row = df.iloc[idx]
        row_str = " ".join(str(v).lower() for v in row.values if pd.notna(v))

        matches = sum(1 for indicator in header_indicators if indicator in row_str)
        if matches >= 2:  # At least 2 header-like columns
            header_row = idx
            break

    if header_row > 0:
        # Re-read with correct header
        new_df = df.iloc[header_row:].reset_index(drop=True)
        new_df.columns = new_df.iloc[0]
        new_df = new_df.iloc[1:].reset_index(drop=True)

        # Clean column names
        new_df.columns = [
            str(col).strip().lower().replace(" ", "_")
            for col in new_df.columns
        ]

        return new_df, header_row

    # Clean column names of original
    df.columns = [
        str(col).strip().lower().replace(" ", "_")
        for col in df.columns
    ]

    return df, 0


def _parse_amount(value) -> Decimal:
    """Parse a monetary value to Decimal."""
    if pd.isna(value):
        return Decimal("0")

    if isinstance(value, (int, float)):
        return Decimal(str(value))

    text = str(value).strip()
    # Remove currency symbols and commas
    cleaned = re.sub(r"[$,\s]", "", text)

    # Handle parentheses for negative
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]

    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0")


def _parse_date(value) -> Optional[datetime]:
    """Parse a date value."""
    if pd.isna(value):
        return None

    if isinstance(value, datetime):
        return value

    try:
        return date_parser.parse(str(value))
    except (ValueError, TypeError):
        return None


def load_quickbooks_pnl(
    csv_path: Path,
    entity_name: Optional[str] = None
) -> list[Transaction]:
    """
    Load a QuickBooks Profit & Loss or transaction export.

    Args:
        csv_path: Path to CSV/Excel file
        entity_name: Entity to associate transactions with

    Returns:
        List of Transaction objects
    """
    transactions = []

    try:
        # Load file
        if csv_path.suffix.lower() == ".csv":
            df = pd.read_csv(csv_path, header=None)
        else:
            df = pd.read_excel(csv_path, header=None)

        # Clean headers
        df, header_row = clean_quickbooks_headers(df)

        if df.empty:
            return transactions

        # Find relevant columns
        date_cols = [c for c in df.columns if "date" in str(c).lower()]
        amount_cols = [c for c in df.columns if any(
            kw in str(c).lower() for kw in ["amount", "debit", "credit", "total"]
        )]
        desc_cols = [c for c in df.columns if any(
            kw in str(c).lower() for kw in ["description", "memo", "name", "transaction"]
        )]
        category_cols = [c for c in df.columns if any(
            kw in str(c).lower() for kw in ["category", "account", "type", "class"]
        )]

        date_col = date_cols[0] if date_cols else None
        amount_col = amount_cols[0] if amount_cols else None
        desc_col = desc_cols[0] if desc_cols else None
        category_col = category_cols[0] if category_cols else None

        if not amount_col:
            return transactions

        # Process rows
        for idx, row in df.iterrows():
            amount = _parse_amount(row.get(amount_col))
            if amount == 0:
                continue

            tx_date = _parse_date(row.get(date_col)) if date_col else None
            description = str(row.get(desc_col, "")).strip() if desc_col else ""
            category = str(row.get(category_col, "")).strip() if category_col else ""

            tx = Transaction(
                date=tx_date.date() if tx_date else None,
                description=description,
                amount=amount,
                category=category,
                entity=entity_name or "",
                source_file=str(csv_path),
                row_number=idx + header_row + 2,  # Excel-style row number
            )
            transactions.append(tx)

    except Exception:
        pass

    return transactions


def load_balance_sheet(
    csv_path: Path,
    entity_name: Optional[str] = None
) -> list[dict]:
    """
    Load a QuickBooks Balance Sheet export.

    Args:
        csv_path: Path to CSV/Excel file
        entity_name: Entity name

    Returns:
        List of asset/liability dictionaries
    """
    items = []

    try:
        # Load file
        if csv_path.suffix.lower() == ".csv":
            df = pd.read_csv(csv_path, header=None)
        else:
            df = pd.read_excel(csv_path, header=None)

        # Clean headers
        df, _ = clean_quickbooks_headers(df)

        if df.empty:
            return items

        # Find relevant columns
        account_cols = [c for c in df.columns if any(
            kw in str(c).lower() for kw in ["account", "name", "description"]
        )]
        amount_cols = [c for c in df.columns if any(
            kw in str(c).lower() for kw in ["amount", "balance", "total"]
        )]

        account_col = account_cols[0] if account_cols else None
        amount_col = amount_cols[0] if amount_cols else None

        if not amount_col:
            return items

        current_section = ""

        for _, row in df.iterrows():
            account = str(row.get(account_col, "")).strip() if account_col else ""
            amount = _parse_amount(row.get(amount_col))

            # Track section (Assets, Liabilities, Equity)
            if "asset" in account.lower():
                current_section = "Assets"
            elif "liabilit" in account.lower():
                current_section = "Liabilities"
            elif "equity" in account.lower():
                current_section = "Equity"

            if amount != 0 and account:
                items.append({
                    "account": account,
                    "amount": amount,
                    "section": current_section,
                    "entity": entity_name,
                    "source_file": str(csv_path),
                })

    except Exception:
        pass

    return items


def _parse_generic_transactions(
    csv_path: Path,
    entity_name: Optional[str] = None
) -> list[Transaction]:
    """
    Attempt to parse any CSV as a transaction list.

    Args:
        csv_path: Path to CSV file
        entity_name: Entity name

    Returns:
        List of Transaction objects
    """
    transactions = []

    try:
        if csv_path.suffix.lower() == ".csv":
            df = pd.read_csv(csv_path)
        else:
            df = pd.read_excel(csv_path)

        # Standardize column names
        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]

        # Find date, amount, description columns
        date_col = None
        amount_col = None
        desc_col = None

        for col in df.columns:
            if "date" in col and date_col is None:
                date_col = col
            if any(kw in col for kw in ["amount", "value", "total"]) and amount_col is None:
                amount_col = col
            if any(kw in col for kw in ["desc", "memo", "name"]) and desc_col is None:
                desc_col = col

        if not amount_col:
            return transactions

        for idx, row in df.iterrows():
            amount = _parse_amount(row.get(amount_col))
            if amount == 0:
                continue

            tx_date = _parse_date(row.get(date_col)) if date_col else None
            description = str(row.get(desc_col, "")).strip() if desc_col else ""

            tx = Transaction(
                date=tx_date.date() if tx_date else None,
                description=description,
                amount=amount,
                category="",
                entity=entity_name or "",
                source_file=str(csv_path),
                row_number=idx + 2,
            )
            transactions.append(tx)

    except Exception:
        pass

    return transactions


def map_entity(df: pd.DataFrame, entity_name: str) -> pd.DataFrame:
    """
    Add entity column to DataFrame.

    Args:
        df: Transaction DataFrame
        entity_name: Entity name to associate

    Returns:
        DataFrame with entity column added
    """
    df = df.copy()
    df["entity"] = entity_name
    return df
