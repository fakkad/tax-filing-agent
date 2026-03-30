"""Interview session handler."""

import click
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from typing import Optional

from tax_agent.config import INTERVIEW_STATE_PATH
from tax_agent.ingest.manifest import load_context_from_manifest
from tax_agent.interview.state_manager import (
    load_interview_state,
    save_answer,
    get_answered_questions,
)
from tax_agent.interview.questions import (
    QUESTION_BANK,
    Question,
    QuestionType,
    get_pending_questions,
    format_question_text,
)
from tax_agent.models import TaxContext, Person
from tax_agent.models.entities import FilingStatus

console = Console()


class InterviewSession:
    """Manages an interactive interview session."""

    def __init__(self, ctx: Optional[TaxContext] = None, verbose: bool = False):
        """
        Initialize interview session.

        Args:
            ctx: TaxContext to populate (loads from manifest if None)
            verbose: Enable verbose output
        """
        self.ctx = ctx or load_context_from_manifest()
        self.verbose = verbose
        self.answered_count = 0
        self.skipped_count = 0

    def run(self) -> dict:
        """
        Run the interview session.

        Returns:
            Dictionary with session results
        """
        # Get pending questions
        pending = get_pending_questions(self.ctx)

        if not pending:
            console.print("[green]No pending questions. Interview complete![/]")
            return {
                "answered": self.answered_count,
                "skipped": self.skipped_count,
                "total_pending": 0,
            }

        console.print(f"\n[cyan]Found {len(pending)} questions to answer.[/]\n")
        console.print("[dim]Type 'skip' to skip a question, 'quit' to exit.[/]\n")

        for i, question in enumerate(pending, 1):
            console.print(f"[dim]Question {i}/{len(pending)}[/]")

            result = self._ask_question(question)

            if result == "quit":
                console.print("\n[yellow]Interview paused. Progress saved.[/]")
                break

            if result == "skip":
                self.skipped_count += 1
                save_answer(question.id, question.text, "", "SKIPPED")
            else:
                self.answered_count += 1
                save_answer(question.id, question.text, result, "ANSWERED")
                self._process_answer(question, result)

            console.print()

        return {
            "answered": self.answered_count,
            "skipped": self.skipped_count,
            "total_pending": len(pending) - self.answered_count - self.skipped_count,
        }

    def _ask_question(self, question: Question) -> str:
        """
        Ask a single question and get response.

        Args:
            question: Question to ask

        Returns:
            User's answer or "skip"/"quit"
        """
        # Format question text with context
        text = format_question_text(question, self.ctx)

        # Show question in a panel
        panel = Panel(
            text,
            title=f"[bold]{question.question_type.value.replace('_', ' ').title()}[/]",
            border_style="blue",
        )
        console.print(panel)

        # Show help text if available
        if question.help_text:
            console.print(f"[dim]Hint: {question.help_text}[/]")

        # Handle multiple choice questions
        if question.choices:
            console.print("\n[cyan]Options:[/]")
            for i, choice in enumerate(question.choices, 1):
                default_marker = " [dim](default)[/]" if choice == question.default else ""
                console.print(f"  {i}. {choice}{default_marker}")

            while True:
                answer = Prompt.ask("\nEnter choice number (or 'skip'/'quit')")

                if answer.lower() == "skip":
                    return "skip"
                if answer.lower() == "quit":
                    return "quit"

                try:
                    idx = int(answer) - 1
                    if 0 <= idx < len(question.choices):
                        return question.choices[idx]
                except ValueError:
                    pass

                # Try matching by text
                for choice in question.choices:
                    if answer.lower() in choice.lower():
                        return choice

                console.print("[red]Invalid choice. Please try again.[/]")

        else:
            # Free-form answer
            answer = Prompt.ask(
                "\nYour answer",
                default=question.default or "",
            )

            if answer.lower() == "skip":
                return "skip"
            if answer.lower() == "quit":
                return "quit"

            # Validate if validator exists
            if question.validator and not question.validator(answer):
                console.print("[red]Invalid answer format. Please try again.[/]")
                return self._ask_question(question)

            return answer

    def _process_answer(self, question: Question, answer: str) -> None:
        """
        Process an answer and update context.

        Args:
            question: Question that was answered
            answer: User's answer
        """
        # Run custom processor if available
        if question.processor:
            question.processor(self.ctx, answer)
            return

        # Default processors by question type
        if question.question_type == QuestionType.PERSONAL_INFO:
            self._process_personal_info(question.id, answer)

        elif question.question_type == QuestionType.FILING_STATUS:
            self._process_filing_status(answer)

        elif question.question_type == QuestionType.STATE_ALLOCATION:
            self._process_state_info(question.id, answer)

        elif question.question_type == QuestionType.LLC_STATUS:
            self._process_llc_status(question.id, answer)

    def _process_personal_info(self, question_id: str, answer: str) -> None:
        """Process personal information answers."""
        if self.ctx.taxpayer is None:
            self.ctx.taxpayer = Person(first_name="", last_name="")

        if question_id == "Q001":  # Full name
            parts = answer.split(maxsplit=1)
            self.ctx.taxpayer.first_name = parts[0] if parts else ""
            self.ctx.taxpayer.last_name = parts[1] if len(parts) > 1 else ""

        elif question_id == "Q002":  # SSN
            self.ctx.taxpayer.ssn = answer

        elif question_id == "Q003":  # DOB
            from dateutil import parser
            try:
                self.ctx.taxpayer.date_of_birth = parser.parse(answer).date()
            except ValueError:
                pass

        elif question_id == "Q004":  # Spouse name
            if self.ctx.spouse is None:
                self.ctx.spouse = Person(first_name="", last_name="")
            parts = answer.split(maxsplit=1)
            self.ctx.spouse.first_name = parts[0] if parts else ""
            self.ctx.spouse.last_name = parts[1] if len(parts) > 1 else ""

        elif question_id == "Q005":  # Spouse SSN
            if self.ctx.spouse is None:
                self.ctx.spouse = Person(first_name="", last_name="")
            self.ctx.spouse.ssn = answer

    def _process_filing_status(self, answer: str) -> None:
        """Process filing status answer."""
        status_map = {
            "Single": FilingStatus.SINGLE,
            "Married Filing Jointly": FilingStatus.MARRIED_FILING_JOINTLY,
            "Married Filing Separately": FilingStatus.MARRIED_FILING_SEPARATELY,
            "Head of Household": FilingStatus.HEAD_OF_HOUSEHOLD,
            "Qualifying Surviving Spouse": FilingStatus.QUALIFYING_SURVIVING_SPOUSE,
        }
        self.ctx.filing_status = status_map.get(
            answer, FilingStatus.MARRIED_FILING_JOINTLY
        )

    def _process_state_info(self, question_id: str, answer: str) -> None:
        """Process state allocation answers."""
        if question_id == "Q021":  # Move date
            from dateutil import parser
            try:
                self.ctx.move_date = parser.parse(answer).date()
            except ValueError:
                pass

        elif question_id == "Q022":  # Primary state
            if "California" in answer:
                self.ctx.primary_state = "CA"
                self.ctx.secondary_state = "VA"
            else:
                self.ctx.primary_state = "VA"
                self.ctx.secondary_state = "CA"

    def _process_llc_status(self, question_id: str, answer: str) -> None:
        """Process LLC status answers."""
        # Would need to track which LLC we're asking about
        # For now, just note the answer
        pass


