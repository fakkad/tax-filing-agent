"""Main orchestrator for the tax summary generator."""

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from tax_agent.summary.scanner import (
    scan_directories,
    load_state,
    save_state,
    classify_changes,
)
from tax_agent.summary.parsers import parse_document, classify_document
from tax_agent.summary.home_office import calculate_home_office
from tax_agent.summary.formatter import generate_markdown
from tax_agent.taxpayer_config import (
    TAXPAYER_FULL,
    SPOUSE_FULL,
    HOME_OFFICE_UTILITIES,
    STANDING_OPEN_QUESTIONS,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).parent.parent.parent
DESKTOP = Path.home() / "Desktop"

SCAN_DIRS = [
    PROJECT_ROOT / "Tax Documents",
    PROJECT_ROOT / "Business Expenses",
    DESKTOP / "Tax Documents",
]

OUTPUT_PATH = PROJECT_ROOT / "output" / "TAX_SUMMARY_2025.md"
STATE_PATH = PROJECT_ROOT / "output" / "summary_state.json"
DATA_PATH = PROJECT_ROOT / "output" / "summary_data.json"


# ---------------------------------------------------------------------------
# Decimal JSON serialization
# ---------------------------------------------------------------------------

class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


def _dec(v) -> Decimal:
    try:
        return Decimal(str(v))
    except Exception:
        return Decimal("0")


# ---------------------------------------------------------------------------
# Data aggregation
# ---------------------------------------------------------------------------

def _aggregate_parsed_documents(parsed: dict[str, dict]) -> dict:
    """
    Build the tax_data dict from all parsed document results.
    """
    income_taxpayer = {"w2": [], "nec_1099": [], "ira_distributions": []}
    income_spouse = {"w2": [], "nec_1099": [], "ira_distributions": []}
    cc_transactions = []
    brokerage_1099s = []
    capital_gains_xls = []
    rollover_1099s = []
    interest_supplemental = []
    interest_1099s = []       # standalone 1099-INT (banks, HYSA)
    income_1099k = []         # 1099-K (Airbnb, Stripe, PayPal)
    income_1099misc = []      # 1099-MISC (Coinbase staking, royalties)
    mortgage_1098 = []        # 1098 (mortgage interest)
    k1_partnerships = []
    open_questions = []

    for path, result in parsed.items():
        if not result:
            continue
        doc_type = result.get("type", "UNKNOWN")

        if doc_type in ("W2", "W2_GUSTO", "W2_ADP"):
            person = result.get("person", "unknown")
            if person == "taxpayer":
                income_taxpayer["w2"].append(result)
            elif person == "spouse":
                income_spouse["w2"].append(result)
            else:
                open_questions.append(
                    f"W-2 from `{Path(path).name}` could not be attributed to taxpayer or spouse — review manually."
                )

        elif doc_type == "1099_NEC":
            person = result.get("person", "unknown")
            comp = result.get("nonemployee_compensation", Decimal("0"))
            if person == "taxpayer":
                income_taxpayer["nec_1099"].append(result)
            elif person == "spouse":
                income_spouse["nec_1099"].append(result)
            else:
                open_questions.append(
                    f"1099-NEC from `{Path(path).name}` (amount: ${comp}) — person unknown, review manually."
                )

        elif doc_type == "1099_R":
            is_rollover = result.get("is_rollover", False)
            person = result.get("person", "unknown")
            if is_rollover:
                rollover_1099s.append(result)
            else:
                if person == "taxpayer":
                    income_taxpayer["ira_distributions"].append(result)
                else:
                    open_questions.append(
                        f"1099-R from `{Path(path).name}` — person unknown, review manually."
                    )

        elif doc_type == "CC_CHASE_UNITED":
            txs = result.get("transactions", [])
            cc_transactions.extend(txs)

        elif doc_type == "WEALTHFRONT_1099":
            brokerage_1099s.append(result)

        elif doc_type == "WEALTHFRONT_XLS":
            if "error" not in result:
                capital_gains_xls.append(result)

        elif doc_type == "1099_CONSOLIDATED":
            brokerage_1099s.append(result)

        elif doc_type == "1099_INT":
            interest_1099s.append(result)

        elif doc_type == "1099_K":
            income_1099k.append(result)

        elif doc_type == "1099_MISC":
            income_1099misc.append(result)

        elif doc_type == "1098":
            mortgage_1098.append(result)

        elif doc_type == "1099_INT_SUPP":
            interest_supplemental.append(result)

        elif doc_type == "K1_1065":
            partnerships = result.get("partnerships", [])
            k1_partnerships.extend(partnerships)

        elif doc_type == "UNKNOWN":
            open_questions.append(
                f"`{Path(path).name}` — could not classify document type. Manual review needed."
            )

        elif doc_type == "ERROR":
            open_questions.append(
                f"`{Path(path).name}` — parse error: {result.get('error', '?')}"
            )

    # Sort CC transactions by source (month) then date
    cc_transactions.sort(key=lambda t: (t.get("source", ""), t.get("date", "")))

    # Home office calculation
    home_office = calculate_home_office(HOME_OFFICE_UTILITIES)

    # Standing open questions from config
    if not income_spouse["w2"] and not income_spouse["nec_1099"]:
        open_questions.append(
            f"{SPOUSE_FULL}'s income documents not found or not parseable. "
            "If spouse has income, add documents to Tax Documents/ and re-run."
        )

    # Add user-defined standing open questions
    open_questions.extend(STANDING_OPEN_QUESTIONS)

    return {
        "income_taxpayer": income_taxpayer,
        "income_spouse": income_spouse,
        "business_expenses": {
            "credit_card_transactions": cc_transactions,
        },
        "home_office": home_office,
        "investments": {
            "brokerage_1099s": brokerage_1099s,
            "capital_gains_xls": capital_gains_xls,
            "rollover_1099s": rollover_1099s,
            "interest_supplemental": interest_supplemental,
        },
        "interest_1099s": interest_1099s,
        "income_1099k": income_1099k,
        "income_1099misc": income_1099misc,
        "mortgage_1098": mortgage_1098,
        "k1_partnerships": k1_partnerships,
        "_open_questions": open_questions,
    }


