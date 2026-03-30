"""Interview state persistence manager."""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from tax_agent.config import INTERVIEW_STATE_PATH, OUTPUT_DIR


def load_interview_state() -> dict:
    """
    Load interview state from INTERVIEW_STATE.md.

    Returns:
        Dictionary with interview state
    """
    if not INTERVIEW_STATE_PATH.exists():
        return {
            "answered": [],
            "pending": [],
            "metadata": {
                "started": None,
                "last_updated": None,
            }
        }

    try:
        content = INTERVIEW_STATE_PATH.read_text()
        return _parse_interview_md(content)
    except Exception:
        return {
            "answered": [],
            "pending": [],
            "metadata": {},
        }


def _parse_interview_md(content: str) -> dict:
    """Parse INTERVIEW_STATE.md into structured data."""
    state = {
        "answered": [],
        "pending": [],
        "metadata": {},
    }

    # Parse Q&A sections
    qa_pattern = re.compile(
        r"### Q(\d+): (.+?)\n\n"
        r"\*\*Status:\*\* (\w+)\n\n"
        r"(?:\*\*Answer:\*\* (.+?)\n\n)?",
        re.DOTALL
    )

    for match in qa_pattern.finditer(content):
        q_id = f"Q{match.group(1)}"
        question = match.group(2).strip()
        status = match.group(3).strip()
        answer = match.group(4).strip() if match.group(4) else None

        qa_record = {
            "id": q_id,
            "question": question,
            "status": status,
            "answer": answer,
        }

        if status == "ANSWERED":
            state["answered"].append(qa_record)
        else:
            state["pending"].append(qa_record)

    # Parse metadata
    started_match = re.search(r"Started: (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", content)
    if started_match:
        state["metadata"]["started"] = started_match.group(1)

    updated_match = re.search(r"Last Updated: (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", content)
    if updated_match:
        state["metadata"]["last_updated"] = updated_match.group(1)

    return state


def save_answer(
    question_id: str,
    question: str,
    answer: str,
    status: str = "ANSWERED"
) -> None:
    """
    Save an answer to the interview state file.

    Appends to existing file or creates new one.

    Args:
        question_id: Unique question ID
        question: The question text
        answer: The user's answer
        status: Answer status (ANSWERED, SKIPPED, etc.)
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if not INTERVIEW_STATE_PATH.exists():
        # Create new file with header
        content = _create_interview_header(now)
    else:
        content = INTERVIEW_STATE_PATH.read_text()
        # Update last updated time
        content = re.sub(
            r"Last Updated: .+",
            f"Last Updated: {now}",
            content
        )

    # Append Q&A
    qa_section = f"""
---

### {question_id}: {question}

**Status:** {status}

**Answer:** {answer}

**Timestamp:** {now}
"""

    # Check if this question was already answered (avoid duplicates)
    if f"### {question_id}:" in content:
        # Update existing answer
        pattern = re.compile(
            rf"### {re.escape(question_id)}: .+?\n\n"
            rf"\*\*Status:\*\* \w+\n\n"
            rf"(?:\*\*Answer:\*\* .+?\n\n)?"
            rf"(?:\*\*Timestamp:\*\* .+?\n)?",
            re.DOTALL
        )
        content = pattern.sub(qa_section.strip() + "\n", content)
    else:
        # Append new answer
        content += qa_section

    INTERVIEW_STATE_PATH.write_text(content)


def _create_interview_header(timestamp: str) -> str:
    """Create the initial interview state file header."""
    return f"""# Tax Interview State - 2025

**Started:** {timestamp}
**Last Updated:** {timestamp}

This file tracks your responses to tax preparation questions.
Each answer is saved automatically.

---

## Answered Questions
"""


def get_answered_questions() -> set[str]:
    """
    Get set of already-answered question IDs.

    Returns:
        Set of question IDs that have been answered
    """
    state = load_interview_state()
    return {qa["id"] for qa in state.get("answered", [])}


def get_answer(question_id: str) -> Optional[str]:
    """
    Get the answer for a specific question.

    Args:
        question_id: Question ID to look up

    Returns:
        Answer text or None if not answered
    """
    state = load_interview_state()

    for qa in state.get("answered", []):
        if qa["id"] == question_id:
            return qa.get("answer")

    return None


def clear_interview_state() -> None:
    """Clear all interview state (start fresh)."""
    if INTERVIEW_STATE_PATH.exists():
        INTERVIEW_STATE_PATH.unlink()


def get_interview_summary() -> dict:
    """
    Get summary of interview progress.

    Returns:
        Dictionary with summary stats
    """
    state = load_interview_state()

    return {
        "total_answered": len(state.get("answered", [])),
        "total_pending": len(state.get("pending", [])),
        "started": state.get("metadata", {}).get("started"),
        "last_updated": state.get("metadata", {}).get("last_updated"),
    }


def export_answers_as_dict() -> dict[str, str]:
    """
    Export all answers as a simple dictionary.

    Returns:
        Dictionary mapping question IDs to answers
    """
    state = load_interview_state()
    return {
        qa["id"]: qa.get("answer", "")
        for qa in state.get("answered", [])
    }