def run_interview(
    state: Optional[dict] = None,
    verbose: bool = False
) -> dict:
    """
    Run the tax interview session.

    Args:
        state: Previous state (for resumption)
        verbose: Enable verbose output

    Returns:
        Dictionary with session results
    """
    session = InterviewSession(verbose=verbose)
    return session.run()


def quick_interview(ctx: TaxContext) -> None:
    """
    Run a quick interview for essential missing info.

    Args:
        ctx: TaxContext to populate
    """
    console.print("\n[bold]Quick Interview - Essential Information[/]\n")

    # Taxpayer name
    if not ctx.taxpayer or not ctx.taxpayer.first_name:
        name = Prompt.ask("Taxpayer's full legal name")
        parts = name.split(maxsplit=1)
        ctx.taxpayer = Person(
            first_name=parts[0] if parts else "",
            last_name=parts[1] if len(parts) > 1 else "",
        )

    # Filing status
    console.print("\nFiling status options:")
    console.print("  1. Single")
    console.print("  2. Married Filing Jointly")
    console.print("  3. Married Filing Separately")
    console.print("  4. Head of Household")

    choice = Prompt.ask("Select filing status", default="2")
    status_map = {
        "1": FilingStatus.SINGLE,
        "2": FilingStatus.MARRIED_FILING_JOINTLY,
        "3": FilingStatus.MARRIED_FILING_SEPARATELY,
        "4": FilingStatus.HEAD_OF_HOUSEHOLD,
    }
    ctx.filing_status = status_map.get(choice, FilingStatus.MARRIED_FILING_JOINTLY)

    # Multi-state
    if Confirm.ask("\nDid you move between states in 2025?", default=False):
        from dateutil import parser
        date_str = Prompt.ask("Move date (MM/DD/YYYY)")
        try:
            ctx.move_date = parser.parse(date_str).date()
        except ValueError:
            console.print("[yellow]Could not parse date, skipping.[/]")

    console.print("\n[green]Quick interview complete![/]")
