"""Markdown formatter for the tax summary document."""

import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from tax_agent.taxpayer_config import (
    TAXPAYER_FULL,
    SPOUSE_FULL,
    FILING_STATUS,
    FILING_ADDRESS,
    BUSINESS_CARD_LABEL,
    BUSINESS_CARD_LAST4,
    BUSINESS_ENTITY_NAME,
)


def _fmt(amount: Decimal | float | int) -> str:
    """Format as currency."""
    return f"${Decimal(str(amount)):,.2f}"


def _pct(ratio: Decimal) -> str:
    return f"{float(ratio) * 100:.1f}%"


def generate_markdown(
    tax_data: dict,
    document_registry: list[dict],
    open_questions: list[str],
    generated_at: str,
    run_mode: str,
    changed_files: list[str],
) -> str:
    """
    Generate the full TAX_SUMMARY_2025.md content.

    tax_data keys:
        income_taxpayer, income_spouse, business_expenses,
        home_office, investments, deductions, credits, withholdings
    """
    lines = []

    # ── Header ──────────────────────────────────────────────────────────────
    lines += [
        "# Tax Summary 2025",
        "",
        f"**Generated:** {generated_at}  ",
        f"**Run mode:** {run_mode}  ",
    ]
    if run_mode == "incremental" and changed_files:
        lines.append(f"**Updated sections from:** {', '.join(Path(f).name for f in changed_files)}  ")
    lines += ["", "---", ""]

    # ── Filing Status ────────────────────────────────────────────────────────
    lines += [
        "## Filing Status",
        "",
        "| Field | Value |",
        "|-------|-------|",
        "| Tax Year | 2025 |",
        f"| Filing Status | {FILING_STATUS} |",
        f"| Taxpayer | {TAXPAYER_FULL} |",
        f"| Spouse | {SPOUSE_FULL} |",
        f"| Primary Address | {FILING_ADDRESS} *(as of filing)* |",
        "",
    ]

    # ── Income ───────────────────────────────────────────────────────────────
    lines += ["## Income", ""]

    # Taxpayer's W-2s
    tp_w2s = tax_data.get("income_taxpayer", {}).get("w2", [])
    tp_nec = tax_data.get("income_taxpayer", {}).get("nec_1099", [])
    tp_ira = tax_data.get("income_taxpayer", {}).get("ira_distributions", [])
    tp_w2_total = sum(w.get("wages", Decimal("0")) for w in tp_w2s)

    spouse_w2s = tax_data.get("income_spouse", {}).get("w2", [])
    spouse_nec = tax_data.get("income_spouse", {}).get("nec_1099", [])
    spouse_w2_total = sum(w.get("wages", Decimal("0")) for w in spouse_w2s)

    lines += [f"### {TAXPAYER_FULL}", ""]

    if tp_w2s:
        lines += [
            "#### W-2 Income",
            "",
            "| Employer | EIN | Wages (Box 1) | Fed Withheld | State | State Withheld | Source |",
            "|----------|-----|---------------|-------------|-------|---------------|--------|",
        ]
        for w in tp_w2s:
            lines.append(
                f"| {w.get('employer', '—')} | {w.get('ein', '—')} "
                f"| {_fmt(w.get('wages', 0))} "
                f"| {_fmt(w.get('federal_withheld', 0))} "
                f"| {w.get('state', '—')} "
                f"| {_fmt(w.get('state_withheld', 0))} "
                f"| `{Path(w.get('source', '')).name}` |"
            )
        lines += [
            f"| **TOTAL** | | **{_fmt(tp_w2_total)}** | "
            f"**{_fmt(sum(w.get('federal_withheld', Decimal('0')) for w in tp_w2s))}** | | | |",
            "",
        ]
        # Box 12 notes
        box12_notes = []
        for w in tp_w2s:
            for code, amt in w.get("box12", {}).items():
                label = {"C": "Taxable group-term life", "D": "401(k) deferrals",
                         "DD": "Employer health insurance"}.get(code, code)
                box12_notes.append(f"  - **{w.get('employer', '?')}** Box 12 Code {code} ({label}): {_fmt(amt)}")
        if box12_notes:
            lines += ["**Box 12 Details:**", ""] + box12_notes + [""]

    if tp_nec:
        lines += ["#### 1099-NEC Income (Nonemployee Compensation)", ""]
        for n in tp_nec:
            lines.append(
                f"- **{n.get('payer', '—')}**: {_fmt(n.get('nonemployee_compensation', 0))}  "
                f"*(Source: `{Path(n.get('source', '')).name}`)*"
            )
        lines.append("")

    if tp_ira:
        lines += ["#### Retirement Distributions (1099-R)", ""]
        for r in tp_ira:
            is_rollover = r.get("is_rollover", False)
            code = r.get("distribution_code", "?")
            gross = r.get("gross_distribution", Decimal("0"))
            taxable = r.get("taxable_amount", Decimal("0"))
            lines.append(
                f"- **{r.get('account', r.get('payer', '—'))}** "
                f"(Code {code}): Gross {_fmt(gross)}, Taxable {_fmt(taxable)}  "
                f"{'⚠️ *Rollover — not taxable if completed timely*' if is_rollover else '⚠️ *Verify taxable amount and penalty applicability*'}  "
                f"*(Source: `{Path(r.get('source', '')).name}`)*"
            )
        lines.append("")

    # Taxpayer subtotal
    tp_nec_total = sum(n.get("nonemployee_compensation", Decimal("0")) for n in tp_nec)
    tp_ira_taxable = sum(
        r.get("taxable_amount", Decimal("0")) for r in tp_ira if not r.get("is_rollover", False)
    )
    tp_total = tp_w2_total + tp_nec_total + tp_ira_taxable
    lines += [
        f"**Taxpayer subtotal:** {_fmt(tp_total)} *(W-2: {_fmt(tp_w2_total)} + "
        f"NEC: {_fmt(tp_nec_total)} + IRA distributions: {_fmt(tp_ira_taxable)})*",
        "",
    ]

    # Spouse section
    lines += [f"### {SPOUSE_FULL} (Spouse)", ""]
    if spouse_w2s:
        lines += [
            "#### W-2 Income",
            "",
            "| Employer | EIN | Wages (Box 1) | Fed Withheld | State | State Withheld | Source |",
            "|----------|-----|---------------|-------------|-------|---------------|--------|",
        ]
        for w in spouse_w2s:
            lines.append(
                f"| {w.get('employer', '—')} | {w.get('ein', '—')} "
                f"| {_fmt(w.get('wages', 0))} "
                f"| {_fmt(w.get('federal_withheld', 0))} "
                f"| {w.get('state', '—')} "
                f"| {_fmt(w.get('state_withheld', 0))} "
                f"| `{Path(w.get('source', '')).name}` |"
            )
        lines += ["", f"**Spouse subtotal:** {_fmt(spouse_w2_total)}", ""]
    else:
        lines += [
            "> ⚠️ **No W-2 or income documents parsed for spouse yet.** "
            "See Open Questions section.",
            "",
        ]

    if spouse_nec:
        lines += ["#### 1099-NEC Income (Spouse)", ""]
        for n in spouse_nec:
            lines.append(f"- **{n.get('payer', '—')}**: {_fmt(n.get('nonemployee_compensation', 0))}")
        lines.append("")

    # Combined total
    total_income = tp_total + spouse_w2_total + sum(
        n.get("nonemployee_compensation", Decimal("0")) for n in spouse_nec
    )
    lines += [
        "---",
        f"**Combined Household W-2 + 1099 Income: {_fmt(total_income)}**",
        "*(Excludes investment income — see section below)*",
        "",
    ]

    # ── Business Expenses ────────────────────────────────────────────────────
    lines += ["## Business Expenses", ""]

    biz = tax_data.get("business_expenses", {})
    cc_txs = biz.get("credit_card_transactions", [])
    cc_total = sum(t.get("amount", Decimal("0")) for t in cc_txs)

    lines += [
        f"> All charges on the {BUSINESS_CARD_LABEL} (acct ending **{BUSINESS_CARD_LAST4}**) "
        "are treated as business expenses per household policy.  ",
        f"> Cardholder: {TAXPAYER_FULL} / {BUSINESS_ENTITY_NAME}",
        "",
        "### Credit Card Transactions by Month",
        "",
        "| Month | Transactions | Total |",
        "|-------|-------------|-------|",
    ]

    by_month: dict[str, list] = defaultdict(list)
    for tx in cc_txs:
        # Determine month from source filename
        src = Path(tx.get("source", "")).name
        # filename: YYYYMMDD-statements-XXXX-.pdf
        month_match = re.match(r"(\d{4})(\d{2})\d{2}", src)
        if month_match:
            year, mon = month_match.group(1), month_match.group(2)
            month_key = f"{year}-{mon}"
        else:
            month_key = "Unknown"
        by_month[month_key].append(tx)

    for month_key in sorted(by_month):
        txs = by_month[month_key]
        month_total = sum(t.get("amount", Decimal("0")) for t in txs)
        try:
            dt = datetime.strptime(month_key, "%Y-%m")
            month_label = dt.strftime("%b %Y")
        except Exception:
            month_label = month_key
        lines.append(f"| {month_label} | {len(txs)} | {_fmt(month_total)} |")

    lines += [
        f"| **TOTAL** | **{len(cc_txs)}** | **{_fmt(cc_total)}** |",
        "",
    ]

    # Top merchants
    merchant_totals: dict[str, Decimal] = defaultdict(Decimal)
    for tx in cc_txs:
        desc = tx.get("description", "Unknown")
        merchant = _normalize_merchant(desc)
        merchant_totals[merchant] += tx.get("amount", Decimal("0"))

    top_merchants = sorted(merchant_totals.items(), key=lambda x: -x[1])[:20]

    lines += [
        "### Top Merchants / Categories",
        "",
        "| Merchant | Total Spent |",
        "|----------|------------|",
    ]
    for merchant, total in top_merchants:
        lines.append(f"| {merchant} | {_fmt(total)} |")
    lines += ["", f"**Total business card spend: {_fmt(cc_total)}**", ""]

    # Detailed transaction table (collapsed / reference)
    lines += [
        "<details>",
        "<summary>All Business Card Transactions (click to expand)</summary>",
        "",
        "| Date | Description | Amount | Source |",
        "|------|-------------|--------|--------|",
    ]
    for tx in cc_txs:
        src_name = Path(tx.get("source", "")).name
        lines.append(
            f"| {tx.get('date', '?')} "
            f"| {tx.get('description', '?')[:60]} "
            f"| {_fmt(tx.get('amount', 0))} "
            f"| `{src_name}` |"
        )
    lines += ["", "</details>", ""]

    # ── Home Office Deduction ────────────────────────────────────────────────
    lines += ["## Home Office Deduction", ""]
    ho = tax_data.get("home_office", {})

    if ho:
        lines += [
            f"**Property:** {ho.get('address', '—')}  ",
            f"**Period:** {ho.get('period', '—')}  ",
            f"**Office space:** {ho.get('office_sqft', '—')} sq ft  ",
            f"**Total apartment:** {ho.get('total_sqft', '—')} sq ft  ",
            f"**Business use ratio:** {ho.get('business_use_pct', '—')} "
            f"({ho.get('office_sqft', '—')} ÷ {ho.get('total_sqft', '—')})  ",
            "",
            "### Calculation",
            "",
            "| Expense | Total Paid | Business % | Deductible |",
            "|---------|-----------|------------|-----------|",
            f"| Rent ({ho.get('months', '?')} months × {_fmt(ho.get('monthly_rent', 0))}) "
            f"| {_fmt(ho.get('total_rent_paid', 0))} "
            f"| {ho.get('business_use_pct', '—')} "
            f"| {_fmt(ho.get('deductible_rent', 0))} |",
        ]

        for exp in ho.get("other_expenses", []):
            lines.append(
                f"| {exp['description']} "
                f"| {_fmt(exp['total'])} "
                f"| {ho.get('business_use_pct', '—')} "
                f"| {_fmt(exp['deductible'])} |"
            )

        lines += [
            f"| **Total** | **{_fmt(ho.get('total_rent_paid', 0) + ho.get('total_other_expenses', 0))}** "
            f"| | **{_fmt(ho.get('total_deductible', 0))}** |",
            "",
            f"**Total Home Office Deduction: {_fmt(ho.get('total_deductible', 0))}**",
            "",
            "> ⚠️ *Internet/utilities billed separately or on a personal card during this period may add "
            "to this deduction — verify and add manually.*",
            "",
        ]
    else:
        lines += [
            "> *No home office configured. To add one, edit `HOME_OFFICE` in `tax_agent/taxpayer_config.py`.*",
            "",
        ]

    # ── Investment Income & Activity ─────────────────────────────────────────
    lines += ["## Investment Income & Activity", ""]

    inv = tax_data.get("investments", {})
    wf_1099s = inv.get("brokerage_1099s", [])
    xls_data = inv.get("capital_gains_xls", [])

    if wf_1099s:
        lines += [
            "### 1099-INT / 1099-DIV (Brokerage)",
            "",
            "| Account | Interest Income | Ordinary Dividends | Qualified Dividends | Source |",
            "|---------|----------------|-------------------|--------------------|---------||",
        ]
        total_int = Decimal("0")
        total_div = Decimal("0")
        total_qdiv = Decimal("0")
        for w in wf_1099s:
            interest = w.get("interest_income", Decimal("0"))
            div = w.get("total_ordinary_dividends", Decimal("0"))
            qdiv = w.get("qualified_dividends", Decimal("0"))
            total_int += interest
            total_div += div
            total_qdiv += qdiv
            lines.append(
                f"| {w.get('account', '—')} "
                f"| {_fmt(interest)} "
                f"| {_fmt(div)} "
                f"| {_fmt(qdiv)} "
                f"| `{Path(w.get('source', '')).name}` |"
            )
        lines += [
            f"| **TOTAL** | **{_fmt(total_int)}** | **{_fmt(total_div)}** | **{_fmt(total_qdiv)}** | |",
            "",
        ]

    if xls_data:
        lines += [
            "### 1099-B Capital Gains/Losses",
            "",
            "| Account | Short-Term Net | Long-Term Net | Overall Net | Transactions | Source |",
            "|---------|--------------|--------------|------------|-------------|--------|",
        ]
        total_st = Decimal("0")
        total_lt = Decimal("0")
        for x in xls_data:
            st = x.get("short_term_total", Decimal("0"))
            lt = x.get("long_term_total", Decimal("0"))
            total_st += st
            total_lt += lt
            lines.append(
                f"| {x.get('account', '—')} "
                f"| {_fmt(st)} "
                f"| {_fmt(lt)} "
                f"| {_fmt(x.get('net_total', Decimal('0')))} "
                f"| {x.get('transaction_count', '?')} "
                f"| `{Path(x.get('source', '')).name}` |"
            )
        lines += [
            f"| **TOTAL** | **{_fmt(total_st)}** | **{_fmt(total_lt)}** "
            f"| **{_fmt(total_st + total_lt)}** | | |",
            "",
            "> *Short-term gains taxed as ordinary income. Long-term gains taxed at preferential rates.*  ",
            "> *Net capital losses limited to $3,000/year against ordinary income; excess carries forward.*",
            "",
        ]

    rollover_1099s = inv.get("rollover_1099s", [])
    if rollover_1099s:
        lines += ["### Retirement Rollovers (Non-Taxable)", ""]
        for r in rollover_1099s:
            lines.append(
                f"- **{r.get('account', r.get('payer', '—'))}** — "
                f"Gross distribution: {_fmt(r.get('gross_distribution', 0))}  "
                f"Code G (direct rollover) — **NOT taxable if timely completed**  "
                f"*(Source: `{Path(r.get('source', '')).name}`)*"
            )
        lines.append("")

    # 1099-INT supplemental
    supp = inv.get("interest_supplemental", [])
    if supp:
        lines += ["### Accrued Interest Paid (Deductible)", ""]
        for s in supp:
            lines.append(
                f"- Deductible accrued interest paid: {_fmt(s.get('deductible_amount', 0))}  "
                f"*(Source: `{Path(s.get('source', '')).name}`)*"
            )
        lines.append("")

    # ── Interest Income (standalone 1099-INT) ────────────────────────────────
    interest_1099s = tax_data.get("interest_1099s", [])
    if interest_1099s:
        lines += ["### Interest Income (1099-INT)", ""]
        total_interest = Decimal("0")
        for doc in interest_1099s:
            amt = doc.get("interest_income", Decimal("0"))
            total_interest += amt
            payer = doc.get("payer", "—") or Path(doc.get("source", "")).stem
            lines.append(
                f"- **{payer}**: {_fmt(amt)}  "
                f"*(Source: `{Path(doc.get('source', '')).name}`)*"
            )
        lines += [f"**Total interest income: {_fmt(total_interest)}**", ""]

    # ── 1099-K Income ─────────────────────────────────────────────────────────
    income_1099k = tax_data.get("income_1099k", [])
    if income_1099k:
        lines += ["### 1099-K Income (Payment Platforms)", ""]
        for doc in income_1099k:
            gross = doc.get("gross_amount", Decimal("0"))
            filer = doc.get("filer", "—") or Path(doc.get("source", "")).stem
            txn_count = doc.get("transaction_count", 0)
            count_str = f", {txn_count} transactions" if txn_count else ""
            lines.append(
                f"- **{filer}**: {_fmt(gross)}{count_str}  "
                f"*(Source: `{Path(doc.get('source', '')).name}`)*"
            )
        lines += [
            "",
            "> ⚠️ *1099-K gross receipts include platform fees and refunds. "
            "Net income (after expenses) is what's taxable — reconcile with business records.*",
            "",
        ]

    # ── 1099-MISC Income ──────────────────────────────────────────────────────
    income_1099misc = tax_data.get("income_1099misc", [])
    if income_1099misc:
        lines += ["### 1099-MISC Income", ""]
        for doc in income_1099misc:
            other = doc.get("other_income", Decimal("0"))
            rents = doc.get("rents", Decimal("0"))
            royalties = doc.get("royalties", Decimal("0"))
            payer = doc.get("payer", "—") or Path(doc.get("source", "")).stem
            if other:
                lines.append(
                    f"- **{payer}** (Box 3 Other Income): {_fmt(other)}  "
                    f"*(Source: `{Path(doc.get('source', '')).name}`)*"
                )
            if rents:
                lines.append(f"- **{payer}** (Box 1 Rents): {_fmt(rents)}")
            if royalties:
                lines.append(f"- **{payer}** (Box 2 Royalties): {_fmt(royalties)}")
        lines.append("")

    # ── 1098 Mortgage Interest ────────────────────────────────────────────────
    mortgage_1098 = tax_data.get("mortgage_1098", [])
    if mortgage_1098:
        lines += ["### Mortgage Interest (Form 1098)", ""]
        for doc in mortgage_1098:
            servicer = doc.get("servicer", "—") or Path(doc.get("source", "")).stem
            interest = doc.get("mortgage_interest", Decimal("0"))
            pmi = doc.get("mortgage_insurance_premiums", Decimal("0"))
            taxes = doc.get("real_estate_taxes", Decimal("0"))
            address = doc.get("address", "")
            if address:
                lines.append(f"**Property:** {address}  ")
            lines += [
                f"- Mortgage interest (Box 1): {_fmt(interest)}",
            ]
            if pmi:
                lines.append(f"- Mortgage insurance premiums / PMI (Box 5): {_fmt(pmi)}")
            if taxes:
                lines.append(f"- Real estate taxes paid (Box 10): {_fmt(taxes)}")
            lines += [
                f"  *(Source: `{Path(doc.get('source', '')).name}`, servicer: {servicer})*",
                "",
                "> ⚠️ *Mortgage interest and PMI are only deductible if you itemize. "
                "Compare itemized total to standard deduction before deciding.*",
                "",
            ]

    # ── Schedule K-1 Partnership Income ──────────────────────────────────────
    k1_partnerships = tax_data.get("k1_partnerships", [])
    if k1_partnerships:
        lines += [f"## Schedule K-1 — Partnership Income ({BUSINESS_ENTITY_NAME})", ""]
        lines += [
            f"> These K-1s flow through {BUSINESS_ENTITY_NAME}. "
            "Since the entity is a pass-through, these items ultimately flow to "
            "the taxpayer's personal return.",
            "",
            "| Partnership | EIN | Partner Share | Capital Contributed | Ending Capital | Investment Income (20A) | Portfolio Deductions (13-AE) | Source |",
            "|-------------|-----|-------------|--------------------|--------------|-----------------------|-----------------------------|--------|",
        ]
        for p in k1_partnerships:
            pct = p.get("partner_share_pct", Decimal("0"))
            pct_str = f"{float(pct):.4f}%" if pct > 0 else "—"
            lines.append(
                f"| {p.get('partnership_name', '—')} "
                f"| {p.get('partnership_ein', '—')} "
                f"| {pct_str} "
                f"| {_fmt(p.get('capital_contributed', 0))} "
                f"| {_fmt(p.get('ending_capital_account', 0))} "
                f"| {_fmt(p.get('investment_income_20a', 0))} "
                f"| {_fmt(p.get('portfolio_deductions_13ae', 0))} "
                f"| `{Path(p.get('source', '')).name}` |"
            )

        # Totals
        total_capital = sum(p.get("capital_contributed", Decimal("0")) for p in k1_partnerships)
        total_ending = sum(p.get("ending_capital_account", Decimal("0")) for p in k1_partnerships)
        total_inv_income = sum(p.get("investment_income_20a", Decimal("0")) for p in k1_partnerships)
        total_portfolio_ded = sum(p.get("portfolio_deductions_13ae", Decimal("0")) for p in k1_partnerships)

        lines += [
            f"| **TOTAL** | | | **{_fmt(total_capital)}** | **{_fmt(total_ending)}** "
            f"| **{_fmt(total_inv_income)}** | **{_fmt(total_portfolio_ded)}** | |",
            "",
        ]

        # Capital account detail
        lines += [
            "<details>",
            "<summary>Capital Account Detail (click to expand)</summary>",
            "",
            "| Partnership | Beginning | Contributed | Current Year Income | Ending |",
            "|-------------|-----------|-------------|--------------------|---------||",
        ]
        for p in k1_partnerships:
            lines.append(
                f"| {p.get('partnership_name', '—')} "
                f"| {_fmt(p.get('beginning_capital_account', 0))} "
                f"| {_fmt(p.get('capital_contributed', 0))} "
                f"| {_fmt(p.get('current_year_net_income', 0))} "
                f"| {_fmt(p.get('ending_capital_account', 0))} |"
            )
        lines += ["", "</details>", ""]

        lines += [
            f"> ⚠️ *K-1 income flows through {BUSINESS_ENTITY_NAME} to the taxpayer's individual return. "
            "Confirm with tax advisor how these pass-through items should be reported, "
            "especially re: self-employment tax implications and state filing requirements.*",
            "",
        ]

    # ── Deductions & Credits ─────────────────────────────────────────────────
    lines += [
        "## Deductions & Credits",
        "",
        "### Standard Deduction vs. Itemized",
        "",
        "| | Amount |",
        "|-|--------|",
        f"| 2025 Standard Deduction ({FILING_STATUS}) | $29,200.00 |",
    ]

    home_office_ded = ho.get("total_deductible", Decimal("0"))
    biz_expense_ded = cc_total  # all CC = business expenses
    lines += [
        "",
        "### Above-the-Line Deductions (Schedule C / Self-Employment)",
        "",
        f"| Item | Amount |",
        f"|------|--------|",
        f"| Home Office (Schedule C) | {_fmt(home_office_ded)} |",
        f"| Business Card Expenses (Schedule C) | {_fmt(biz_expense_ded)} |",
        f"| **Total Schedule C Deductions** | **{_fmt(home_office_ded + biz_expense_ded)}** |",
        "",
        f"> ⚠️ *Verify: Is the taxpayer's freelance / {BUSINESS_ENTITY_NAME} income subject to self-employment tax? "
        "Consult with tax advisor about entity classification and SE tax implications.*",
        "",
        "### Retirement Contributions (Box 12)",
    ]

    total_401k = Decimal("0")
    for w in tp_w2s:
        k401 = w.get("box12", {}).get("D", Decimal("0"))
        if k401:
            total_401k += k401
            lines.append(f"- **{w.get('employer', '?')}** 401(k) deferrals: {_fmt(k401)}")
    if total_401k:
        lines.append(f"- **Total 401(k) deferrals: {_fmt(total_401k)}** *(pre-tax, reduces Box 1 wages)*")
    lines.append("")

    # ── Document Registry ─────────────────────────────────────────────────────
    lines += [
        "## Document Registry",
        "",
        "| # | Filename | Type | Parsed At | Contributed | Checksum (SHA-256) |",
        "|---|----------|------|-----------|------------|-------------------|",
    ]
    for i, doc in enumerate(document_registry, 1):
        name = doc.get("name", "?")
        doc_type = doc.get("doc_type", "—")
        parsed_at = doc.get("parsed_at", "—")
        contributed = doc.get("contributed", "—")
        checksum = doc.get("checksum", "?")[:12] + "…"
        lines.append(
            f"| {i} | `{name}` | {doc_type} | {parsed_at} | {contributed} | `{checksum}` |"
        )
    lines += ["", f"*Total documents: {len(document_registry)}*", ""]

    # ── Open Questions / Flags ────────────────────────────────────────────────
    lines += ["## Open Questions / Flags", ""]
    if open_questions:
        for q in open_questions:
            lines.append(f"- ⚠️ {q}")
    else:
        lines.append("*No open questions at this time.*")
    lines += ["", "---", ""]
    lines.append(
        "*This document is auto-generated. Always verify figures against source documents before filing.*"
    )

    return "\n".join(lines)


