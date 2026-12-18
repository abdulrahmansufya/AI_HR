
import logging

from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from core.models import InterviewSession
from core.serializers import (
    InterviewSessionSerializer,
    SendInterviewSerializer,
    RecordAnswerSerializer,
    AnswerEvaluationSerializer,
)
from core.services.interview_session_service import InterviewSessionService
from core.services.whatsapp import WhatsAppService


logger = logging.getLogger(__name__)


@api_view(["POST"])
def send_interview(request):
    serializer = SendInterviewSerializer(data=request.data)

    if not serializer.is_valid():
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    candidate = serializer.validated_data["candidate"]
    job_position = serializer.validated_data["job_position"]
    hr_number = serializer.validated_data.get("hr_number", "")

    try:
        session, invitation = InterviewSessionService.send_invite(
            candidate=candidate,
            job_position=job_position,
            hr_number=hr_number,
        )
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    whatsapp_sent = False
    warning = None

    if WhatsAppService.can_send():
        try:
            WhatsAppService.send(
                to=f"whatsapp:{session.candidate_number}",
                text=invitation,
            )
            whatsapp_sent = True
        except Exception as exc:
            logger.exception("Failed to send interview invitation")
            warning = (
                f"Interview session created, but WhatsApp delivery failed: {exc}"
            )
    else:
        warning = (
            "Interview session created, but WhatsApp is not configured."
        )

    return Response(
        {
            "session": InterviewSessionSerializer(session).data,
            "invite_text": invitation,
            "whatsapp_sent": whatsapp_sent,
            "warning": warning,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
def interview_detail(request, pk):
    session = get_object_or_404(
        InterviewSession.objects
        .select_related("candidate", "job_position", "question_set")
        .prefetch_related("answers"),
        pk=pk,
    )

    return Response(
        InterviewSessionSerializer(session).data,
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
def record_interview_answer(request, pk):
    session = get_object_or_404(InterviewSession, pk=pk)

    serializer = RecordAnswerSerializer(data=request.data)

    if not serializer.is_valid():
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        result = InterviewSessionService.record_reply(
            session=session,
            text=serializer.validated_data["text"],
        )
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    session.refresh_from_db()

    return Response(
        {
            "reply": result["reply"],
            "finished": result["finished"],
            "status": session.status,
            "session": InterviewSessionSerializer(session).data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
def evaluate_interview(request, pk):
    session = get_object_or_404(
        InterviewSession.objects.select_related(
            "candidate",
            "job_position",
        ),
        pk=pk,
    )

    try:
        evaluation = InterviewSessionService.evaluate(session)
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception:
        logger.exception("Interview evaluation failed")
        return Response(
            {"error": "Interview evaluation failed. Check the server logs."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    whatsapp_sent = False
    warning = None

    if session.hr_number and WhatsAppService.can_send():
        try:
            WhatsAppService.send(
                to=f"whatsapp:{session.hr_number}",
                text=InterviewSessionService.format_evaluation_for_hr(
                    evaluation
                ),
            )
            whatsapp_sent = True
        except Exception as exc:
            logger.exception("Failed to send evaluation to HR")
            warning = (
                f"Evaluation completed, but WhatsApp delivery failed: {exc}"
            )
    elif session.hr_number:
        warning = (
            "Evaluation completed, but WhatsApp is not configured."
        )

    return Response(
        {
            "evaluation": AnswerEvaluationSerializer(evaluation).data,
            "whatsapp_sent": whatsapp_sent,
            "warning": warning,
        },
        status=status.HTTP_200_OK,
    )