# ---------------------------------------------------------------------------
# Build document registry entry
# ---------------------------------------------------------------------------

def _registry_entry(path: str, file_info: dict, result: dict, parsed_at: str) -> dict:
    doc_type = result.get("type", "UNKNOWN") if result else "UNKNOWN"

    # What data did this document contribute?
    contributed_parts = []
    if result:
        dt = doc_type
        if dt in ("W2", "W2_GUSTO", "W2_ADP"):
            wages = _dec(result.get("wages", 0))
            employer = result.get("employer", "?")
            contributed_parts.append(f"W-2 wages {employer}: ${wages:,.2f}")
        elif dt == "CC_CHASE_UNITED":
            txs = result.get("transactions", [])
            total = sum(_dec(t.get("amount", 0)) for t in txs)
            contributed_parts.append(f"{len(txs)} CC transactions, total ${total:,.2f}")
        elif dt == "WEALTHFRONT_1099":
            interest = _dec(result.get("interest_income", 0))
            div = _dec(result.get("total_ordinary_dividends", 0))
            if interest:
                contributed_parts.append(f"Interest ${interest:,.2f}")
            if div:
                contributed_parts.append(f"Dividends ${div:,.2f}")
        elif dt == "WEALTHFRONT_XLS":
            net = _dec(result.get("net_total", 0))
            contributed_parts.append(f"Capital gains net ${net:,.2f}")
        elif dt == "RENT_STATEMENT":
            contributed_parts.append(f"Rent data — home office calculation")
        elif dt == "1099_NEC":
            comp = _dec(result.get("nonemployee_compensation", 0))
            contributed_parts.append(f"NEC compensation ${comp:,.2f}")
        elif dt == "1099_R":
            gross = _dec(result.get("gross_distribution", 0))
            is_rollover = result.get("is_rollover", False)
            contributed_parts.append(
                f"{'Rollover' if is_rollover else 'Distribution'} ${gross:,.2f}"
            )
        elif dt == "1099_INT_SUPP":
            contributed_parts.append("Accrued interest paid data")
        elif dt == "1099_INT":
            interest = _dec(result.get("interest_income", 0))
            contributed_parts.append(f"Interest income ${interest:,.2f}")
        elif dt == "1099_K":
            gross = _dec(result.get("gross_amount", 0))
            filer = result.get("filer", "")
            contributed_parts.append(f"1099-K gross {filer}: ${gross:,.2f}")
        elif dt == "1099_MISC":
            other = _dec(result.get("other_income", 0))
            rents = _dec(result.get("rents", 0))
            amt = other or rents
            contributed_parts.append(f"1099-MISC income: ${amt:,.2f}")
        elif dt == "1099_CONSOLIDATED":
            interest = _dec(result.get("interest_income", 0))
            div = _dec(result.get("total_ordinary_dividends", 0))
            broker = result.get("broker", "")
            parts = []
            if interest:
                parts.append(f"Interest ${interest:,.2f}")
            if div:
                parts.append(f"Dividends ${div:,.2f}")
            contributed_parts.append(f"{broker}: " + (", ".join(parts) if parts else "consolidated 1099"))
        elif dt == "1098":
            interest = _dec(result.get("mortgage_interest", 0))
            contributed_parts.append(f"Mortgage interest ${interest:,.2f}")
        elif dt == "K1_1065":
            partnerships = result.get("partnerships", [])
            for p in partnerships:
                pname = p.get("partnership_name", "Unknown")
                contributed_parts.append(f"K-1: {pname}")
        elif dt == "1095_B":
            contributed_parts.append("Health coverage confirmation")
        elif dt == "UNKNOWN":
            contributed_parts.append("Unrecognized — manual review needed")

    return {
        "path": path,
        "name": file_info.get("name", Path(path).name),
        "doc_type": doc_type,
        "checksum": file_info.get("checksum", "?"),
        "mtime": file_info.get("mtime", 0),
        "size": file_info.get("size", 0),
        "parsed_at": parsed_at,
        "contributed": "; ".join(contributed_parts) if contributed_parts else "—",
    }