def _normalize_merchant(description: str) -> str:
    """Clean up merchant description for grouping."""
    # Remove common suffixes and trailing location info
    desc = description.upper()
    for pattern in [
        r"\s+\d{3}-\d{3}-\d{4}.*",  # phone number
        r"\s+[A-Z]{2}$",             # state code at end
        r"\s+HTTPSO.*",
        r"\s+HTTP.*",
        r"\*.*",                     # anything after *
        r"\s+\d{10,}.*",            # long number sequence
        r"\s+CC@.*",
        r"\s+\d{4,}.*",             # 4+ digit transaction code
        r"\s+CL\..*",
    ]:
        desc = re.sub(pattern, "", desc).strip()

    # Consolidate known merchants — add your own mappings here
    mappings = {
        "COMCAST": "Comcast / Xfinity (Internet)",
        "OPENAI": "OpenAI (ChatGPT/API)",
        "CLAUDE": "Anthropic (Claude.ai)",
        "GOOGLE *GSUITE": "Google Workspace",
        "INTUIT": "Intuit (QuickBooks)",
        "ZENBUSINESS": "ZenBusiness (LLC Services)",
        "UNITED": "United Airlines",
        "UA INFLT": "United Airlines (Inflight)",
        "AMAZON": "Amazon",
        "CHIPOTLE": "Chipotle (Meals)",
    }
    for key, label in mappings.items():
        if key in desc:
            return label or key.title()

    return desc.title()[:50]
