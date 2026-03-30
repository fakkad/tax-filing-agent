"""Document manifest generation for Tax Agent."""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from tax_agent.config import (
    DOC_MANIFEST_PATH,
    OUTPUT_DIR,
    TAX_YEAR,
)
from tax_agent.models import TaxContext


def generate_manifest(ctx: TaxContext) -> Path:
    """
    Generate DOC_MANIFEST.md summarizing all processed documents.

    Args:
        ctx: TaxContext with processed data

    Returns:
        Path to generated manifest file
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# Tax Document Manifest - {TAX_YEAR}",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "---",
        "",
    ]

    # Filing info
    lines.extend([
        "## Filing Information",
        "",
        f"- **Tax Year:** {ctx.tax_year}",
        f"- **Filing Status:** {ctx.filing_status.value}",
    ])

    if ctx.taxpayer:
        lines.append(f"- **Taxpayer:** {ctx.taxpayer.full_name}")
    if ctx.spouse:
        lines.append(f"- **Spouse:** {ctx.spouse.full_name}")

    lines.append("")

    # W-2 Forms
    if ctx.w2_income:
        lines.extend([
            "## W-2 Forms",
            "",
            "| Employer | Wages | Federal Withheld | State | Source |",
            "|----------|-------|------------------|-------|--------|",
        ])
        for w2 in ctx.w2_income:
            source = Path(w2.source_file).name if w2.source_file else "-"
            lines.append(
                f"| {w2.employer_name} | ${w2.wages:,.2f} | "
                f"${w2.federal_tax_withheld:,.2f} | {w2.state} | {source} |"
            )
        lines.append("")

    # K-1 Forms
    if ctx.k1_income:
        lines.extend([
            "## Schedule K-1 Forms",
            "",
            "| Entity | Type | Ordinary Income | Distributions | Source |",
            "|--------|------|-----------------|---------------|--------|",
        ])
        for k1 in ctx.k1_income:
            source = Path(k1.source_file).name if k1.source_file else "-"
            lines.append(
                f"| {k1.entity_name} | {k1.entity_type} | "
                f"${k1.ordinary_income:,.2f} | ${k1.distributions:,.2f} | {source} |"
            )
        lines.append("")

    # 1099-INT Forms
    if ctx.interest_1099s:
        lines.extend([
            "## 1099-INT Forms (Interest Income)",
            "",
            "| Payer | Interest | Source |",
            "|-------|----------|--------|",
        ])
        for int_1099 in ctx.interest_1099s:
            source = Path(int_1099.source_file).name if int_1099.source_file else "-"
            lines.append(
                f"| {int_1099.payer_name} | ${int_1099.interest_income:,.2f} | {source} |"
            )
        lines.append("")

    # 1099-DIV Forms
    if ctx.dividend_1099s:
        lines.extend([
            "## 1099-DIV Forms (Dividends)",
            "",
            "| Payer | Ordinary Dividends | Qualified Dividends | Source |",
            "|-------|--------------------|---------------------|--------|",
        ])
        for div in ctx.dividend_1099s:
            source = Path(div.source_file).name if div.source_file else "-"
            lines.append(
                f"| {div.payer_name} | ${div.total_ordinary_dividends:,.2f} | "
                f"${div.qualified_dividends:,.2f} | {source} |"
            )
        lines.append("")

    # 1099-NEC Forms
    if ctx.nec_1099s:
        lines.extend([
            "## 1099-NEC Forms (Nonemployee Compensation)",
            "",
            "| Payer | Amount | Source |",
            "|-------|--------|--------|",
        ])
        for nec in ctx.nec_1099s:
            source = Path(nec.source_file).name if nec.source_file else "-"
            lines.append(
                f"| {nec.payer_name} | ${nec.nonemployee_compensation:,.2f} | {source} |"
            )
        lines.append("")

    # Business Entities (LLCs)
    if ctx.llcs:
        lines.extend([
            "## Business Entities",
            "",
            "| Name | EIN | Status | P&L File |",
            "|------|-----|--------|----------|",
        ])
        for llc in ctx.llcs:
            pnl = Path(llc.pnl_file).name if llc.pnl_file else "-"
            lines.append(
                f"| {llc.name} | {llc.ein_formatted or '-'} | "
                f"{llc.status.value} | {pnl} |"
            )
        lines.append("")

    # Transaction Summary
    if ctx.transactions:
        lines.extend([
            "## Transaction Summary",
            "",
            f"- **Total Transactions:** {len(ctx.transactions)}",
        ])

        # Group by entity
        by_entity = {}
        for tx in ctx.transactions:
            entity = tx.entity or "Unassigned"
            if entity not in by_entity:
                by_entity[entity] = {"count": 0, "total": 0}
            by_entity[entity]["count"] += 1
            by_entity[entity]["total"] += float(tx.amount)

        lines.append("")
        lines.append("| Entity | Transactions | Total Amount |")
        lines.append("|--------|--------------|--------------|")
        for entity, data in by_entity.items():
            lines.append(f"| {entity} | {data['count']} | ${data['total']:,.2f} |")
        lines.append("")

    # Data Quality Issues
    if ctx.data_quality_issues:
        lines.extend([
            "## Data Quality Issues",
            "",
            "The following issues were detected during processing:",
            "",
        ])
        for issue in ctx.data_quality_issues:
            lines.append(f"- {issue}")
        lines.append("")

    # Processed Files
    if ctx.processed_files:
        lines.extend([
            "## Processed Files",
            "",
        ])
        for file_path in sorted(set(ctx.processed_files)):
            lines.append(f"- `{Path(file_path).name}`")
        lines.append("")

    # Write manifest
    DOC_MANIFEST_PATH.write_text("\n".join(lines))

    # Also save context as JSON for later loading
    context_json_path = OUTPUT_DIR / "tax_context.json"
    _save_context_json(ctx, context_json_path)

    return DOC_MANIFEST_PATH


def _save_context_json(ctx: TaxContext, path: Path):
    """Save TaxContext as JSON for later loading."""
    data = {
        "tax_year": ctx.tax_year,
        "filing_status": ctx.filing_status.value,
        "taxpayer": {
            "first_name": ctx.taxpayer.first_name if ctx.taxpayer else "",
            "last_name": ctx.taxpayer.last_name if ctx.taxpayer else "",
            "ssn": ctx.taxpayer.ssn if ctx.taxpayer else "",
        } if ctx.taxpayer else None,
        "spouse": {
            "first_name": ctx.spouse.first_name if ctx.spouse else "",
            "last_name": ctx.spouse.last_name if ctx.spouse else "",
            "ssn": ctx.spouse.ssn if ctx.spouse else "",
        } if ctx.spouse else None,
        "w2_income": [
            {
                "employer_name": w2.employer_name,
                "employer_ein": w2.employer_ein,
                "wages": str(w2.wages),
                "federal_tax_withheld": str(w2.federal_tax_withheld),
                "state": w2.state,
                "state_wages": str(w2.state_wages),
                "state_tax_withheld": str(w2.state_tax_withheld),
                "source_file": w2.source_file,
            }
            for w2 in ctx.w2_income
        ],
        "k1_income": [
            {
                "entity_name": k1.entity_name,
                "entity_ein": k1.entity_ein,
                "entity_type": k1.entity_type,
                "ordinary_income": str(k1.ordinary_income),
                "guaranteed_payments": str(k1.guaranteed_payments),
                "distributions": str(k1.distributions),
                "source_file": k1.source_file,
            }
            for k1 in ctx.k1_income
        ],
        "interest_1099s": [
            {
                "payer_name": i.payer_name,
                "interest_income": str(i.interest_income),
                "source_file": i.source_file,
            }
            for i in ctx.interest_1099s
        ],
        "dividend_1099s": [
            {
                "payer_name": d.payer_name,
                "total_ordinary_dividends": str(d.total_ordinary_dividends),
                "qualified_dividends": str(d.qualified_dividends),
                "source_file": d.source_file,
            }
            for d in ctx.dividend_1099s
        ],
        "nec_1099s": [
            {
                "payer_name": n.payer_name,
                "nonemployee_compensation": str(n.nonemployee_compensation),
                "source_file": n.source_file,
            }
            for n in ctx.nec_1099s
        ],
        "llcs": [
            {
                "name": llc.name,
                "ein": llc.ein,
                "status": llc.status.value,
                "dissolution_date": str(llc.dissolution_date) if llc.dissolution_date else None,
                "pnl_file": llc.pnl_file,
            }
            for llc in ctx.llcs
        ],
        "transactions": [
            {
                "date": str(tx.date) if tx.date else None,
                "description": tx.description,
                "amount": str(tx.amount),
                "category": tx.category,
                "entity": tx.entity,
                "source_file": tx.source_file,
            }
            for tx in ctx.transactions
        ],
        "processed_files": ctx.processed_files,
        "data_quality_issues": ctx.data_quality_issues,
    }

    path.write_text(json.dumps(data, indent=2))


def load_context_from_manifest() -> TaxContext:
    """
    Load TaxContext from saved JSON.

    Returns:
        TaxContext populated from saved data
    """
    from decimal import Decimal
    from datetime import datetime
    from tax_agent.models import (
        TaxContext,
        Person,
        LLC,
        W2Income,
        K1Income,
        Interest1099,
        Dividend1099,
        NEC1099,
        Transaction,
    )
    from tax_agent.models.entities import EntityStatus, FilingStatus

    context_json_path = OUTPUT_DIR / "tax_context.json"

    if not context_json_path.exists():
        return TaxContext()

    try:
        data = json.loads(context_json_path.read_text())
    except Exception:
        return TaxContext()

    ctx = TaxContext()
    ctx.tax_year = data.get("tax_year", 2025)

    # Filing status
    fs = data.get("filing_status", "MFJ")
    ctx.filing_status = FilingStatus(fs) if fs else FilingStatus.MARRIED_FILING_JOINTLY

    # Taxpayer
    if data.get("taxpayer"):
        t = data["taxpayer"]
        ctx.taxpayer = Person(
            first_name=t.get("first_name", ""),
            last_name=t.get("last_name", ""),
            ssn=t.get("ssn", ""),
        )

    # Spouse
    if data.get("spouse"):
        s = data["spouse"]
        ctx.spouse = Person(
            first_name=s.get("first_name", ""),
            last_name=s.get("last_name", ""),
            ssn=s.get("ssn", ""),
        )

    # W-2 Income
    for w2_data in data.get("w2_income", []):
        ctx.w2_income.append(W2Income(
            employer_name=w2_data.get("employer_name", ""),
            employer_ein=w2_data.get("employer_ein", ""),
            wages=Decimal(w2_data.get("wages", "0")),
            federal_tax_withheld=Decimal(w2_data.get("federal_tax_withheld", "0")),
            state=w2_data.get("state", ""),
            state_wages=Decimal(w2_data.get("state_wages", "0")),
            state_tax_withheld=Decimal(w2_data.get("state_tax_withheld", "0")),
            source_file=w2_data.get("source_file", ""),
        ))

    # K-1 Income
    for k1_data in data.get("k1_income", []):
        ctx.k1_income.append(K1Income(
            entity_name=k1_data.get("entity_name", ""),
            entity_ein=k1_data.get("entity_ein", ""),
            entity_type=k1_data.get("entity_type", "Partnership"),
            ordinary_income=Decimal(k1_data.get("ordinary_income", "0")),
            guaranteed_payments=Decimal(k1_data.get("guaranteed_payments", "0")),
            distributions=Decimal(k1_data.get("distributions", "0")),
            source_file=k1_data.get("source_file", ""),
        ))

    # 1099-INT
    for int_data in data.get("interest_1099s", []):
        ctx.interest_1099s.append(Interest1099(
            payer_name=int_data.get("payer_name", ""),
            interest_income=Decimal(int_data.get("interest_income", "0")),
            source_file=int_data.get("source_file", ""),
        ))

    # 1099-DIV
    for div_data in data.get("dividend_1099s", []):
        ctx.dividend_1099s.append(Dividend1099(
            payer_name=div_data.get("payer_name", ""),
            total_ordinary_dividends=Decimal(div_data.get("total_ordinary_dividends", "0")),
            qualified_dividends=Decimal(div_data.get("qualified_dividends", "0")),
            source_file=div_data.get("source_file", ""),
        ))

    # 1099-NEC
    for nec_data in data.get("nec_1099s", []):
        ctx.nec_1099s.append(NEC1099(
            payer_name=nec_data.get("payer_name", ""),
            nonemployee_compensation=Decimal(nec_data.get("nonemployee_compensation", "0")),
            source_file=nec_data.get("source_file", ""),
        ))

    # LLCs
    for llc_data in data.get("llcs", []):
        status_str = llc_data.get("status", "ACTIVE")
        status = EntityStatus(status_str) if status_str else EntityStatus.ACTIVE

        ctx.llcs.append(LLC(
            name=llc_data.get("name", ""),
            ein=llc_data.get("ein", ""),
            status=status,
            pnl_file=llc_data.get("pnl_file", ""),
        ))

    # Transactions
    for tx_data in data.get("transactions", []):
        tx_date = None
        if tx_data.get("date"):
            try:
                tx_date = datetime.strptime(tx_data["date"], "%Y-%m-%d").date()
            except ValueError:
                pass

        ctx.transactions.append(Transaction(
            date=tx_date,
            description=tx_data.get("description", ""),
            amount=Decimal(tx_data.get("amount", "0")),
            category=tx_data.get("category", ""),
            entity=tx_data.get("entity", ""),
            source_file=tx_data.get("source_file", ""),
        ))

    ctx.processed_files = data.get("processed_files", [])
    ctx.data_quality_issues = data.get("data_quality_issues", [])

    return ctx
