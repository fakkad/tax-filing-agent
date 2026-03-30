"""Document parsers for all supported tax document types."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import fitz
import pandas as pd

from tax_agent.taxpayer_config import (
    TAXPAYER_FIRST,
    TAXPAYER_LAST,
    TAXPAYER_FULL,
    SPOUSE_FIRST,
    SPOUSE_LAST,
    SPOUSE_FULL,
    EMPLOYER_MAP,
    BUSINESS_ENTITY_NAME,
)


def _identify_person(text: str) -> str:
    """Determine if a document belongs to the taxpayer or spouse based on name."""
    upper = text.upper()
    tp_first = TAXPAYER_FIRST.upper()
    tp_last = TAXPAYER_LAST.upper()
    sp_first = SPOUSE_FIRST.upper()
    sp_last = SPOUSE_LAST.upper()

    if tp_first in upper or tp_last in upper:
        return "taxpayer"
    if sp_first in upper or sp_last in upper:
        return "spouse"
    return "unknown"


def _identify_employer(text: str) -> tuple[str, str]:
    """Look up employer name from EMPLOYER_MAP. Returns (display_name, person_key)."""
    for fragment, (display, person) in EMPLOYER_MAP.items():
        if fragment.upper() in text.upper():
            return display, person
    return "", "unknown"


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _parse_dec(text: str) -> Decimal:
    """Parse a string like '$1,234.56' or '(1234.56)' into a Decimal."""
    if not text:
        return Decimal("0")
    cleaned = str(text).replace("$", "").replace(",", "").replace(" ", "").strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _pdf_text(pdf_path: Path) -> str:
    """Extract all text from a PDF."""
    doc = fitz.open(pdf_path)
    text = "\n".join(page.get_text() for page in doc)
    doc.close()
    return text


def _pdf_pages(pdf_path: Path) -> list[str]:
    """Return text of each page."""
    doc = fitz.open(pdf_path)
    pages = [page.get_text() for page in doc]
    doc.close()
    return pages


def _pdf_blocks(pdf_path: Path) -> list[str]:
    """Return all block texts from all pages, useful for scattershot layouts."""
    doc = fitz.open(pdf_path)
    blocks = []
    for page in doc:
        for b in page.get_text("blocks"):
            t = b[4].strip()
            if t:
                blocks.append(t)
    doc.close()
    return blocks


# ---------------------------------------------------------------------------
# Document type classifier
# ---------------------------------------------------------------------------

def classify_document(pdf_path: Path, text: str = "") -> str:
    """
    Identify the document type from filename and text content.

    Classifies by IRS form type first, then falls back to vendor-specific
    patterns. This makes the classifier work regardless of which payroll
    provider, bank, or brokerage issued the document.

    Returns one of:
        W2, W2_GUSTO, W2_ADP,
        1099_NEC, 1099_K, 1099_MISC, 1099_R_ROLLOVER, 1099_R_IRA,
        1099_INT, 1099_INT_SUPP, 1099_CONSOLIDATED,
        1098, 1095_B, K1_1065,
        CC_CHASE_UNITED, WEALTHFRONT_XLS, RENT_STATEMENT,
        UNKNOWN
    """
    name = pdf_path.name.lower()

    if name.endswith(".xls") or name.endswith(".xlsx"):
        return "WEALTHFRONT_XLS"

    if not text:
        try:
            text = _pdf_text(pdf_path)
        except Exception:
            return "UNKNOWN"

    t = text.lower()

    # ----------------------------------------------------------------
    # IRS form-type detection — order matters, most specific first
    # ----------------------------------------------------------------

    # W-2: Wage and Tax Statement (any payroll provider)
    if "wage and tax statement" in t or ("w-2" in t and "wages, tips, other comp" in t):
        # Detect vendor for optimized parsing strategy
        if "gusto" in t:
            return "W2_GUSTO"
        if "adp" in t:
            return "W2_ADP"
        return "W2"

    # 1099-NEC: Nonemployee Compensation
    if "1099-nec" in t or "nonemployee compensation" in t:
        return "1099_NEC"

    # 1099-K: Payment Card and Third Party Network Transactions (Airbnb, Stripe, PayPal)
    # Check BEFORE consolidated — some tax-return PDFs (e.g. 1040 organizers) reference
    # "Form 1099-DIV" and "Form 1099-B" in Schedule B/D instructions, which would
    # incorrectly trigger multi-form detection below.
    if "1099-k" in t or "payment card and third party network" in t:
        return "1099_K"

    # Consolidated brokerage 1099 — check before individual 1099 types
    # Detect by: "consolidated" keyword (text or filename) OR multiple 1099 form
    # sections in the same document (e.g. both 1099-DIV and 1099-B sections).
    # NOTE: _has_div requires the actual "1099-div" label — NOT just "dividends" + "1099",
    # because 1099-MISC box 8 says "substitute payments in lieu of dividends" and
    # generic tax-return instructions say "report dividends from Form 1099-DIV".
    _has_div = "1099-div" in t
    _has_b = "1099-b" in t or "proceeds from broker" in t
    _has_misc_section = "1099-misc" in t
    _is_multi_form = (_has_div and _has_b) or (_has_div and _has_misc_section) or (_has_b and _has_misc_section)
    _is_consolidated = "consolidated" in t or "consolidated" in name or _is_multi_form

    # If it's multi-form (has multiple 1099 sections), it's definitely a brokerage
    # consolidated statement regardless of K-1 mentions in the body text.
    # Only apply the K-1 guard for single-form docs labeled "consolidated".
    if _is_consolidated and "1099" in t:
        if not _is_multi_form and ("k-1" in t or "partnership" in t):
            pass  # Fall through — could be a K-1 package mislabeled as consolidated
        else:
            if not _is_multi_form and "supplemental" in t and "accrued interest paid" in t:
                return "1099_INT_SUPP"
            return "1099_CONSOLIDATED"

    # 1099-MISC: Miscellaneous Information
    if "1099-misc" in t:
        return "1099_MISC"

    # 1099-R: Distributions from pensions, annuities, retirement
    if "1099-r" in t:
        if "code(s)\ng" in t or "\ng\n" in t or "direct rollover" in t:
            return "1099_R_ROLLOVER"
        return "1099_R_IRA"

    # 1099-INT: Interest Income (standalone, not part of a consolidated 1099)
    if "1099-int" in t:
        if "supplemental" in t and "accrued interest paid" in t:
            return "1099_INT_SUPP"
        return "1099_INT"
    if "interest income" in t and ("payer's tin" in t or "recipient's tin" in t or "payer's name" in t):
        return "1099_INT"

    # 1098: Mortgage Interest Statement
    if "1098" in t and ("mortgage interest" in t or "points paid on purchase" in t):
        return "1098"

    # 1095: Health Coverage (both 1095-B and 1095-C)
    if "1095-b" in t or "1095b" in t or "1095-c" in t or "1095c" in t:
        return "1095_B"
    if "health coverage" in t and "minimum essential" in t:
        return "1095_B"

    # Schedule K-1 (Form 1065) — partnership income
    if "schedule k-1" in t and ("form 1065" in t or "1065" in t):
        return "K1_1065"
    if "k-1" in t and ("partnership" in t or "partner" in t) and "1065" in t:
        return "K1_1065"
    if "consolidated" in t and "k-1" in t:
        return "K1_1065"
    if "schedule k-1 package" in t and "form 1065" in t:
        return "K1_1065"

    # ----------------------------------------------------------------
    # Vendor-specific fallbacks (credit cards, rent platforms)
    # Apply ONLY after ruling out any tax document types above.
    # ----------------------------------------------------------------

    # Credit card statements — guard against brokerage false positives
    # (some 1099s mention "statement date" or "account activity")
    if "1099" not in t and "proceeds" not in t and "dividends" not in t:
        if "chase" in t and "united" in t and ("account activity" in t or "statement date" in t):
            return "CC_CHASE_UNITED"

    # Rent / lease statement
    if "managebuilding.com" in t or ("lease" in t and "rent" in t and "tenant" in t):
        return "RENT_STATEMENT"

    # Supplemental 1099-INT (accrued interest paid — brokerage supplement)
    if "supplemental" in t and "accrued interest paid" in t:
        return "1099_INT_SUPP"

    return "UNKNOWN"


# ---------------------------------------------------------------------------
# W-2 Parsers
# ---------------------------------------------------------------------------

def _extract_all_amounts(text: str) -> list[Decimal]:
    """
    Extract all decimal dollar amounts from text (with or without commas).
    Returns sorted list of unique Decimal values.
    """
    # Match numbers like 116924.45 or 1,234.56 or 75.00
    raw = re.findall(r"\b(\d{1,3}(?:,\d{3})*\.\d{2}|\d{4,}\.\d{2})\b", text)
    seen = set()
    result = []
    for r in raw:
        d = _parse_dec(r)
        if d > Decimal("0") and r not in seen:
            seen.add(r)
            result.append(d)
    return result


def _identify_w2_amounts(amounts: list[Decimal]) -> dict:
    """
    Given a list of unique dollar amounts extracted from a W-2, use
    accounting ratios to identify wages, SS tax, Medicare tax, etc.

    Key constraints:
      - SS tax  = 6.2%  of SS wages (max $10,918.20 at cap of $176,100)
      - Medicare tax = 1.45% of Medicare wages
      - Box 1 wages ≤ Box 3 SS wages ≤ Box 5 Medicare wages
      - When SS wages are capped at $176,100, Box 1 wages < $176,100
    """
    identified = {
        "wages": Decimal("0"),
        "ss_wages": Decimal("0"),
        "ss_tax": Decimal("0"),
        "medicare_wages": Decimal("0"),
        "medicare_tax": Decimal("0"),
    }

    if not amounts:
        return identified

    SS_CAP = Decimal("176100.00")
    SS_MAX_TAX = Decimal("10918.20")

    # SS wages: check for cap
    if SS_CAP in amounts:
        identified["ss_wages"] = SS_CAP

    # SS tax: 6.2% of SS wages, or look for $10,918.20
    if SS_MAX_TAX in amounts:
        identified["ss_tax"] = SS_MAX_TAX
    elif identified["ss_wages"]:
        expected_ss = (identified["ss_wages"] * Decimal("0.062")).quantize(Decimal("0.01"))
        for a in amounts:
            if abs(a - expected_ss) < Decimal("5"):
                identified["ss_tax"] = a
                break

    # Medicare tax: 1.45% of some wage amount — search by ratio
    for a in sorted(amounts):
        if a < Decimal("10000"):  # Medicare tax is always < $10k for normal salaries
            # Try: is there a wage amount where a = 1.45% of that wage?
            implied_wages = a / Decimal("0.0145")
            for w in amounts:
                if abs(w - implied_wages) < Decimal("100"):
                    identified["medicare_wages"] = w
                    identified["medicare_tax"] = a
                    break
            if identified["medicare_tax"]:
                break

    # Wages (Box 1):
    # When SS wages are capped at $176,100, Box 1 wages can be either above or
    # below the cap depending on 401(k) deferrals and other pre-tax reductions.
    # High-income filers (RSUs, bonuses) commonly have Box 1 wages well above the cap.
    # Strategy: prefer an amount close to but below Medicare wages (Medicare wages =
    # gross; Box 1 = Medicare wages - 401k deferrals, so Box 1 ≤ Medicare wages).
    if identified["ss_wages"] == SS_CAP:
        candidates = [
            a for a in amounts
            if a != SS_CAP
            and a != identified["ss_tax"]
            and a != identified["medicare_tax"]
            and a != identified["medicare_wages"]
            and a > Decimal("10000")
        ]
        if candidates and identified["medicare_wages"]:
            mw = identified["medicare_wages"]
            # Box 1 wages ≤ Medicare wages; prefer closest amount below medicare wages
            below_mw = [a for a in candidates if a < mw]
            if below_mw:
                identified["wages"] = max(below_mw)
            else:
                identified["wages"] = max(candidates)
        elif candidates:
            # Medicare wages not identified. The largest amount is likely Medicare
            # wages itself; Box 1 wages = Medicare wages - pre-tax deductions,
            # so prefer the largest amount strictly below the maximum.
            max_amt = max(candidates)
            below_max = [a for a in candidates if a < max_amt]
            identified["wages"] = max(below_max) if below_max else max_amt
        else:
            identified["wages"] = SS_CAP
    else:
        # No SS cap — use Medicare wages as the wage basis if found
        if identified["medicare_wages"]:
            identified["wages"] = identified["medicare_wages"]
        else:
            # Fallback: largest amount not clearly a tax or tiny amount
            large = [a for a in amounts if a > Decimal("10000")]
            identified["wages"] = max(large) if large else Decimal("0")

    # If SS wages not yet set, = wages
    if not identified["ss_wages"]:
        identified["ss_wages"] = identified["wages"]
    if not identified["medicare_wages"]:
        identified["medicare_wages"] = identified["wages"]

    # If SS tax not yet set, calculate from wages
    if not identified["ss_tax"] and identified["ss_wages"]:
        expected_ss = (identified["ss_wages"] * Decimal("0.062")).quantize(Decimal("0.01"))
        for a in amounts:
            if abs(a - expected_ss) < Decimal("5"):
                identified["ss_tax"] = a
                break

    return identified


def parse_w2_gusto(pdf_path: Path) -> Optional[dict]:
    """
    Parse a Gusto-issued W-2 PDF.
    These have a cover page then the actual W-2 form pages.
    """
    pages = _pdf_pages(pdf_path)

    # Find the page with EIN and dollar amounts (skips cover page)
    data_text = ""
    for page_text in pages:
        if re.search(r"\d{2}-\d{7}", page_text) and re.search(r"\d{5,}\.\d{2}", page_text):
            data_text = page_text
            break

    if not data_text:
        return None

    w2 = {
        "type": "W2",
        "issuer": "gusto",
        "source": str(pdf_path),
        "wages": Decimal("0"),
        "federal_withheld": Decimal("0"),
        "ss_wages": Decimal("0"),
        "ss_tax": Decimal("0"),
        "medicare_wages": Decimal("0"),
        "medicare_tax": Decimal("0"),
        "state": "",
        "state_wages": Decimal("0"),
        "state_withheld": Decimal("0"),
        "employer": "",
        "ein": "",
        "employee": "",
        "person": "unknown",
        "box12": {},
        "sdi": Decimal("0"),
    }

    # EIN
    ein_match = re.search(r"\d{2}-\d{7}", data_text)
    if ein_match:
        w2["ein"] = ein_match.group(0)

    # Employer (from config)
    emp_name, emp_person = _identify_employer(data_text)
    if emp_name:
        w2["employer"] = emp_name

    # Employee and person
    person = _identify_person(data_text)
    if person != "unknown":
        w2["employee"] = TAXPAYER_FULL if person == "taxpayer" else ""
        w2["person"] = person

    # State — prefer address-anchored match to avoid false positives on
    # abbreviations like "ID" in "EMPLOYEE ID" or "ME" in "EMPLOYEE".
    _G_STATES = {
        "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN",
        "IA","KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV",
        "NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN",
        "TX","UT","VT","VA","WA","WV","WI","WY","DC",
    }
    _g_addr = re.search(r'\b([A-Z]{2})\s+\d{5}\b', data_text)
    if _g_addr and _g_addr.group(1) in _G_STATES:
        w2["state"] = _g_addr.group(1)
    else:
        state_match = re.search(
            r"\b(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|"
            r"MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|"
            r"UT|VT|VA|WA|WV|WI|WY|DC)\b", data_text
        )
        if state_match:
            w2["state"] = state_match.group(1)

    # CA SDI
    sdi_match = re.search(r"CA SDI:\s*([\d,]+\.\d{2})", data_text)
    if sdi_match:
        w2["sdi"] = _parse_dec(sdi_match.group(1))

    # Box 12 — Code C (group-term life) in Gusto W-2
    # In Gusto format, the sequence is: "[amount]\nC\n" (amount before code letter)
    lines = [l.strip() for l in data_text.split("\n") if l.strip()]
    for i, line in enumerate(lines):
        if line in ("C", "D", "DD"):
            code = line
            # In Gusto: amount on the line BEFORE the code letter
            for j in [i - 1, i - 2]:
                if 0 <= j < len(lines):
                    amt_match = re.match(r"^(\d+(?:,\d+)*\.\d{2}|\d+\.\d{2})$", lines[j])
                    if amt_match:
                        val = _parse_dec(amt_match.group(1))
                        if Decimal("0") < val < Decimal("10000"):
                            w2["box12"][code] = val
                            break

    # Extract all dollar amounts and use ratio analysis
    all_amounts = _extract_all_amounts(data_text)
    id_amounts = _identify_w2_amounts(all_amounts)

    w2["wages"] = id_amounts["wages"]
    w2["ss_wages"] = id_amounts["ss_wages"]
    w2["ss_tax"] = id_amounts["ss_tax"]
    w2["medicare_wages"] = id_amounts["medicare_wages"]
    w2["medicare_tax"] = id_amounts["medicare_tax"]
    w2["state_wages"] = w2["wages"]

    # Exclude Box 12 and SDI amounts from withheld searches
    box12_vals = set(w2["box12"].values())
    if w2["sdi"]:
        box12_vals.add(w2["sdi"])

    non_wage_amounts = sorted(
        [a for a in all_amounts
         if a != w2["wages"]
         and a != id_amounts["ss_wages"]
         and a != id_amounts["ss_tax"]
         and a != id_amounts["medicare_tax"]
         and a not in box12_vals
         and a > Decimal("100")],
        reverse=True
    )

    # State withheld = largest; federal withheld = second largest (for CA filers
    # who over-withhold CA, state > federal is possible — keep larger as state)
    if len(non_wage_amounts) >= 2:
        # Federal should be > 8% of wages; state could be higher for CA
        fed_ratio = non_wage_amounts[1] / w2["wages"] if w2["wages"] else Decimal("0")
        state_ratio = non_wage_amounts[0] / w2["wages"] if w2["wages"] else Decimal("0")
        if fed_ratio > Decimal("0.05"):
            w2["state_withheld"] = non_wage_amounts[0]
            w2["federal_withheld"] = non_wage_amounts[1]
        else:
            w2["federal_withheld"] = non_wage_amounts[0]
    elif len(non_wage_amounts) == 1:
        w2["federal_withheld"] = non_wage_amounts[0]

    return w2


def parse_w2_adp(pdf_path: Path) -> Optional[dict]:
    """
    Parse an ADP-issued W-2 PDF.
    Data lives on the last few pages; we find the page with the amounts.
    """
    pages = _pdf_pages(pdf_path)

    # Combine all pages that contain W-2 data (ADP puts data on multiple pages)
    data_pages = [
        pt for pt in pages
        if re.search(r"PAGE\s+\d+\s+OF\s+\d+", pt) and re.search(r"\d{5,}\.\d{2}", pt)
    ]
    if data_pages:
        data_text = "\n".join(data_pages)
    else:
        data_text = "\n".join(pt for pt in pages if re.search(r"\d{5,}\.\d{2}", pt))

    if not data_text:
        return None

    w2 = {
        "type": "W2",
        "issuer": "adp",
        "source": str(pdf_path),
        "wages": Decimal("0"),
        "federal_withheld": Decimal("0"),
        "ss_wages": Decimal("0"),
        "ss_tax": Decimal("0"),
        "medicare_wages": Decimal("0"),
        "medicare_tax": Decimal("0"),
        "state": "",
        "state_wages": Decimal("0"),
        "state_withheld": Decimal("0"),
        "employer": "",
        "ein": "",
        "employee": "",
        "person": "unknown",
        "box12": {},
        "sdi": Decimal("0"),
    }

    # Employee
    person = _identify_person(data_text)
    if person != "unknown":
        w2["employee"] = TAXPAYER_FULL if person == "taxpayer" else ""
        w2["person"] = person

    # Employer (from config)
    emp_name, emp_person = _identify_employer(data_text)
    if emp_name:
        w2["employer"] = emp_name

    # EIN
    ein_match = re.search(r"(\d{2}-\d{7})", data_text)
    if ein_match:
        w2["ein"] = ein_match.group(1)

    # State — use Box 15 pattern: state abbrev on one line, state employer ID on the next.
    # This is the most reliable source in ADP W-2s. Avoids confusion between employer
    # address state (e.g. employer HQ in WA) and employee filing state (VA).
    _ALL_STATES_SET = {
        "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN",
        "IA","KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV",
        "NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN",
        "TX","UT","VT","VA","WA","WV","WI","WY","DC",
    }
    _states_pat = '|'.join(sorted(_ALL_STATES_SET, key=len, reverse=True))
    # Box 15: state abbrev on its own line, immediately followed by state employer ID
    _box15 = re.search(
        r'\n(' + _states_pat + r')\n\d{2,}[A-Z0-9\-]{3,}',
        data_text
    )
    if _box15:
        w2["state"] = _box15.group(1)
    else:
        # Fallback: employee address "CITY ST 12345" — skip employer HQ addresses by
        # finding the match that appears after the employee name in the document.
        for m in re.finditer(r'\b([A-Z]{2})\s+\d{5}\b', data_text):
            if m.group(1) in _ALL_STATES_SET:
                # Use the first address-pattern match that is NOT the employer's HQ
                # (employer address tends to appear before employee address in ADP)
                w2["state"] = m.group(1)
                break

    # All dollar amounts
    all_amounts = _extract_all_amounts(data_text)
    id_amounts = _identify_w2_amounts(all_amounts)

    w2["wages"] = id_amounts["wages"]
    w2["ss_wages"] = id_amounts["ss_wages"]
    w2["ss_tax"] = id_amounts["ss_tax"]
    w2["medicare_wages"] = id_amounts["medicare_wages"]
    w2["medicare_tax"] = id_amounts["medicare_tax"]
    w2["state_wages"] = w2["wages"]

    # medicare_wages is already set from the 1.45% ratio check in _identify_w2_amounts.
    # Do NOT override it — the ratio check is the most reliable method.

    # Box 12 — MUST scan before computing withheld amounts (to exclude Box 12 values)
    # In ADP format, code letter appears on one line, amount on the next.
    lines = [l.strip() for l in data_text.split("\n") if l.strip()]
    for i, line in enumerate(lines):
        if line.upper() in ("C", "D", "DD"):
            code = line.upper()
            for j in [i + 1, i + 2]:
                if 0 <= j < len(lines):
                    amt_match = re.match(r"^(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})$", lines[j])
                    if amt_match:
                        val = _parse_dec(amt_match.group(1))
                        if Decimal("0") < val < Decimal("50000"):
                            w2["box12"][code] = val
                            break

    # Also check for DD inline pattern (e.g. "DD 16,146.10")
    dd_match = re.search(r"DD\s+([\d,]+\.\d{2})", data_text)
    if dd_match:
        w2["box12"]["DD"] = _parse_dec(dd_match.group(1))

    # Collect known Box 12 values to exclude from withheld searches
    box12_values = set(w2["box12"].values())

    # Federal withheld: largest non-wage/non-box12 amount > 10% of wages
    non_wage = sorted(
        [a for a in all_amounts
         if a != w2["wages"] and a != w2["ss_wages"] and a not in box12_values
         and a != w2["ss_tax"] and a != w2["medicare_tax"]
         and a != w2["medicare_wages"] and a > Decimal("100")],
        reverse=True
    )
    for a in non_wage:
        ratio = a / w2["wages"] if w2["wages"] else Decimal("0")
        if Decimal("0.10") < ratio < Decimal("0.40"):
            w2["federal_withheld"] = a
            break

    # State withheld: in ADP format, the state tax is the SECOND decimal amount
    # appearing after the state employer ID in the text
    # Pattern: [state_id]\n[first_num]\n[state_tax]\n...
    state_id_match = re.search(
        r"\d{2}-\d{6,}[A-Z0-9\-]+\s*\n\s*[\d,]+\.\d{2}\s*\n\s*([\d,]+\.\d{2})",
        data_text
    )
    if state_id_match:
        candidate = _parse_dec(state_id_match.group(1))
        # Validate: state tax should be 1-15% of wages
        if w2["wages"] and Decimal("0.01") < candidate / w2["wages"] < Decimal("0.15"):
            w2["state_withheld"] = candidate

    # Fallback: amount with state-range ratio (1-8% of wages) not already assigned
    if not w2["state_withheld"] and w2["wages"]:
        for a in sorted(non_wage):
            ratio = a / w2["wages"]
            if (a != w2["federal_withheld"] and a not in box12_values
                    and Decimal("0.01") < ratio < Decimal("0.12")):
                w2["state_withheld"] = a
                break

    return w2


# ---------------------------------------------------------------------------
# Generic W-2 dispatcher + fallback parser
# ---------------------------------------------------------------------------

def parse_w2(pdf_path: Path) -> Optional[dict]:
    """
    Parse a W-2 Wage and Tax Statement from any payroll provider.
    Detects the issuer (Gusto, ADP, or generic) and delegates to the
    appropriate strategy. Called when classify_document returns 'W2'.
    """
    try:
        text = _pdf_text(pdf_path)
    except Exception:
        return None
    t = text.lower()
    if "gusto" in t:
        return parse_w2_gusto(pdf_path)
    if "adp" in t:
        return parse_w2_adp(pdf_path)
    return _parse_w2_generic(pdf_path, text)


def _parse_w2_generic(pdf_path: Path, text: str) -> Optional[dict]:
    """
    Generic W-2 parser using IRS box label patterns.
    Works for Workday, Paychex, Rippling, and other payroll providers.
    """
    w2 = {
        "type": "W2",
        "issuer": "generic",
        "source": str(pdf_path),
        "wages": Decimal("0"),
        "federal_withheld": Decimal("0"),
        "ss_wages": Decimal("0"),
        "ss_tax": Decimal("0"),
        "medicare_wages": Decimal("0"),
        "medicare_tax": Decimal("0"),
        "state": "",
        "state_wages": Decimal("0"),
        "state_withheld": Decimal("0"),
        "employer": "",
        "ein": "",
        "employee": "",
        "person": "unknown",
        "box12": {},
        "sdi": Decimal("0"),
    }

    person = _identify_person(text)
    if person != "unknown":
        w2["person"] = person
        w2["employee"] = TAXPAYER_FULL if person == "taxpayer" else SPOUSE_FULL

    emp_name, _ = _identify_employer(text)
    if emp_name:
        w2["employer"] = emp_name

    ein_match = re.search(r"\b(\d{2}-\d{7})\b", text)
    if ein_match:
        w2["ein"] = ein_match.group(1)

    _ALL_STATES = [
        "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN",
        "IA","KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV",
        "NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN",
        "TX","UT","VT","VA","WA","WV","WI","WY","DC",
    ]
    for state in _ALL_STATES:
        if re.search(rf"\b{state}\b", text):
            w2["state"] = state
            break

    all_amounts = _extract_all_amounts(text)
    id_amounts = _identify_w2_amounts(all_amounts)
    w2["wages"] = id_amounts["wages"]
    w2["ss_wages"] = id_amounts["ss_wages"]
    w2["ss_tax"] = id_amounts["ss_tax"]
    w2["medicare_wages"] = id_amounts["medicare_wages"]
    w2["medicare_tax"] = id_amounts["medicare_tax"]
    w2["state_wages"] = w2["wages"]

    # Box 12 — try amount-after (ADP style) then amount-before (Gusto style)
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    for i, line in enumerate(lines):
        if line.upper() in ("C", "D", "DD", "E", "G", "W"):
            code = line.upper()
            for j in [i + 1, i + 2]:
                if 0 <= j < len(lines):
                    m = re.match(r"^(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})$", lines[j])
                    if m:
                        val = _parse_dec(m.group(1))
                        if Decimal("0") < val < Decimal("100000"):
                            w2["box12"][code] = val
                            break
            if code not in w2["box12"]:
                for j in [i - 1, i - 2]:
                    if 0 <= j < len(lines):
                        m = re.match(r"^(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})$", lines[j])
                        if m:
                            val = _parse_dec(m.group(1))
                            if Decimal("0") < val < Decimal("100000"):
                                w2["box12"][code] = val
                                break

    box12_vals = set(w2["box12"].values())
    non_wage = sorted(
        [a for a in all_amounts
         if a not in {w2["wages"], w2["ss_wages"], w2["ss_tax"],
                      w2["medicare_tax"], w2["medicare_wages"]}
         and a not in box12_vals
         and a > Decimal("100")],
        reverse=True,
    )
    for a in non_wage:
        if w2["wages"] and Decimal("0.08") < a / w2["wages"] < Decimal("0.45"):
            w2["federal_withheld"] = a
            break
    for a in non_wage:
        if (a != w2["federal_withheld"] and w2["wages"]
                and Decimal("0.01") < a / w2["wages"] < Decimal("0.15")):
            w2["state_withheld"] = a
            break

    return w2


# ---------------------------------------------------------------------------
# Credit Card Statement Parser (Chase United Business)
# ---------------------------------------------------------------------------

def parse_cc_chase(pdf_path: Path) -> list[dict]:
    """
    Parse a Chase United Business card statement PDF.
    Returns list of purchase transactions (positive amounts only).
    """
    doc = fitz.open(pdf_path)
    full_text = ""
    for page in doc:
        full_text += page.get_text()
    doc.close()

    lines = [l.strip() for l in full_text.split("\n")]

    date_re = re.compile(r"^\d{2}/\d{2}$")
    amount_re = re.compile(r"^-?\d{1,3}(?:,\d{3})*\.\d{2}$")

    transactions = []
    i = 0
    while i < len(lines):
        if date_re.match(lines[i]):
            date = lines[i]
            j = i + 1
            desc_parts = []
            while j < len(lines) and not amount_re.match(lines[j]):
                if lines[j]:
                    desc_parts.append(lines[j])
                j += 1
            if j < len(lines) and amount_re.match(lines[j]):
                raw_amount = lines[j]
                amount = _parse_dec(raw_amount)
                desc = " ".join(desc_parts).strip()
                if amount > Decimal("0"):  # purchases only
                    transactions.append({
                        "date": date,
                        "description": desc,
                        "amount": amount,
                        "source": str(pdf_path),
                        "type": "CC_PURCHASE",
                    })
                i = j + 1
            else:
                i += 1
        else:
            i += 1

    return transactions


# ---------------------------------------------------------------------------
# Wealthfront 1099 PDF Parser
# ---------------------------------------------------------------------------

def parse_wealthfront_1099(pdf_path: Path) -> dict:
    """
    Parse a Wealthfront consolidated 1099 PDF.
    Extracts 1099-INT and 1099-DIV amounts.
    """
    text = _pdf_text(pdf_path)

    result = {
        "type": "WEALTHFRONT_1099",
        "source": str(pdf_path),
        "account": "",
        "interest_income": Decimal("0"),
        "early_withdrawal_penalty": Decimal("0"),
        "federal_withheld": Decimal("0"),
        "tax_exempt_interest": Decimal("0"),
        "total_ordinary_dividends": Decimal("0"),
        "qualified_dividends": Decimal("0"),
        "capital_gain_distributions": Decimal("0"),
        "federal_withheld_div": Decimal("0"),
        "nondividend_distributions": Decimal("0"),
        "short_term_gain": Decimal("0"),
        "long_term_gain": Decimal("0"),
    }

    # Account number
    acct_match = re.search(r"Account\s+(\w{8})", text)
    if acct_match:
        result["account"] = acct_match.group(1)

    # 1099-INT fields — the value appears right after the label (possibly on next line)
    int_match = re.search(
        r"1-\s*Interest income[^\n]*\n\s*([\d,]+\.\d{2})", text
    )
    if not int_match:
        int_match = re.search(r"Interest income[^0-9\n]*\n?\s*([\d,]+\.\d{2})", text)
    if int_match:
        result["interest_income"] = _parse_dec(int_match.group(1))

    # 1099-DIV fields
    div_match = re.search(
        r"1a-\s*Total ordinary dividends[^\n]*\n\s*([\d,]+\.\d{2})", text
    )
    if not div_match:
        div_match = re.search(r"Total ordinary dividends[^0-9\n]*\n?\s*([\d,]+\.\d{2})", text)
    if div_match:
        result["total_ordinary_dividends"] = _parse_dec(div_match.group(1))

    qual_match = re.search(
        r"1b-\s*Qualified dividends[^\n]*\n\s*([\d,]+\.\d{2})", text
    )
    if not qual_match:
        qual_match = re.search(r"Qualified dividends[^0-9\n]*\n?\s*([\d,]+\.\d{2})", text)
    if qual_match:
        result["qualified_dividends"] = _parse_dec(qual_match.group(1))

    cap_match = re.search(
        r"2a-\s*Total capital gain[^\n]*\n\s*([\d,]+\.\d{2})", text
    )
    if cap_match:
        result["capital_gain_distributions"] = _parse_dec(cap_match.group(1))

    return result


# ---------------------------------------------------------------------------
# Wealthfront XLS 1099-B Parser
# ---------------------------------------------------------------------------

def parse_wealthfront_xls(xls_path: Path) -> dict:
    """
    Parse a Wealthfront XLS 1099-B file.
    Returns capital gains summary.
    """
    try:
        df = pd.read_excel(xls_path, sheet_name="All Transactions", header=0)
    except Exception:
        return {"type": "WEALTHFRONT_XLS", "source": str(xls_path), "error": "parse_failed"}

    # Column names may vary; find the gain/loss column
    col_map = {}
    for col in df.columns:
        col_str = str(col).lower()
        if "gain" in col_str or "loss" in col_str:
            col_map["gain_loss"] = col
        if "proceeds" in col_str or "sales price" in col_str:
            col_map["proceeds"] = col
        if "cost" in col_str:
            col_map["cost"] = col
        if "holding" in col_str:
            col_map["holding"] = col
        if "description" in col_str:
            col_map["description"] = col

    if "gain_loss" not in col_map:
        return {"type": "WEALTHFRONT_XLS", "source": str(xls_path), "error": "no_gain_loss_col"}

    transactions = []
    short_term_total = Decimal("0")
    long_term_total = Decimal("0")

    for _, row in df.iterrows():
        desc = str(row.get(col_map.get("description", df.columns[0]), "")).strip()
        if not desc or desc.lower() == "description of property":
            continue

        gain_raw = row.get(col_map["gain_loss"], 0)
        gain = _parse_dec(gain_raw)

        holding = str(row.get(col_map.get("holding", ""), "")).lower()
        proceeds = _parse_dec(row.get(col_map.get("proceeds", ""), 0))
        cost = _parse_dec(row.get(col_map.get("cost", ""), 0))

        tx = {
            "description": desc,
            "gain_loss": gain,
            "holding": holding,
            "proceeds": proceeds,
            "cost": cost,
        }
        transactions.append(tx)

        if "short" in holding:
            short_term_total += gain
        elif "long" in holding:
            long_term_total += gain

    return {
        "type": "WEALTHFRONT_XLS",
        "source": str(xls_path),
        "account": xls_path.stem.replace("1099_xls_", ""),
        "short_term_total": short_term_total,
        "long_term_total": long_term_total,
        "net_total": short_term_total + long_term_total,
        "transaction_count": len(transactions),
        "transactions": transactions,
    }


# ---------------------------------------------------------------------------
# Rent Document Parser
# ---------------------------------------------------------------------------

def parse_rent_statement(pdf_path: Path) -> dict:
    """
    Parse a lease/rent statement PDF (e.g., from ManageBuilding or similar platforms).
    Returns monthly rent amounts and payment history.
    """
    text = _pdf_text(pdf_path)
    lines = [l.strip() for l in text.split("\n") if l.strip()]

    result = {
        "type": "RENT_STATEMENT",
        "source": str(pdf_path),
        "address": "",
        "tenant": "",
        "monthly_rent": Decimal("0"),
        "payments": [],
        "total_rent_charged": Decimal("0"),
        "total_paid": Decimal("0"),
    }

    # Address
    addr_match = re.search(r"(\d+\s+\w+\s+(?:Avenue|Street|Lane|Drive|Rd|Ave|St)[^\n]*)", text, re.IGNORECASE)
    if addr_match:
        result["address"] = addr_match.group(1).strip()

    # Tenant
    person = _identify_person(text)
    if person != "unknown":
        result["tenant"] = TAXPAYER_FULL if person == "taxpayer" else ""

    # Monthly rent — extract the most common charge amount
    rent_amounts = re.findall(r"\$?([\d,]+\.\d{2})", text)
    from collections import Counter
    if rent_amounts:
        most_common = Counter(rent_amounts).most_common(1)[0][0]
        result["monthly_rent"] = _parse_dec(most_common)
    rent_matches = [a for a in rent_amounts if _parse_dec(a) == result["monthly_rent"]]

    # Payment history - find date/memo/amount triplets
    # Format: date, memo, amount, balance
    date_re = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})")
    amount_re = re.compile(r"\$?([\d,]+\.\d{2})")

    # Parse line by line for rent charges
    for line in lines:
        if "Rent" in line and "$" not in line:
            # Next line might have amount
            pass
        if date_re.search(line):
            amounts = amount_re.findall(line)
            if "Rent" in line:
                for a in amounts:
                    result["total_rent_charged"] += _parse_dec(a)

    # Count how many times the monthly rent amount appears
    months_charged = len(rent_matches)
    result["total_rent_charged"] = result["monthly_rent"] * months_charged

    # Find prorated rent (if any)
    prorated_match = re.search(r"prorated\s+rent[^$]+([\d,]+\.\d{2})", text, re.IGNORECASE)
    if prorated_match:
        result["prorated_amount"] = _parse_dec(prorated_match.group(1))

    return result


# ---------------------------------------------------------------------------
# 1099-NEC Parser
# ---------------------------------------------------------------------------

def parse_1099_nec(pdf_path: Path) -> dict:
    """
    Parse a 1099-NEC form PDF.
    Returns nonemployee compensation details.
    """
    blocks = _pdf_blocks(pdf_path)
    text = "\n".join(blocks)

    result = {
        "type": "1099_NEC",
        "source": str(pdf_path),
        "payer": "",
        "payer_tin": "",
        "recipient": "",
        "recipient_tin": "",
        "person": "unknown",
        "nonemployee_compensation": Decimal("0"),
        "federal_withheld": Decimal("0"),
        "state_withheld": Decimal("0"),
        "state": "",
    }

    # Look for the block with payer info and amount
    for block in blocks:
        # Block pattern: "PAYER_NAME\nADDRESS\nPHONE\nYEAR\nEIN\nSSN\nAMOUNT\nRECIPIENT_NAME\nADDRESS\nACCOUNT"
        if re.search(r"\d{2}-\d{7}", block) and re.search(r"\d+\.\d{2}", block):
            lines = [l.strip() for l in block.split("\n") if l.strip()]
            # Find lines with EIN, SSN, amount
            for i, line in enumerate(lines):
                ein_match = re.match(r"(\d{2}-\d{7})", line)
                if ein_match:
                    result["payer_tin"] = ein_match.group(1)
                    # Next line should be recipient SSN
                    if i + 1 < len(lines):
                        ssn_line = lines[i + 1]
                        result["recipient_tin"] = ssn_line.strip()
                    # Next after that: amount
                    if i + 2 < len(lines):
                        amt_match = re.search(r"(\d+\.\d{2})", lines[i + 2])
                        if amt_match:
                            result["nonemployee_compensation"] = _parse_dec(amt_match.group(1))

            # Payer name: first non-empty line
            if lines:
                result["payer"] = lines[0]

    # Recipient name
    person = _identify_person(text)
    if person != "unknown":
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else ""
        result["person"] = person

    # Amount with fallback — look for dollar amounts near the recipient name
    if result["nonemployee_compensation"] == Decimal("0"):
        tp_pattern = re.escape(TAXPAYER_LAST.upper())
        comp_match = re.search(rf"(\d,?\d{{3}}\.\d{{2}})\s*\n.*{tp_pattern}", text.upper())
        if comp_match:
            result["nonemployee_compensation"] = _parse_dec(comp_match.group(1))

    return result


# ---------------------------------------------------------------------------
# 1099-R Parser (Fidelity Retirement Distributions)
# ---------------------------------------------------------------------------

def parse_1099_r(pdf_path: Path) -> dict:
    """
    Parse a Fidelity 1099-R form PDF.
    Handles both rollover (Code G) and IRA distributions (Code 2).
    """
    blocks = _pdf_blocks(pdf_path)
    text = "\n".join(blocks)

    result = {
        "type": "1099_R",
        "source": str(pdf_path),
        "payer": "",
        "payer_tin": "",
        "recipient": "",
        "person": "unknown",
        "account": "",
        "gross_distribution": Decimal("0"),
        "taxable_amount": Decimal("0"),
        "federal_withheld": Decimal("0"),
        "distribution_code": "",
        "is_rollover": False,
        "is_ira": False,
        "state": "",
        "state_withheld": Decimal("0"),
        "state_distribution": Decimal("0"),
    }

    person = _identify_person(text)
    if person != "unknown":
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else ""
        result["person"] = person

    # Try to identify the payer from text
    if "FIDELITY" in text.upper():
        result["payer"] = "Fidelity Investments"

    # Determine if rollover or IRA distribution
    if "401(K)" in text.upper() or "401K" in text.upper():
        result["account"] = "401(k) Plan"
        result["is_rollover"] = True
    elif "TRADITIONAL" in text.upper() or "IRA" in text.upper():
        result["is_ira"] = True

    # Distribution code
    code_match = re.search(r"Distribution\s+code.*?\n\s*([A-Z0-9]+)\s*\n", text, re.IGNORECASE)
    if not code_match:
        # Look for isolated code after distribution code section
        if "\nG\n" in text or "\n G\n" in text:
            result["distribution_code"] = "G"
        elif "\n2\n" in text or "\n 2\n" in text:
            result["distribution_code"] = "2"
    else:
        result["distribution_code"] = code_match.group(1).strip()

    if result["distribution_code"] == "G":
        result["is_rollover"] = True

    # Amount: find "X,XXX.XX\nX,XXX.XX" pattern (box 1, 2a often equal)
    amount_pattern = re.search(
        r"([\d,]+\.00)\s*\n\s*([\d,]+\.00)", text
    )
    if amount_pattern:
        result["gross_distribution"] = _parse_dec(amount_pattern.group(1))
        result["taxable_amount"] = _parse_dec(amount_pattern.group(2))

    # Large amount for rollover
    if result["is_rollover"]:
        large_match = re.search(r"(\$[\d,]+\.\d{2})", text)
        if large_match:
            result["gross_distribution"] = _parse_dec(large_match.group(1))
            result["taxable_amount"] = Decimal("0")  # rollovers not taxable

    # Payer TIN
    tin_match = re.search(r"PAYER.*?TIN.*?(\d{2}-\d{7})", text, re.IGNORECASE)
    if not tin_match:
        tin_match = re.search(r"(\d{2}-\d{7})", text)
    if tin_match:
        result["payer_tin"] = tin_match.group(1)

    # State info
    state_match = re.search(r"VA-\d{2}-\d+", text)
    if state_match:
        result["state"] = "VA"

    return result


# ---------------------------------------------------------------------------
# 1099-INT Supplemental Data
# ---------------------------------------------------------------------------

def parse_1099_int_supplemental(pdf_path: Path) -> dict:
    """Parse Wealthfront supplemental 1099-INT data (accrued interest paid)."""
    text = _pdf_text(pdf_path)

    result = {
        "type": "1099_INT_SUPP",
        "source": str(pdf_path),
        "accrued_interest_paid": Decimal("0"),
        "deductible_amount": Decimal("0"),
    }

    # Total accrued interest paid
    total_match = re.search(r"Total\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})", text)
    if total_match:
        result["accrued_interest_paid"] = _parse_dec(total_match.group(1))
        result["deductible_amount"] = _parse_dec(total_match.group(2))

    return result


# ---------------------------------------------------------------------------
# 1099-INT: Interest Income (standalone — banks, credit unions, HYSA)
# ---------------------------------------------------------------------------

def parse_1099_int(pdf_path: Path) -> dict:
    """
    Parse a standalone Form 1099-INT (Interest Income).
    Works for Capital One, American Express, Chase, Ally, Marcus, etc.
    Uses IRS box label patterns rather than vendor-specific formatting.
    """
    text = _pdf_text(pdf_path)

    result = {
        "type": "1099_INT",
        "source": str(pdf_path),
        "payer": "",
        "payer_tin": "",
        "recipient": "",
        "person": "unknown",
        "interest_income": Decimal("0"),           # Box 1
        "early_withdrawal_penalty": Decimal("0"),   # Box 2
        "interest_on_us_bonds": Decimal("0"),       # Box 3
        "federal_withheld": Decimal("0"),           # Box 4
        "tax_exempt_interest": Decimal("0"),        # Box 8
    }

    person = _identify_person(text)
    if person != "unknown":
        result["person"] = person
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else SPOUSE_FULL

    tin_match = re.search(r"\b(\d{2}-\d{7})\b", text)
    if tin_match:
        result["payer_tin"] = tin_match.group(1)

    # Payer name: first substantial line before the EIN
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    for i, line in enumerate(lines):
        if re.match(r"\d{2}-\d{7}", line) and i > 0:
            result["payer"] = lines[i - 1]
            break

    # Box 1: Interest income
    box1_match = re.search(
        r"(?:box\s*1|1[\s\-]+interest\s+income)[^\d]*([\d,]+\.\d{2})",
        text, re.IGNORECASE
    )
    if box1_match:
        result["interest_income"] = _parse_dec(box1_match.group(1))
    else:
        # Fallback: largest reasonable amount in the doc
        amounts = _extract_all_amounts(text)
        candidates = [a for a in amounts if Decimal("0.01") <= a <= Decimal("999999")]
        if candidates:
            result["interest_income"] = max(candidates)

    # Box 4: Federal income tax withheld
    box4_match = re.search(
        r"(?:box\s*4|4[\s\-]+federal\s+income\s+tax\s+withheld)[^\d]*([\d,]+\.\d{2})",
        text, re.IGNORECASE
    )
    if box4_match:
        result["federal_withheld"] = _parse_dec(box4_match.group(1))

    return result


# ---------------------------------------------------------------------------
# 1099-K: Payment Card / Third Party Network (Airbnb, Stripe, PayPal, Square)
# ---------------------------------------------------------------------------

def parse_1099_k(pdf_path: Path) -> dict:
    """
    Parse a Form 1099-K (Payment Card and Third Party Network Transactions).
    Works for Airbnb, Stripe, PayPal, Square, Amazon, Etsy, and similar platforms.
    """
    text = _pdf_text(pdf_path)

    result = {
        "type": "1099_K",
        "source": str(pdf_path),
        "filer": "",
        "filer_tin": "",
        "recipient": "",
        "person": "unknown",
        "gross_amount": Decimal("0"),    # Box 1a
        "federal_withheld": Decimal("0"),  # Box 4
        "transaction_count": 0,          # Box 5b
    }

    person = _identify_person(text)
    if person != "unknown":
        result["person"] = person
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else SPOUSE_FULL

    # Identify platform
    t_upper = text.upper()
    for platform in ["AIRBNB", "STRIPE", "PAYPAL", "SQUARE", "VENMO", "AMAZON", "ETSY", "SHOPIFY"]:
        if platform in t_upper:
            result["filer"] = platform.title()
            break

    tin_match = re.search(r"\b(\d{2}-\d{7})\b", text)
    if tin_match:
        result["filer_tin"] = tin_match.group(1)

    # Box 1a: Gross amount of payment transactions
    box1a_patterns = [
        r"(?:box\s*1a|1a[\s\-]+gross\s+amount)[^\d]*([\d,]+\.\d{2})",
        r"gross\s+amount\s+of\s+(?:payment|transaction)[^\d]*([\d,]+\.\d{2})",
        r"gross\s+receipts[^\d]*([\d,]+\.\d{2})",
        r"gross\s+payment[^\d]*([\d,]+\.\d{2})",
    ]
    for pattern in box1a_patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["gross_amount"] = _parse_dec(m.group(1))
            break

    if result["gross_amount"] == Decimal("0"):
        amounts = _extract_all_amounts(text)
        large = [a for a in amounts if a > Decimal("1000")]
        if large:
            result["gross_amount"] = max(large)

    # Transaction count
    count_match = re.search(
        r"(?:number of transactions|transaction count)[^\d]*(\d+)", text, re.IGNORECASE
    )
    if count_match:
        result["transaction_count"] = int(count_match.group(1))

    return result


# ---------------------------------------------------------------------------
# 1099-MISC: Miscellaneous Information (Coinbase staking, royalties, prizes)
# ---------------------------------------------------------------------------

def parse_1099_misc(pdf_path: Path) -> dict:
    """
    Parse a Form 1099-MISC (Miscellaneous Information).
    Common sources: Coinbase (staking/rewards), royalties, prizes, rents.
    """
    text = _pdf_text(pdf_path)

    result = {
        "type": "1099_MISC",
        "source": str(pdf_path),
        "payer": "",
        "payer_tin": "",
        "recipient": "",
        "person": "unknown",
        "rents": Decimal("0"),            # Box 1
        "royalties": Decimal("0"),        # Box 2
        "other_income": Decimal("0"),     # Box 3 (Coinbase staking/rewards)
        "federal_withheld": Decimal("0"), # Box 4
    }

    person = _identify_person(text)
    if person != "unknown":
        result["person"] = person
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else SPOUSE_FULL

    tin_match = re.search(r"\b(\d{2}-\d{7})\b", text)
    if tin_match:
        result["payer_tin"] = tin_match.group(1)

    t_upper = text.upper()
    for payer in ["COINBASE", "PAYPAL", "TWITCH", "GOOGLE", "MICROSOFT", "APPLE"]:
        if payer in t_upper:
            result["payer"] = payer.title()
            break

    # Box 3: Other income (most common — Coinbase staking rewards)
    box3_match = re.search(
        r"(?:box\s*3|3[\s\-]+other\s+income)[^\d]*([\d,]+\.\d{2})",
        text, re.IGNORECASE
    )
    if box3_match:
        result["other_income"] = _parse_dec(box3_match.group(1))

    # Box 1: Rents
    box1_match = re.search(
        r"(?:box\s*1|1[\s\-]+rents)[^\d]*([\d,]+\.\d{2})", text, re.IGNORECASE
    )
    if box1_match:
        result["rents"] = _parse_dec(box1_match.group(1))

    # Box 2: Royalties
    box2_match = re.search(
        r"(?:box\s*2|2[\s\-]+royalties)[^\d]*([\d,]+\.\d{2})", text, re.IGNORECASE
    )
    if box2_match:
        result["royalties"] = _parse_dec(box2_match.group(1))

    # Fallback if no labeled boxes matched
    if result["other_income"] == Decimal("0") and result["rents"] == Decimal("0"):
        amounts = _extract_all_amounts(text)
        if amounts:
            result["other_income"] = max(amounts)

    return result


# ---------------------------------------------------------------------------
# 1099-CONSOLIDATED: Brokerage consolidated 1099 (Fidelity, Robinhood, Schwab,
#                    Vanguard, Wealthfront, E*TRADE, and others)
# ---------------------------------------------------------------------------

def parse_1099_consolidated(pdf_path: Path) -> dict:
    """
    Parse a consolidated Form 1099 from any brokerage.
    Extracts 1099-INT, 1099-DIV, and 1099-B summary amounts.
    Returns a result dict compatible with the existing brokerage_1099s section.
    """
    text = _pdf_text(pdf_path)

    result = {
        "type": "1099_CONSOLIDATED",
        "source": str(pdf_path),
        "broker": "",
        "account": "",
        "person": "unknown",
        "recipient": "",
        # 1099-INT fields
        "interest_income": Decimal("0"),
        "tax_exempt_interest": Decimal("0"),
        # 1099-DIV fields
        "total_ordinary_dividends": Decimal("0"),
        "qualified_dividends": Decimal("0"),
        "capital_gain_distributions": Decimal("0"),
        # 1099-B summary
        "short_term_gain_loss": Decimal("0"),
        "long_term_gain_loss": Decimal("0"),
        # Withholding
        "federal_withheld": Decimal("0"),
    }

    person = _identify_person(text)
    if person != "unknown":
        result["person"] = person
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else SPOUSE_FULL

    # Broker identification
    t_upper = text.upper()
    for broker in ["FIDELITY", "ROBINHOOD", "SCHWAB", "VANGUARD", "WEALTHFRONT",
                   "ETRADE", "E*TRADE", "MERRILL", "TD AMERITRADE", "WEBULL"]:
        if broker.replace("*", "") in t_upper.replace("*", ""):
            result["broker"] = broker.title()
            break

    # Account number
    acct_match = re.search(r"(?:account|acct)[\s#:\-]*([A-Z0-9\-]{6,20})", text, re.IGNORECASE)
    if acct_match:
        result["account"] = acct_match.group(1)

    # 1099-INT: Interest income
    for pattern in [
        r"1[\s\-]+interest\s+income[^\d]*([\d,]+\.\d{2})",
        r"total\s+interest\s+income[^\d]*([\d,]+\.\d{2})",
        r"interest\s+income[^\d\n]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["interest_income"] = _parse_dec(m.group(1))
            break

    # 1099-DIV: Total ordinary dividends
    for pattern in [
        r"1a[\s\-]+total\s+ordinary\s+dividends[^\d]*([\d,]+\.\d{2})",
        r"total\s+ordinary\s+dividends[^\d]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["total_ordinary_dividends"] = _parse_dec(m.group(1))
            break

    # 1099-DIV: Qualified dividends
    for pattern in [
        r"1b[\s\-]+qualified\s+dividends[^\d]*([\d,]+\.\d{2})",
        r"qualified\s+dividends[^\d]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["qualified_dividends"] = _parse_dec(m.group(1))
            break

    # 1099-B: Short-term and long-term net gain/loss
    # Look for summary rows with proceeds / cost / gain pattern
    st_match = re.search(
        r"short.term[^\n]*\n[^\n]*([\d,]+\.\d{2})[^\n]*([\d,]+\.\d{2})[^\n]*(-?[\d,]+\.\d{2})",
        text, re.IGNORECASE
    )
    if st_match:
        result["short_term_gain_loss"] = _parse_dec(st_match.group(3))

    lt_match = re.search(
        r"long.term[^\n]*\n[^\n]*([\d,]+\.\d{2})[^\n]*([\d,]+\.\d{2})[^\n]*(-?[\d,]+\.\d{2})",
        text, re.IGNORECASE
    )
    if lt_match:
        result["long_term_gain_loss"] = _parse_dec(lt_match.group(3))

    return result


# ---------------------------------------------------------------------------
# 1098: Mortgage Interest Statement (any servicer)
# ---------------------------------------------------------------------------

def parse_1098(pdf_path: Path) -> dict:
    """
    Parse a Form 1098 (Mortgage Interest Statement).
    Works for Mr. Cooper, Rocket/Quicken, Wells Fargo, Chase, PennyMac, etc.
    """
    text = _pdf_text(pdf_path)

    result = {
        "type": "1098",
        "source": str(pdf_path),
        "servicer": "",
        "servicer_tin": "",
        "account": "",
        "recipient": "",
        "person": "unknown",
        "mortgage_interest": Decimal("0"),           # Box 1
        "outstanding_principal": Decimal("0"),        # Box 2
        "mortgage_insurance_premiums": Decimal("0"),  # Box 5 (PMI)
        "points_paid": Decimal("0"),                  # Box 6
        "real_estate_taxes": Decimal("0"),            # Box 10
        "address": "",
    }

    person = _identify_person(text)
    if person != "unknown":
        result["person"] = person
        result["recipient"] = TAXPAYER_FULL if person == "taxpayer" else SPOUSE_FULL

    # Servicer identification
    t_norm = text.upper().replace(".", "").replace(" ", "")
    for servicer in ["MRCOOPER", "QUICKEN", "ROCKET", "WELLSFARGO",
                     "BANKOFAMERICA", "CHASE", "PENNYMAC", "LOANCARE", "NEWREZ"]:
        if servicer in t_norm:
            result["servicer"] = servicer.title()
            break

    tin_match = re.search(r"\b(\d{2}-\d{7})\b", text)
    if tin_match:
        result["servicer_tin"] = tin_match.group(1)

    # Property address
    addr_match = re.search(
        r"(?:address of property|property address)[^\n]*\n([^\n]+)", text, re.IGNORECASE
    )
    if addr_match:
        result["address"] = addr_match.group(1).strip()
    else:
        addr_match = re.search(
            r"(\d+\s+\w+(?:\s+\w+)*\s+(?:Way|Dr|Drive|St|Street|Ave|Avenue|"
            r"Blvd|Rd|Road|Ln|Lane|Ct|Court|Pl|Place)[^\n,]*)", text, re.IGNORECASE
        )
        if addr_match:
            result["address"] = addr_match.group(1).strip()

    # Box 1: Mortgage interest received
    for pattern in [
        r"(?:box\s*1|1[\s\-]+mortgage\s+interest\s+received)[^\d]*([\d,]+\.\d{2})",
        r"mortgage\s+interest\s+received[^\d]*([\d,]+\.\d{2})",
        r"mortgage\s+interest[^\d]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["mortgage_interest"] = _parse_dec(m.group(1))
            break

    # Box 5: Mortgage insurance premiums (PMI)
    for pattern in [
        r"(?:box\s*5|5[\s\-]+mortgage\s+insurance)[^\d]*([\d,]+\.\d{2})",
        r"mortgage\s+insurance\s+premium[^\d]*([\d,]+\.\d{2})",
        r"\bpmi\b[^\d]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["mortgage_insurance_premiums"] = _parse_dec(m.group(1))
            break

    # Box 10: Real estate taxes
    for pattern in [
        r"(?:box\s*10|10[\s\-]+real\s+estate\s+taxes)[^\d]*([\d,]+\.\d{2})",
        r"real\s+estate\s+taxes[^\d]*([\d,]+\.\d{2})",
        r"property\s+tax(?:es)?[^\d]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["real_estate_taxes"] = _parse_dec(m.group(1))
            break

    # Box 2: Outstanding principal
    for pattern in [
        r"(?:box\s*2|2[\s\-]+outstanding\s+mortgage\s+principal)[^\d]*([\d,]+\.\d{2})",
        r"outstanding\s+(?:mortgage\s+)?principal[^\d]*([\d,]+\.\d{2})",
    ]:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            result["outstanding_principal"] = _parse_dec(m.group(1))
            break

    return result


# ---------------------------------------------------------------------------
# Generic dispatcher
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Schedule K-1 (Form 1065) Parser
# ---------------------------------------------------------------------------

def parse_k1_1065(pdf_path: Path) -> dict:
    """
    Parse Schedule K-1 (Form 1065) partnership income documents.

    These are complex multi-page PDFs. We extract:
    - Partnership name and EIN
    - Partner name
    - Partner's share percentages
    - Key income/loss line items from Part III
    - Capital account analysis from Part L
    - Other deductions (Box 13)
    - Investment income (Box 20 Code A)

    Handles both individual K-1s (like Invest Ventures) and consolidated
    K-1 packages (like consolidated fund admin).
    """
    import fitz

    doc = fitz.open(pdf_path)
    result = {
        "type": "K1_1065",
        "source": str(pdf_path),
        "partnerships": [],
    }

    # Collect all text blocks with positions across all pages
    all_page_data = []
    for page_idx in range(len(doc)):
        page = doc[page_idx]
        text = page.get_text()
        all_page_data.append({"page": page_idx, "text": text})

    # Find K-1 form pages: must be the FEDERAL Form 1065 K-1 (not NY IT-204-IP/CP)
    k1_pages = []
    for pd_item in all_page_data:
        t = pd_item["text"].lower()
        # Must have the federal K-1 marker and NOT be a NY state form
        is_federal_k1 = (
            ("form 1065" in t or "schedule k-1" in t)
            and ("partner's share of current year income" in t
                 or "ordinary business income" in t)
            and "it-204" not in t  # exclude NY state forms
            and "department of taxation and finance" not in t  # exclude NY state
        )
        if is_federal_k1:
            k1_pages.append(pd_item)

    # Process each K-1 form page
    for k1_page in k1_pages:
        page_idx = k1_page["page"]
        page = doc[page_idx]

        # Extract positioned text blocks for field mapping
        blocks_data = []
        for b in page.get_text("dict")["blocks"]:
            if "lines" in b:
                for line in b["lines"]:
                    text_str = " ".join([span["text"] for span in line["spans"]])
                    if text_str.strip() and not text_str.strip().startswith(("~", "}")):
                        x = line["bbox"][0]
                        y = line["bbox"][1]
                        blocks_data.append({"x": x, "y": y, "text": text_str.strip()})

        partnership = {
            "partnership_name": "",
            "partnership_ein": "",
            "partner_name": "",
            "partner_share_pct": Decimal("0"),
            "ordinary_business_income": Decimal("0"),
            "interest_income": Decimal("0"),
            "ordinary_dividends": Decimal("0"),
            "qualified_dividends": Decimal("0"),
            "net_st_capital_gain": Decimal("0"),
            "net_lt_capital_gain": Decimal("0"),
            "other_income": Decimal("0"),
            "other_deductions": Decimal("0"),
            "tax_exempt_income": Decimal("0"),
            "distributions": Decimal("0"),
            "investment_income_20a": Decimal("0"),
            "portfolio_deductions_13ae": Decimal("0"),
            "capital_contributed": Decimal("0"),
            "ending_capital_account": Decimal("0"),
            "beginning_capital_account": Decimal("0"),
            "current_year_net_income": Decimal("0"),
            "source": str(pdf_path),
        }

        # Extract partnership name and EIN from positioned text
        full_text = k1_page["text"]

        # Partnership EIN - look for pattern like XX-XXXXXXX near top
        ein_matches = re.findall(r"\b(\d{2}-\d{7})\b", full_text)
        if ein_matches:
            partnership["partnership_ein"] = ein_matches[0]

        # Partnership name: in Part I (y ~ 150-230, x < 200)
        # This is the B field: "Partnership's name, address..."
        # Partner name: in Part II (y ~ 280-380)
        partnership_name_candidates = []
        partner_name_found = False

        skip_words = {
            "department", "internal revenue", "schedule k-1",
            "form 1065", "see separate", "beginning", "ending",
            "ordinary business", "net rental", "guaranteed",
            "partner's", "check if", "check this", "for calendar",
            "part i", "part ii", "part iii", "information about",
            "credits", "other net", "interest income",
            "qualified", "dividend", "royalt", "capital gain",
            "section 1", "other income", "deduction",
            "alternative", "tax-exempt", "distribution",
            "foreign", "more than", "self-employment",
            "beginning capital", "ending capital",
            "capital contributed", "current year",
            "other increase", "withdrawal", "did the partner",
            "paperwork reduction", "www.irs.gov",
            "created", "lha", "for irs",
            "nonrecourse", "recourse", "financing",
            "if this partner", "what type",
            "domestic", "foreign partner",
            "general partner", "limited partner",
            "member-manager", "member",
            "omb no", "amended", "final",
            "profit", "loss", "capital",
            "sale or", "exchange",
            "if \"yes\"", "attach statement",
            "net section", "partnership's",
            "irs center", "filed return",
        }

        for bd in sorted(blocks_data, key=lambda b: (b["y"], b["x"])):
            txt = bd["text"]

            # Skip form labels
            txt_lower = txt.lower()
            is_form_label = False
            for skip in skip_words:
                if skip in txt_lower:
                    # Don't match partial words like "capital" in "Capitalize"
                    # Only skip if it looks like a form label, not a partnership name
                    idx = txt_lower.find(skip)
                    end_idx = idx + len(skip)
                    # Check if the skip word is at a word boundary
                    before_ok = (idx == 0 or not txt_lower[idx-1].isalpha())
                    after_ok = (end_idx >= len(txt_lower) or not txt_lower[end_idx].isalpha())
                    if before_ok and after_ok:
                        is_form_label = True
                        break
            if is_form_label:
                continue
            # Skip EIN, percentages, numbers, markers
            if re.match(r"^\d{2}-\d{7}$", txt) or re.match(r"^\d+\.\d{5,}$", txt):
                continue
            if re.match(r"^[\d.$,%*()]+$", txt):
                continue
            if txt in ("X", "E-FILE") or re.match(r"^\d{6,}", txt):
                continue

            # Partnership name region: y between 150-230, x < 200 (left side of Part I)
            if 140 < bd["y"] < 230 and bd["x"] < 250 and len(txt) > 5:
                # Skip addresses, zip codes, masked EINs, state+zip patterns
                if re.match(r"^\d+\s", txt) or "**-***" in txt:
                    continue
                if re.search(r",\s*[A-Z]{2}\s+\d{5}", txt):  # City, ST XXXXX
                    continue
                if "PO BOX" in txt.upper():
                    continue
                if "E-FILE" in txt.upper() or "e-file" in txt.lower():
                    continue
                if re.match(r"^RE:", txt):
                    continue
                partnership_name_candidates.append(txt)

            # Partner name region: y between 280-380
            if 280 < bd["y"] < 400 and len(txt) > 5:
                entity_lower = BUSINESS_ENTITY_NAME.lower()
                tp_lower = TAXPAYER_LAST.lower()
                if entity_lower and (entity_lower in txt.lower() or tp_lower in txt.lower()):
                    partnership["partner_name"] = txt.split(" E0")[0].strip()
                    partner_name_found = True

        # Use the best partnership name candidate
        if partnership_name_candidates:
            # Prefer longer names (more descriptive)
            partnership["partnership_name"] = max(partnership_name_candidates, key=len)

        # Extract numerical values from positioned blocks
        # Values on the right side of the form (x > 400) correspond to Part III line items
        right_values = sorted(
            [b for b in blocks_data if b["x"] > 400 and re.match(r"^[\d,.\-()$]+\.?$", b["text"].strip())],
            key=lambda b: b["y"]
        )

        # Also get values in the middle (capital account section, x ~ 200-350)
        mid_values = sorted(
            [b for b in blocks_data if 200 < b["x"] < 400 and re.match(r"^[\d,.\-()]+\.?$", b["text"].strip())],
            key=lambda b: b["y"]
        )

        # Extract partnership share percentages
        pct_blocks = [b for b in blocks_data if re.match(r"^\d+\.\d{5,}$", b["text"])]
        if pct_blocks:
            # The ending profit % is the most relevant
            for pb in pct_blocks:
                pct_val = _parse_dec(pb["text"])
                if pct_val > Decimal("0"):
                    partnership["partner_share_pct"] = pct_val

        # Capital account values (from L section, typically y=570-700 range)
        # The section has: Beginning, Contributed, Current year income, Other, Withdrawals, Ending
        # Values appear at x~200-350 with specific y positions
        capital_vals = sorted(
            [b for b in blocks_data
             if 200 < b["x"] < 360
             and 560 < b["y"] < 700
             and re.match(r"^[\d,.\-()]+\.?$", b["text"].strip())],
            key=lambda b: b["y"]
        )
        # Map by y-position: beginning (~576), contributed (~636), income (~648), ending (~684)
        for b in capital_vals:
            val = _parse_dec(b["text"])
            y = b["y"]
            if y < 600:
                partnership["beginning_capital_account"] = val
            elif 620 < y < 645:
                partnership["capital_contributed"] = val
            elif 645 <= y < 670:
                partnership["current_year_net_income"] = val
            elif y >= 670:
                partnership["ending_capital_account"] = val

        # Box 13 Code AE (portfolio deductions) and Box 20 Code A (investment income)
        # These appear in the right-side Part III area
        for b in blocks_data:
            txt = b["text"]
            # Box 13 Code AE - often "AE   *          54" or standalone
            ae_match = re.match(r"AE\s+\*?\s*(\d+)\.?", txt)
            if ae_match:
                partnership["portfolio_deductions_13ae"] = _parse_dec(ae_match.group(1))

            # Box 20 Code A investment income
            # Can be "A  259." in one block, or "A" and "259." in adjacent blocks
            if b["x"] > 400 and b["y"] > 250:
                a_match = re.match(r"^A\s+(\d+)\.?$", txt)
                if a_match:
                    val = _parse_dec(a_match.group(1))
                    if val > Decimal("0"):
                        partnership["investment_income_20a"] = val

        # Handle Box 20 Code A when split across blocks:
        # "20" label at ~y=340, "A" code at ~y=348, value "259." at y=348 x=483
        for b in blocks_data:
            if b["text"].strip() == "A" and b["x"] > 440 and b["y"] > 340:
                # Look for a numerical value on the same line, clearly to the right (>15px gap)
                for b2 in blocks_data:
                    if (abs(b2["y"] - b["y"]) < 5
                        and b2["x"] > b["x"] + 15
                        and re.match(r"^[\d,]+\.?$", b2["text"].strip())):
                        val = _parse_dec(b2["text"])
                        if val > Decimal("0"):
                            partnership["investment_income_20a"] = val
                        break

        # Look in supplemental pages for additional detail
        # Check pages after the K-1 form for deduction details
        for pd_item in all_page_data:
            supp_text = pd_item["text"]
            if "BOX 13, CODE AE" in supp_text:
                ae_amounts = re.findall(r"TOTAL TO SCHEDULE K-1.*?(\d+)\.", supp_text)
                if ae_amounts:
                    partnership["portfolio_deductions_13ae"] = _parse_dec(ae_amounts[0])

        # Only add if we found meaningful data
        if partnership["partnership_name"] or partnership["partnership_ein"]:
            result["partnerships"].append(partnership)

    doc.close()

    # Also check the summary page for fund listing (consolidated package style)
    if not result["partnerships"]:
        # Fallback: extract basic info from the full document
        full_text = "\n".join(pd_item["text"] for pd_item in all_page_data)
        if "k-1" in full_text.lower():
            result["partnerships"].append({
                "partnership_name": "Unknown Partnership",
                "partnership_ein": "",
                "partner_name": BUSINESS_ENTITY_NAME,
                "partner_share_pct": Decimal("0"),
                "ordinary_business_income": Decimal("0"),
                "interest_income": Decimal("0"),
                "ordinary_dividends": Decimal("0"),
                "qualified_dividends": Decimal("0"),
                "net_st_capital_gain": Decimal("0"),
                "net_lt_capital_gain": Decimal("0"),
                "other_income": Decimal("0"),
                "other_deductions": Decimal("0"),
                "tax_exempt_income": Decimal("0"),
                "distributions": Decimal("0"),
                "investment_income_20a": Decimal("0"),
                "portfolio_deductions_13ae": Decimal("0"),
                "capital_contributed": Decimal("0"),
                "ending_capital_account": Decimal("0"),
                "beginning_capital_account": Decimal("0"),
                "current_year_net_income": Decimal("0"),
                "source": str(pdf_path),
            })

    return result


def parse_document(path: Path) -> Optional[dict]:
    """
    Classify and parse a single tax document.
    Returns a dict with extracted data, or None if unrecognized.
    """
    path = Path(path)

    if not path.exists():
        return None

    if path.suffix.lower() in (".xls", ".xlsx"):
        return parse_wealthfront_xls(path)

    try:
        text = _pdf_text(path)
    except Exception as e:
        return {"type": "ERROR", "source": str(path), "error": str(e)}

    doc_type = classify_document(path, text)

    if doc_type == "W2":
        return parse_w2(path)
    elif doc_type == "W2_GUSTO":
        return parse_w2_gusto(path)
    elif doc_type == "W2_ADP":
        return parse_w2_adp(path)
    elif doc_type == "1099_INT":
        return parse_1099_int(path)
    elif doc_type == "1099_K":
        return parse_1099_k(path)
    elif doc_type == "1099_MISC":
        return parse_1099_misc(path)
    elif doc_type == "1099_CONSOLIDATED":
        return parse_1099_consolidated(path)
    elif doc_type == "1098":
        return parse_1098(path)
    elif doc_type == "CC_CHASE_UNITED":
        return {"type": "CC_CHASE_UNITED", "transactions": parse_cc_chase(path), "source": str(path)}
    elif doc_type == "WEALTHFRONT_1099":
        return parse_wealthfront_1099(path)
    elif doc_type == "RENT_STATEMENT":
        return parse_rent_statement(path)
    elif doc_type == "1099_NEC":
        return parse_1099_nec(path)
    elif doc_type in ("1099_R_ROLLOVER", "1099_R_IRA"):
        return parse_1099_r(path)
    elif doc_type == "1099_INT_SUPP":
        return parse_1099_int_supplemental(path)
    elif doc_type == "K1_1065":
        return parse_k1_1065(path)
    elif doc_type == "1095_B":
        return {"type": "1095_B", "source": str(path), "note": "Health coverage confirmation — no tax impact."}
    else:
        return {"type": "UNKNOWN", "source": str(path), "doc_type_detected": doc_type}
