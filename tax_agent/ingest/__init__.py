"""Document ingestion module for Tax Agent."""

from tax_agent.ingest.pdf_parser import (
    process_pdf_documents,
    extract_w2,
    extract_k1,
    extract_1099_int,
    extract_1099_div,
    extract_1099_nec,
)
from tax_agent.ingest.csv_parser import (
    process_csv_documents,
    load_quickbooks_pnl,
    load_balance_sheet,
)
from tax_agent.ingest.classifier import classify_document
from tax_agent.ingest.manifest import generate_manifest, load_context_from_manifest

__all__ = [
    "process_pdf_documents",
    "extract_w2",
    "extract_k1",
    "extract_1099_int",
    "extract_1099_div",
    "extract_1099_nec",
    "process_csv_documents",
    "load_quickbooks_pnl",
    "load_balance_sheet",
    "classify_document",
    "generate_manifest",
    "load_context_from_manifest",
]
