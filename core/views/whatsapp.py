
import logging
import threading

from django.db import close_old_connections
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from core.models import InterviewSession
from core.services.interview_session_service import InterviewSessionService
from core.services.whatsapp import WhatsAppService, split_message

logger = logging.getLogger(__name__)


def build_twiml_reply(text: str) -> HttpResponse:
    from twilio.twiml.messaging_response import MessagingResponse

    response = MessagingResponse()

    for piece in split_message(text):
        response.message(piece)

    return HttpResponse(str(response), content_type="text/xml")


def _whatsapp_address(number: str) -> str:
    """Ensure a phone number is in Twilio WhatsApp address format."""
    number = (number or "").strip()

    if not number:
        return ""

    if number.startswith("whatsapp:"):
        return number

    return "whatsapp:" + number


def run_pipeline_in_background(to_number: str, parsed) -> None:
    """Run the screening pipeline outside the webhook request."""
    close_old_connections()

    try:
        reply_text = WhatsAppService.handle(
            parsed,
            from_number=to_number,
        )
        WhatsAppService.send(to_number, reply_text)

    except Exception:  # noqa: BLE001
        logger.exception("Background WhatsApp pipeline failed")

        try:
            WhatsAppService.send(
                to_number,
                "⚠️ Sorry, the screening job failed. Please try again.",
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not send the pipeline failure message")

    finally:
        close_old_connections()


def run_evaluation_in_background(session_id: int) -> None:
    """
    Evaluate a completed interview in the background, then send the result to HR.
    """
    close_old_connections()

    session = None

    try:
        session = (
            InterviewSession.objects
            .select_related(
                "candidate",
                "job_position",
                "screening_result",
            )
            .get(pk=session_id)
        )

        evaluation = InterviewSessionService.evaluate(session)

        if not WhatsAppService.can_send():
            logger.warning(
                "Evaluation completed for session %s, but Twilio is not configured.",
                session_id,
            )
            return

        hr_number = _whatsapp_address(session.hr_number)

        if not hr_number:
            logger.warning(
                "Evaluation completed for session %s, but no HR number was saved.",
                session_id,
            )
            return

        result_text = InterviewSessionService.format_evaluation_for_hr(
            evaluation
        )

        WhatsAppService.send(hr_number, result_text)

        logger.info(
            "Interview evaluation sent to HR for session %s",
            session_id,
        )

    except Exception:  # noqa: BLE001
        logger.exception(
            "Background interview evaluation failed for session %s",
            session_id,
        )

        if (
            session is not None
            and WhatsAppService.can_send()
            and session.hr_number
        ):
            try:
                WhatsAppService.send(
                    _whatsapp_address(session.hr_number),
                    (
                        f"⚠️ Evaluation failed for "
                        f"{session.candidate.full_name}. "
                        "Please check the interview session in the system."
                    ),
                )
            except Exception:  # noqa: BLE001
                logger.exception(
                    "Could not send evaluation failure message to HR"
                )

    finally:
        close_old_connections()


@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):
    """
    Handle incoming WhatsApp messages from both candidates and HR.

    A sender with an active interview session is treated as a candidate.
    Everyone else is treated as HR.
    """

    def get(self, request, *args, **kwargs):
        return HttpResponse(
            "WhatsApp webhook is live. Set this URL in Twilio."
        )

    def post(self, request, *args, **kwargs):
        body = request.POST.get("Body", "").strip()
        from_number = request.POST.get("From", "").strip()

        logger.info(
            "Incoming WhatsApp from %s: %r",
            from_number,
            body,
        )

        # ----------------------------------------------------------
        # 1. Candidate route: check for an active interview first.
        # ----------------------------------------------------------
        try:
            session = InterviewSessionService.find_active_session(
                from_number
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "Could not find an active interview for %s",
                from_number,
            )
            return build_twiml_reply(
                "⚠️ Something went wrong. Please try again."
            )

        if session is not None:
            try:
                result = InterviewSessionService.record_reply(
                    session,
                    body,
                )

                # Start evaluation in the background after the final answer.
                # The candidate receives the thank-you message immediately.
                if result.get("finished"):
                    threading.Thread(
                        target=run_evaluation_in_background,
                        args=(session.id,),
                        daemon=True,
                    ).start()

                return build_twiml_reply(result["reply"])

            except ValueError as exc:
                logger.warning(
                    "Invalid interview reply from %s: %s",
                    from_number,
                    exc,
                )
                return build_twiml_reply("⚠️ " + str(exc))

            except Exception:  # noqa: BLE001
                logger.exception(
                    "Could not process interview reply from %s",
                    from_number,
                )
                return build_twiml_reply(
                    "⚠️ We could not process your answer. Please try again."
                )

        # ----------------------------------------------------------
        # 2. HR route: no active candidate session, parse HR command.
        # ----------------------------------------------------------
        parsed = WhatsAppService.parse(body)

        if WhatsAppService.is_slow(parsed):
            if not WhatsAppService.can_send():
                return build_twiml_reply(
                    "⚠️ Twilio credentials are not configured on the server, "
                    "so I can't send results later."
                )

            threading.Thread(
                target=run_pipeline_in_background,
                args=(from_number, parsed),
                daemon=True,
            ).start()

            return build_twiml_reply(
                "⏳ Got it, running the screening now. "
                "I'll message you the results in a minute or two."
            )

        try:
            reply_text = WhatsAppService.handle(
                parsed,
                from_number=from_number,
            )

        except Exception:  # noqa: BLE001
            logger.exception("WhatsApp HR command handler failed")
            reply_text = "⚠️ Something went wrong. Please try again."

        return build_twiml_reply(reply_text)
