
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.models import (
    Candidate,
    JobPosition,
    ScreeningResult,
    InterviewQuestionSet,
    InterviewSession,
    InterviewAnswer,
)


class InterviewSessionService:

    @staticmethod
    def normalize_phone(raw_number):
        if not raw_number:
            return ""

        number = str(raw_number).strip()

        if number.lower().startswith("whatsapp:"):
            number = number.split(":", 1)[1]

        number = (
            number.replace(" ", "")
            .replace("-", "")
            .replace("(", "")
            .replace(")", "")
        )

        if number and not number.startswith("+"):
            number = f"+{number}"

        return number

    @staticmethod
    def _build_questions(question_set):
        questions = []

        question_groups = [
            ("technical", question_set.technical_questions or []),
            ("behavioral", question_set.behavioral_questions or []),
            ("follow_up", question_set.follow_up_questions or []),
        ]

        for category, group in question_groups:
            for question in group:

                if isinstance(question, dict):
                    question_text = (
                        question.get("question")
                        or question.get("text")
                        or question.get("question_text")
                    )
                else:
                    question_text = str(question)

                if question_text:
                    questions.append({
                        "category": category,
                        "text": question_text,
                    })

        return questions

    @classmethod
    def send_invite(cls, candidate, job_position, hr_number=""):

        screening = (
            ScreeningResult.objects
            .filter(
                candidate=candidate,
                job_position=job_position,
            )
            .order_by("-generated_at")
            .first()
        )

        if screening is None:
            raise ValueError("Run screening first.")

        if screening.recommendation == "reject":
            raise ValueError(
                "Interview cannot be started because the candidate was rejected."
            )

        question_set = (
            InterviewQuestionSet.objects
            .filter(
                candidate=candidate,
                job_position=job_position,
                screening_result=screening,
            )
            .order_by("-generated_at")
            .first()
        )

        if question_set is None:
            raise ValueError(
                "No interview questions found for this candidate."
            )

        if not candidate.phone:
            raise ValueError(
                "Candidate does not have a phone number."
            )

        candidate_number = cls.normalize_phone(candidate.phone)
        normalized_hr_number = cls.normalize_phone(hr_number)

        active_session = InterviewSession.objects.filter(
            candidate=candidate,
            job_position=job_position,
            status__in=[
                InterviewSession.Status.INVITED,
                InterviewSession.Status.IN_PROGRESS,
            ],
        ).exists()

        if active_session:
            raise ValueError(
                "An active interview session already exists for this candidate."
            )

        questions = cls._build_questions(question_set)

        if not questions:
            raise ValueError("The interview question set is empty.")

        # Optional question limit for testing.
        # If not configured, all questions will be used.
        max_questions = getattr(
            settings,
            "INTERVIEW_MAX_QUESTIONS",
            None,
        )

        if max_questions:
            max_questions = int(max_questions)
            if max_questions > 0:
                questions = questions[:max_questions]

        session = InterviewSession.objects.create(
            candidate=candidate,
            job_position=job_position,
            question_set=question_set,
            screening_result=screening,
            questions=questions,
            candidate_number=candidate_number,
            hr_number=normalized_hr_number,
            status=InterviewSession.Status.INVITED,
        )

        invitation = (
            f"Hello {candidate.full_name},\n\n"
            f"You are invited to an interview for the position of "
            f"{job_position.title}.\n\n"
            f"This interview contains {session.total_questions} questions.\n"
            "When you are ready, reply START to begin your interview.\n"
            "You will receive one question at a time."
        )

        return session, invitation

    @classmethod
    def find_active_session(cls, from_number):

        candidate_number = cls.normalize_phone(from_number)

        return (
            InterviewSession.objects
            .filter(
                candidate_number=candidate_number,
                status__in=[
                    InterviewSession.Status.INVITED,
                    InterviewSession.Status.IN_PROGRESS,
                ],
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def format_question(session):

        if session.current_index >= session.total_questions:
            return "The interview has been completed."

        question = session.questions[session.current_index]
        question_number = session.current_index + 1

        return (
            f"Question {question_number} of {session.total_questions} "
            f"({question['category']}):\n\n"
            f"{question['text']}"
        )

    @classmethod
    def record_reply(cls, session, text):

        text = (text or "").strip()

        with transaction.atomic():

            session = (
                InterviewSession.objects
                .select_for_update()
                .get(pk=session.pk)
            )

            if session.status == InterviewSession.Status.INVITED:

                if text.upper() != "START":
                    return {
                        "reply": "Reply START when you're ready.",
                        "finished": False,
                    }

                session.status = InterviewSession.Status.IN_PROGRESS
                session.started_at = timezone.now()

                session.save(
                    update_fields=["status", "started_at"]
                )

                return {
                    "reply": cls.format_question(session),
                    "finished": False,
                }

            if session.status != InterviewSession.Status.IN_PROGRESS:
                return {
                    "reply": "This interview session is not active.",
                    "finished": False,
                }

            if not text:
                return {
                    "reply": cls.format_question(session),
                    "finished": False,
                }

            if session.current_index >= session.total_questions:
                return {
                    "reply": "The interview has already been completed.",
                    "finished": True,
                }

            question = session.questions[session.current_index]

            InterviewAnswer.objects.create(
                session=session,
                order=session.current_index + 1,
                category=question["category"],
                question_text=question["text"],
                answer_text=text,
            )

            session.current_index += 1

            if session.current_index >= session.total_questions:

                session.status = InterviewSession.Status.COMPLETED
                session.completed_at = timezone.now()

                session.save(
                    update_fields=[
                        "current_index",
                        "status",
                        "completed_at",
                    ]
                )

                return {
                    "reply": (
                        "Thank you! You have completed all interview questions. "
                        "Your answers will now be evaluated."
                    ),
                    "finished": True,
                }

            session.save(update_fields=["current_index"])

            return {
                "reply": cls.format_question(session),
                "finished": False,
            }

    @staticmethod
    def evaluate(session):

        session.refresh_from_db()

        if session.status != InterviewSession.Status.COMPLETED:
            raise ValueError(
                "The interview must be completed before evaluation."
            )

        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow

        InterviewEvaluationFlow().kickoff(
            session_id=session.id
        )

        session.refresh_from_db()

        return session.evaluation

    @staticmethod
    def format_evaluation_for_hr(evaluation):

        session = evaluation.session

        lines = [
            "Interview Evaluation Result",
            "",
            f"Candidate: {session.candidate.full_name}",
            f"Job: {session.job_position.title}",
            "",
        ]

        if session.screening_result:
            lines.append(
                f"Screening Score: {session.screening_result.score}/100"
            )

        lines.extend([
            f"Interview Score: {evaluation.interview_score}/100",
            f"Final Score: {evaluation.final_score}/100",
            f"Recommendation: {evaluation.final_recommendation.upper()}",
            "",
            f"Summary: {evaluation.summary or '—'}",
        ])

        if evaluation.strengths:
            lines.extend(["", "Strengths:"])
            lines.extend(
                f"- {item}" for item in evaluation.strengths
            )

        if evaluation.concerns:
            lines.extend(["", "Concerns:"])
            lines.extend(
                f"- {item}" for item in evaluation.concerns
            )

        return "\n".join(lines)
