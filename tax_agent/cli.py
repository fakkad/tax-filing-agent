"""CLI entry point for Tax Agent."""

import click
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from tax_agent import __version__
from tax_agent.config import (
    DATA_DIR,
    OUTPUT_DIR,
    DOC_MANIFEST_PATH,
    INTERVIEW_STATE_PATH,
    EXECUTIVE_SUMMARY_PATH,
    FILLED_FORMS_DIR,
)

console = Console()


def ensure_directories():
    """Ensure all required directories exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    FILLED_FORMS_DIR.mkdir(parents=True, exist_ok=True)


@click.group()
@click.version_option(version=__version__, prog_name="tax-agent")
def main():
    """Tax Agent CLI - Automated 2025 US Tax Return Preparation.

    A CLI tool for automating tax preparation for complex filers with
    multiple LLCs, multi-state income, and mixed data sources.
    """
    ensure_directories()


@main.command()
@click.option(
    "--input",
    "-i",
    "input_dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Input directory containing tax documents (PDFs, CSVs).",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output.",
)
def ingest(input_dir: Path | None, verbose: bool):
    """Ingest and parse tax documents.

    Scans the input directory for W-2s, K-1s, 1099s, and QuickBooks exports.
    Classifies documents, extracts data, and generates DOC_MANIFEST.md.

    Example:
        tax-agent ingest --input ./data
    """
    from tax_agent.ingest.pdf_parser import process_pdf_documents
    from tax_agent.ingest.csv_parser import process_csv_documents
    from tax_agent.ingest.manifest import generate_manifest
    from tax_agent.models import TaxContext

    input_path = input_dir or DATA_DIR

    console.print(
        Panel(
            f"[bold blue]Ingesting documents from:[/] {input_path}",
            title="Tax Agent - Ingest Phase",
        )
    )

    # Initialize context
    ctx = TaxContext()

    # Process PDFs
    console.print("\n[yellow]Processing PDF documents...[/]")
    pdf_results = process_pdf_documents(input_path, ctx, verbose=verbose)
    console.print(f"  Found {pdf_results['total']} PDFs, processed {pdf_results['success']} successfully")

    # Process CSVs/Excel
    console.print("\n[yellow]Processing CSV/Excel documents...[/]")
    csv_results = process_csv_documents(input_path, ctx, verbose=verbose)
    console.print(f"  Found {csv_results['total']} files, processed {csv_results['success']} successfully")

    # Generate manifest
    console.print("\n[yellow]Generating document manifest...[/]")
    generate_manifest(ctx)
    console.print(f"  Manifest saved to: {DOC_MANIFEST_PATH}")

    # Summary
    console.print("\n")
    summary_table = Table(title="Ingestion Summary")
    summary_table.add_column("Category", style="cyan")
    summary_table.add_column("Count", justify="right", style="green")

    summary_table.add_row("W-2 Forms", str(len(ctx.w2_income)))
    summary_table.add_row("K-1 Forms", str(len(ctx.k1_income)))
    summary_table.add_row("1099-INT Forms", str(len(ctx.interest_1099s)))
    summary_table.add_row("1099-DIV Forms", str(len(ctx.dividend_1099s)))
    summary_table.add_row("1099-NEC Forms", str(len(ctx.nec_1099s)))
    summary_table.add_row("Business Entities", str(len(ctx.llcs)))
    summary_table.add_row("Transactions", str(len(ctx.transactions)))

    console.print(summary_table)

    if ctx.data_quality_issues:
        console.print("\n[yellow]Data Quality Issues:[/]")
        for issue in ctx.data_quality_issues:
            console.print(f"  [red]•[/] {issue}")

    console.print(
        f"\n[green]✓[/] Ingestion complete. Run [bold]tax-agent interview[/] to continue."
    )


@main.command()
@click.option(
    "--resume",
    "-r",
    is_flag=True,
    help="Resume from previous interview state.",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output.",
)
def interview(resume: bool, verbose: bool):
    """Run interactive interview to gather missing information.

    Asks questions about business purpose, entity mapping, expense
    categories, and other details not captured in documents.
    Answers are saved to INTERVIEW_STATE.md for persistence.

    Example:
        tax-agent interview
        tax-agent interview --resume
    """
    from tax_agent.interview.session import run_interview
    from tax_agent.interview.state_manager import load_interview_state

    console.print(
        Panel(
            "[bold blue]Starting Tax Interview Session[/]",
            title="Tax Agent - Interview Phase",
        )
    )

    if resume:
        console.print("[yellow]Resuming from previous session...[/]\n")
        state = load_interview_state()
        answered_count = len(state.get("answered", []))
        console.print(f"  Found {answered_count} previously answered questions.\n")
    else:
        state = {}

    # Run the interview
    result = run_interview(state, verbose=verbose)

    console.print(f"\n[green]✓[/] Interview complete. Answered {result['answered']} questions.")
    console.print(f"  State saved to: {INTERVIEW_STATE_PATH}")
    console.print(
        f"\n[green]✓[/] Run [bold]tax-agent generate[/] to create tax forms."
    )


@main.command()
@click.option(
    "--forms-only",
    is_flag=True,
    help="Generate filled PDF forms only (skip summary).",
)
@click.option(
    "--summary-only",
    is_flag=True,
    help="Generate executive summary only (skip forms).",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output.",
)
def generate(forms_only: bool, summary_only: bool, verbose: bool):
    """Generate filled tax forms and executive summary.

    Creates TAX_EXECUTIVE_SUMMARY.md with bottom line numbers,
    manual actions required, and strategy breakdown. Also fills
    PDF tax forms with calculated values.

    Example:
        tax-agent generate
        tax-agent generate --forms-only
        tax-agent generate --summary-only
    """
    from tax_agent.output.dashboard import generate_executive_summary
    from tax_agent.output.form_filler import fill_all_forms
    from tax_agent.interview.state_manager import load_interview_state
    from tax_agent.ingest.manifest import load_context_from_manifest

    console.print(
        Panel(
            "[bold blue]Generating Tax Returns[/]",
            title="Tax Agent - Generate Phase",
        )
    )

    # Load context from manifest and interview state
    console.print("[yellow]Loading tax context...[/]")
    ctx = load_context_from_manifest()
    interview_state = load_interview_state()

    # Apply interview answers to context
    # (This would merge interview answers into ctx)

    # Calculate all derived values
    ctx.calculate_totals()

    if not forms_only:
        # Generate executive summary
        console.print("\n[yellow]Generating executive summary...[/]")
        generate_executive_summary(ctx)
        console.print(f"  Summary saved to: {EXECUTIVE_SUMMARY_PATH}")

    if not summary_only:
        # Generate filled forms
        console.print("\n[yellow]Filling tax forms...[/]")
        form_results = fill_all_forms(ctx, verbose=verbose)
        console.print(f"  Generated {form_results['count']} forms in: {FILLED_FORMS_DIR}")

    # Show summary
    console.print("\n")
    results_table = Table(title="Tax Return Summary")
    results_table.add_column("Item", style="cyan")
    results_table.add_column("Amount", justify="right", style="green")

    results_table.add_row("Total Income", f"${ctx.total_income:,.2f}")
    results_table.add_row("Adjusted Gross Income", f"${ctx.adjusted_gross_income:,.2f}")
    results_table.add_row("Taxable Income", f"${ctx.taxable_income:,.2f}")
    results_table.add_row("Federal Tax", f"${ctx.federal_tax:,.2f}")

    if ctx.refund_amount > 0:
        results_table.add_row("Federal Refund", f"[green]${ctx.refund_amount:,.2f}[/]")
    else:
        results_table.add_row("Amount Owed", f"[red]${ctx.amount_owed:,.2f}[/]")

    console.print(results_table)

    if ctx.manual_actions_required:
        console.print("\n[yellow]Manual Actions Required:[/]")
        for action in ctx.manual_actions_required:
            console.print(f"  [red]•[/] {action}")

    console.print("\n[green]✓[/] Generation complete.")


@main.command()
@click.option(
    "--input",
    "-i",
    "input_dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Input directory containing tax documents.",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output.",
)
def run(input_dir: Path | None, verbose: bool):
    """Run the complete tax preparation pipeline.

    Executes all phases in sequence:
    1. Ingest - Parse documents
    2. Interview - Gather missing info
    3. Generate - Create forms and summary

    Example:
        tax-agent run --input ./data
    """
    console.print(
        Panel(
            "[bold blue]Running Complete Tax Pipeline[/]",
            title="Tax Agent",
        )
    )

    # Import click context to invoke other commands
    ctx = click.get_current_context()

    # Phase 1: Ingest
    console.print("\n[bold cyan]═══ Phase 1: Ingestion ═══[/]\n")
    ctx.invoke(ingest, input_dir=input_dir, verbose=verbose)

    # Phase 2: Interview
    console.print("\n[bold cyan]═══ Phase 2: Interview ═══[/]\n")
    ctx.invoke(interview, resume=True, verbose=verbose)

    # Phase 3: Generate
    console.print("\n[bold cyan]═══ Phase 3: Generation ═══[/]\n")
    ctx.invoke(generate, forms_only=False, summary_only=False, verbose=verbose)

    console.print(
        Panel(
            "[bold green]Tax preparation complete![/]\n\n"
            f"📋 Manifest: {DOC_MANIFEST_PATH}\n"
            f"💬 Interview: {INTERVIEW_STATE_PATH}\n"
            f"📊 Summary: {EXECUTIVE_SUMMARY_PATH}\n"
            f"📄 Forms: {FILLED_FORMS_DIR}",
            title="Complete",
        )
    )


@main.command()
def status():
    """Show current status of tax preparation."""
    console.print(
        Panel(
            "[bold blue]Tax Agent Status[/]",
            title="Status",
        )
    )

    status_table = Table()
    status_table.add_column("File", style="cyan")
    status_table.add_column("Status", style="green")

    # Check manifest
    manifest_status = "✓ Exists" if DOC_MANIFEST_PATH.exists() else "✗ Not found"
    status_table.add_row("DOC_MANIFEST.md", manifest_status)

    # Check interview state
    interview_status = "✓ Exists" if INTERVIEW_STATE_PATH.exists() else "✗ Not found"
    status_table.add_row("INTERVIEW_STATE.md", interview_status)

    # Check summary
    summary_status = "✓ Exists" if EXECUTIVE_SUMMARY_PATH.exists() else "✗ Not found"
    status_table.add_row("TAX_EXECUTIVE_SUMMARY.md", summary_status)

    # Check filled forms
    filled_forms = list(FILLED_FORMS_DIR.glob("*.pdf")) if FILLED_FORMS_DIR.exists() else []
    forms_status = f"✓ {len(filled_forms)} forms" if filled_forms else "✗ No forms"
    status_table.add_row("Filled Forms", forms_status)

    console.print(status_table)

    # Check input documents
    if DATA_DIR.exists():
        pdfs = list(DATA_DIR.glob("**/*.pdf"))
        csvs = list(DATA_DIR.glob("**/*.csv")) + list(DATA_DIR.glob("**/*.xlsx"))
        console.print(f"\n[cyan]Input Documents:[/]")
        console.print(f"  PDFs: {len(pdfs)}")
        console.print(f"  CSVs/Excel: {len(csvs)}")


@main.command()
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output.",
)
def summary(verbose: bool):
    """Generate the household tax filing summary markdown.

    On first run: scans all documents, extracts data, and generates
    TAX_SUMMARY_2025.md with all income, business expenses, home office
    deduction, and investment activity.

    On subsequent runs: detects new or modified files via SHA-256 checksums,
    updates only affected sections, and logs what changed.

    Scanned directories:
      - Tax Documents/  (project folder)
      - Business Expenses/  (project folder)
      - ~/Desktop/Tax Documents/

    Output:
      - output/TAX_SUMMARY_2025.md   — the full summary
      - output/summary_state.json    — change-detection registry
      - output/summary_data.json     — raw parsed data cache

    Example:
        tax-agent summary
        tax-agent summary --verbose
    """
    from tax_agent.summary.run import run_summary, OUTPUT_PATH

    console.print(
        Panel(
            "[bold blue]Generating Household Tax Summary[/]",
            title="Tax Agent - Summary",
        )
    )

    result = run_summary(verbose=verbose)

    run_mode_label = (
        "[yellow]Initial run[/] — all documents scanned"
        if result["run_mode"] == "initial"
        else f"[cyan]Incremental run[/] — {result['new']} new, {result['modified']} modified files"
    )

    summary_table = Table(title="Summary Results")
    summary_table.add_column("Item", style="cyan")
    summary_table.add_column("Value", justify="right", style="green")
    summary_table.add_row("Run mode", result["run_mode"])
    summary_table.add_row("Total documents", str(result["total_files"]))
    summary_table.add_row("Newly parsed", str(result["parsed"]))
    summary_table.add_row("Unchanged (cached)", str(result["unchanged"]))
    summary_table.add_row("Open questions/flags", str(result["open_questions"]))
    summary_table.add_row("Output", result["output"])
    console.print(summary_table)

    console.print(f"\n{run_mode_label}")
    console.print(
        f"\n[green]✓[/] Tax summary written to: [bold]{OUTPUT_PATH}[/]"
    )
    if result["open_questions"] > 0:
        console.print(
            f"[yellow]⚠[/]  {result['open_questions']} open questions/flags — "
            f"see the 'Open Questions / Flags' section in the summary."
        )


if __name__ == "__main__":
    main()
