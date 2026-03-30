"""Interview system for Tax Agent."""

from tax_agent.interview.state_manager import (
    load_interview_state,
    save_answer,
    get_answered_questions,
    clear_interview_state,
)
from tax_agent.interview.questions import (
    QUESTION_BANK,
    get_pending_questions,
    QuestionType,
)
from tax_agent.interview.session import (
    run_interview,
    InterviewSession,
)

__all__ = [
    "load_interview_state",
    "save_answer",
    "get_answered_questions",
    "clear_interview_state",
    "QUESTION_BANK",
    "get_pending_questions",
    "QuestionType",
    "run_interview",
    "InterviewSession",
]
