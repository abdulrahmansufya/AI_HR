
import json
import logging

from crewai.flow import Flow, start

from core.crews import AnswerEvaluationCrew
from core.models import InterviewSession, AnswerEvaluation
from core.utils import parse_json_output

from .schema import InterviewEvaluationState


logger = logging.getLogger(__name__)

VALID_RECOMMENDATIONS = {"hire", "hold", "reject"}


class InterviewEvaluationFlow(Flow[InterviewEvaluationState]):

    @start()
    async def evaluate_answers(self):

        result = await (
            AnswerEvaluationCrew().crew().kickoff_async(
                inputs={
                    "job_title": self.state.job_title,
                    "job_description": self.state.job_description,
                    "required_skills": self.state.required_skills,
                    "screening_report": self.state.screening_report,
                    "qa_pairs": self.state.qa_pairs,
                }
            )
        )

        try:
            self.state.evaluation_output = parse_json_output(result.raw)

        except json.JSONDecodeError as exc:
            logger.exception(
                "Answer Evaluation Crew returned invalid JSON."
            )

            self.state.evaluation_output = {
                "error": f"Invalid JSON returned by answer evaluator: {exc}"
            }

        return self.state.evaluation_output

    @staticmethod
    def _load_inputs_from_db(session_id):

        session = (
            InterviewSession.objects
            .select_related(
                "candidate",
                "job_position",
                "screening_result",
            )
            .prefetch_related("answers")
            .get(pk=session_id)
        )

        if session.status != InterviewSession.Status.COMPLETED:
            raise ValueError(
                "The interview must be completed before evaluation."
            )

        answers = []

        for answer in session.answers.all():
            answers.append({
                "order": answer.order,
                "category": answer.category,
                "question": answer.question_text,
                "answer": answer.answer_text,
            })

        if not answers:
            raise ValueError("No interview answers found.")

        screening_report = {}

        if session.screening_result:
            screening_report = (
                session.screening_result.raw_report or {}
            )

        return {
            "session": session,
            "job_title": session.job_position.title,
            "job_description": session.job_position.description or "",
            "required_skills": ", ".join(
                session.job_position.required_skills or []
            ),
            "screening_report": json.dumps(
                screening_report,
                ensure_ascii=False,
            ),
            "qa_pairs": json.dumps(
                answers,
                ensure_ascii=False,
            ),
        }

    @staticmethod
    def _normalize_score(value):

        try:
            score = float(value)
        except (TypeError, ValueError):
            raise ValueError("Invalid evaluation score.")

        return max(0.0, min(100.0, score))

    def _persist_results(self, session):

        report = self.state.evaluation_output or {}

        if "error" in report:
            raise ValueError(report["error"])

        interview_score = self._normalize_score(
            report.get("interview_score")
        )

        if session.screening_result:
            screening_score = self._normalize_score(
                session.screening_result.score
            )

            final_score = round(
                (0.4 * screening_score) + (0.6 * interview_score),
                1,
            )
        else:
            final_score = round(interview_score, 1)

        recommendation = str(
            report.get("recommendation", "hold")
        ).lower().strip()

        if recommendation not in VALID_RECOMMENDATIONS:
            recommendation = "hold"

        answers = report.get("answers", [])
        strengths = report.get("strengths", [])
        concerns = report.get("concerns", [])

        if not isinstance(answers, list):
            answers = []

        if not isinstance(strengths, list):
            strengths = []

        if not isinstance(concerns, list):
            concerns = []

        evaluation, _ = AnswerEvaluation.objects.update_or_create(
            session=session,
            defaults={
                "per_answer": answers,
                "interview_score": interview_score,
                "final_score": final_score,
                "strengths": strengths,
                "concerns": concerns,
                "final_recommendation": recommendation,
                "summary": report.get("summary", ""),
                "raw_report": report,
            },
        )

        session.status = InterviewSession.Status.EVALUATED
        session.save(update_fields=["status"])

        return evaluation

    def kickoff(self, session_id=None):

        if session_id is None:
            raise ValueError("session_id is required.")

        data = self._load_inputs_from_db(session_id)

        session = data.pop("session")

        self.state.session_id = session.id
        self.state.job_title = data["job_title"]
        self.state.job_description = data["job_description"]
        self.state.required_skills = data["required_skills"]
        self.state.screening_report = data["screening_report"]
        self.state.qa_pairs = data["qa_pairs"]

        super().kickoff()

        return self._persist_results(session)