# ---------------------------------------------------------------------------
# JSON cache restoration
# ---------------------------------------------------------------------------

_DECIMAL_FIELDS = {
    "wages", "federal_withheld", "ss_wages", "ss_tax", "medicare_wages",
    "medicare_tax", "state_wages", "state_withheld", "sdi",
    "interest_income", "total_ordinary_dividends", "qualified_dividends",
    "capital_gain_distributions", "federal_withheld_div",
    "nonemployee_compensation", "gross_distribution", "taxable_amount",
    "federal_withheld", "state_withheld", "state_distribution",
    "short_term_total", "long_term_total", "net_total",
    "monthly_rent", "total_rent_charged", "total_paid",
    "accrued_interest_paid", "deductible_amount",
    "amount",
    # K-1 fields
    "partner_share_pct", "ordinary_business_income", "interest_income",
    "ordinary_dividends", "qualified_dividends", "net_st_capital_gain",
    "net_lt_capital_gain", "other_income", "other_deductions",
    "tax_exempt_income", "distributions", "investment_income_20a",
    "portfolio_deductions_13ae", "capital_contributed",
    "ending_capital_account", "beginning_capital_account",
    "current_year_net_income",
}


def _restore_decimals(obj):
    """Recursively convert string amounts back to Decimal in parsed JSON data."""
    if isinstance(obj, dict):
        result = {}
        for k, v in obj.items():
            if k in _DECIMAL_FIELDS and isinstance(v, str):
                try:
                    result[k] = Decimal(v)
                except Exception:
                    result[k] = v
            elif k == "box12" and isinstance(v, dict):
                result[k] = {code: Decimal(amt) if isinstance(amt, str) else amt
                             for code, amt in v.items()}
            else:
                result[k] = _restore_decimals(v)
        return result
    elif isinstance(obj, list):
        return [_restore_decimals(item) for item in obj]
    else:
        return obj


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_summary(verbose: bool = False) -> dict:
    """
    Run the full tax summary pipeline.

    Returns a dict with summary statistics.
    """
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    parsed_at = now.strftime("%Y-%m-%d %H:%M:%S")
    generated_at = now.strftime("%Y-%m-%d %H:%M:%S")

    # 1. Scan directories
    if verbose:
        print("Scanning directories...")
    current_files = scan_directories(SCAN_DIRS)

    # 2. Load previous state
    prev_state = load_state(STATE_PATH)
    is_first_run = not prev_state

    # 3. Determine which files need parsing
    new_files, modified_files, unchanged_files = classify_changes(current_files, prev_state)

    if is_first_run:
        run_mode = "initial"
        to_parse = list(current_files.keys())
    else:
        run_mode = "incremental"
        to_parse = new_files + modified_files

    if verbose:
        print(f"  Total files: {len(current_files)}")
        print(f"  New: {len(new_files)}, Modified: {len(modified_files)}, Unchanged: {len(unchanged_files)}")
        print(f"  To parse: {len(to_parse)}")

    # 4. Parse documents
    # Start with cached data from previous run (if incremental)
    parsed_data = {}
    if not is_first_run and DATA_PATH.exists():
        try:
            raw = json.loads(DATA_PATH.read_text())
            parsed_data = _restore_decimals(raw)
        except Exception:
            parsed_data = {}

    for path in to_parse:
        if verbose:
            print(f"  Parsing: {Path(path).name}")
        result = parse_document(Path(path))
        parsed_data[path] = result

    # Remove stale entries for files no longer present
    parsed_data = {k: v for k, v in parsed_data.items() if k in current_files}

    # 5. Aggregate data
    tax_data = _aggregate_parsed_documents(parsed_data)
    open_questions = tax_data.pop("_open_questions", [])

    # 6. Build document registry
    document_registry = []
    for path, file_info in sorted(current_files.items(), key=lambda x: x[1]["name"]):
        result = parsed_data.get(path, {})
        entry = _registry_entry(path, file_info, result or {}, parsed_at)
        document_registry.append(entry)

    # 7. Log what changed (for incremental runs)
    change_log = []
    if not is_first_run:
        for path in new_files:
            change_log.append(f"Added: {Path(path).name}")
        for path in modified_files:
            change_log.append(f"Modified: {Path(path).name}")
        if change_log:
            open_questions.append(
                "Change log (this run): " + "; ".join(change_log)
            )

    # 8. Generate markdown
    if verbose:
        print("Generating markdown...")
    md = generate_markdown(
        tax_data=tax_data,
        document_registry=document_registry,
        open_questions=open_questions,
        generated_at=generated_at,
        run_mode=run_mode,
        changed_files=new_files + modified_files,
    )

    # 9. Write output files
    OUTPUT_PATH.write_text(md)

    # Save aggregated data
    DATA_PATH.write_text(json.dumps(parsed_data, cls=DecimalEncoder, indent=2))

    # 10. Save state
    new_state = {
        "last_run": generated_at,
        "run_mode": run_mode,
        "documents": {
            path: {
                "checksum": info["checksum"],
                "mtime": info["mtime"],
                "parsed_at": parsed_at,
            }
            for path, info in current_files.items()
        },
    }
    save_state(STATE_PATH, new_state)

    return {
        "run_mode": run_mode,
        "total_files": len(current_files),
        "parsed": len(to_parse),
        "new": len(new_files),
        "modified": len(modified_files),
        "unchanged": len(unchanged_files),
        "output": str(OUTPUT_PATH),
        "open_questions": len(open_questions),
    }


if __name__ == "__main__":
    import sys

    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    result = run_summary(verbose=verbose)

    print(f"\n{'='*60}")
    print(f"  Run mode:        {result['run_mode']}")
    print(f"  Total documents: {result['total_files']}")
    print(f"  Newly parsed:    {result['parsed']}")
    print(f"  Unchanged:       {result['unchanged']}")
    print(f"  Open questions:  {result['open_questions']}")
    print(f"  Output:          {result['output']}")
    print(f"{'='*60}")
