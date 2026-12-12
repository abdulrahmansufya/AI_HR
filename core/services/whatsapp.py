
import logging
import time
from dataclasses import dataclass
from typing import Optional

from django.conf import settings

from core.services.pipeline_service import PipelineService, ResolutionError

logger = logging.getLogger(__name__)

MAX_WHATSAPP_CHARS = 1500

HELP_TEXT = (
    "AI-HRMS bot\n\n"
    "Send one of these:\n"
    "  run <candidate> ; <job>  -> screen + interview questions\n"
    "  get <candidate> ; <job>  -> fetch the latest stored results\n"
    "  send <candidate> ; <job> -> send an interview invitation\n\n"
    "Candidate and job can be an id or a name.\n"
    "Examples:\n"
    "  run Jane Doe ; Backend Engineer\n"
    "  get 1 ; 2\n"
    "  send 1 ; 2"
)


@dataclass
class ParsedCommand:
    action: Optional[str] = None
    candidate_ref: str = ""
    job_ref: str = ""
    error: str = ""


def split_message(text: str, limit: int = MAX_WHATSAPP_CHARS) -> list:
    return [text[i:i + limit] for i in range(0, len(text), limit)]


class WhatsAppService:
    @staticmethod
    def parse(body: str) -> ParsedCommand:
        """Read the raw message text and return a ParsedCommand."""
        text = (body or "").strip()

        if not text or text.lower() in ("menu", "help"):
            return ParsedCommand(action="menu")

        first_word, _, rest = text.partition(" ")
        if first_word.lower() in ("run", "get", "send"):
            action = first_word.lower()
            text = rest.strip()
        else:
            action = None

        if ";" not in text:
            return ParsedCommand(
                action=None,
                error=(
                    "Please separate the candidate and job with ';'.\n"
                    "Example: send Jane Doe ; Backend Engineer"
                ),
            )

        candidate_ref, _, job_ref = text.partition(";")
        candidate_ref = candidate_ref.strip()
        job_ref = job_ref.strip()

        if not candidate_ref or not job_ref:
            return ParsedCommand(
                action=None,
                error="I need BOTH a candidate and a job.\nExample: send 1 ; 2",
            )

        if action is None:
            both_are_ids = candidate_ref.isdigit() and job_ref.isdigit()
            action = "get" if both_are_ids else "run"

        return ParsedCommand(
            action=action,
            candidate_ref=candidate_ref,
            job_ref=job_ref,
        )

    @staticmethod
    def handle(parsed: ParsedCommand, from_number: str = "") -> str:
        """Run the parsed command and return the reply text."""
        if parsed.action == "menu":
            return HELP_TEXT

        if parsed.error:
            return "⚠️ " + parsed.error + "\n\nSend 'help' for usage."

        try:
            candidate = PipelineService.resolve_candidate(parsed.candidate_ref)
            job = PipelineService.resolve_job(parsed.job_ref)
        except ResolutionError as exc:
            return "⚠️ " + str(exc)

        # Send an interview invitation to the candidate.
        if parsed.action == "send":
            if not WhatsAppService.can_send():
                return (
                    "⚠️ Twilio is not configured, so I can't message the candidate."
                )

            # Import locally to avoid loading interview-related code unnecessarily.
            from core.services.interview_session_service import (
                InterviewSessionService,
            )

            try:
                session, invite_text = InterviewSessionService.send_invite(
                    candidate,
                    job,
                    hr_number=from_number,
                )
            except ValueError as exc:
                return "⚠️ " + str(exc)

            try:
                candidate_number = "whatsapp:" + session.candidate_number
                WhatsAppService.send(candidate_number, invite_text)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Could not send interview invitation")
                return (
                    f"⚠️ The interview session was created for "
                    f"{candidate.full_name}, but the invitation could not be "
                    f"delivered: {exc}"
                )

            return (
                f"✅ Interview invitation sent to {candidate.full_name} "
                f"({session.total_questions} questions). "
                f"I'll message you when the evaluation is ready."
            )

        try:
            if parsed.action == "get":
                screening, questions = PipelineService.latest(candidate, job)
                if screening is None:
                    return (
                        f"No screening found yet for {candidate.full_name} / {job.title}.\n"
                        f"Send: run {candidate.id} ; {job.id}"
                    )
            else:
                screening, questions = PipelineService.run(candidate, job)
        except Exception as exc:  # noqa: BLE001
            logger.exception("WhatsApp pipeline failed")
            return f"⚠️ Something went wrong: {exc}"

        return WhatsAppService.format_results(
            candidate, job, screening, questions
        )

    @staticmethod
    def format_results(candidate, job, screening, questions) -> str:
        """Build the reply: screening summary, then interview questions if available."""
        text = _format_screening(candidate, job, screening)

        if questions is not None:
            text += "\n\n" + _format_questions(candidate, job, questions)
        else:
            text += (
                "\n\nNo interview questions: the candidate was rejected "
                "at screening."
            )

        return text

    @staticmethod
    def is_slow(parsed: ParsedCommand) -> bool:
        """The run command calls AI agents and may take a while."""
        return parsed.action == "run"

    @staticmethod
    def can_send() -> bool:
        """Return True when Twilio credentials are configured."""
        return bool(
            settings.TWILIO_ACCOUNT_SID
            and settings.TWILIO_AUTH_TOKEN
            and settings.TWILIO_WHATSAPP_FROM
        )

    @staticmethod
    def send(to: str, text: str) -> None:
        """Send WhatsApp messages through Twilio, respecting Sandbox rate limits."""
        from twilio.rest import Client

        client = Client(
            settings.TWILIO_ACCOUNT_SID,
            settings.TWILIO_AUTH_TOKEN,
        )

        pieces = split_message(text)

        for index, piece in enumerate(pieces):
            if index > 0:
                time.sleep(3)

            message = client.messages.create(
                from_=settings.TWILIO_WHATSAPP_FROM,
                to=to,
                body=piece,
            )
            logger.info(
                "Sent WhatsApp message %s (status=%s)",
                message.sid,
                message.status,
            )


def _format_screening(candidate, job, screening) -> str:
    """Turn a ScreeningResult row into a readable message."""
    strengths = ", ".join(screening.strengths) if screening.strengths else "—"
    missing = ", ".join(screening.missing_skills) if screening.missing_skills else "—"

    score = screening.score
    if float(score).is_integer():
        score = int(score)

    return (
        f"*Screening* — {candidate.full_name} / {job.title}\n"
        f"Score: {score}/100\n"
        f"Recommendation: {screening.get_recommendation_display()}\n"
        f"Strengths: {strengths}\n"
        f"Missing skills: {missing}\n"
        f"Summary: {screening.summary or '—'}"
    )


def _format_questions(candidate, job, questions) -> str:
    def block(title, items):
        if not items:
            return f"{title}:\n  —"
        lines = "\n".join(
            f"  {number}. {question}"
            for number, question in enumerate(items, start=1)
        )
        return f"{title}:\n{lines}"

    return (
        f"*Interview questions* — {candidate.full_name} / {job.title}\n"
        + block("Technical", questions.technical_questions)
        + "\n"
        + block("Behavioral", questions.behavioral_questions)
        + "\n"
        + block("Follow-up", questions.follow_up_questions)
    )
