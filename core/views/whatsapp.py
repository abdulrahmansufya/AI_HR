import logging
import threading

from django.db import close_old_connections
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from core.services.whatsapp import WhatsAppService, split_message

logger = logging.getLogger(__name__)


def build_twiml_reply(text: str) -> HttpResponse:
    from twilio.twiml.messaging_response import MessagingResponse

    response = MessagingResponse()
    for piece in split_message(text):
        response.message(piece)
    return HttpResponse(str(response), content_type="text/xml")


def run_pipeline_in_background(to_number: str, parsed) -> None:
    close_old_connections()
    try:
        reply_text = WhatsAppService.handle(parsed)      # runs the AI agents
        WhatsAppService.send(to_number, reply_text)      # sends the result back
    except Exception:  # noqa: BLE001
        logger.exception("Background WhatsApp job failed")
        try:
            WhatsAppService.send(
                to_number,
                "⚠️ Sorry, the screening job failed. Please try again.",
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not send the failure message either")
    finally:
        close_old_connections()



@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):
    """
    Twilio calls this URL (POST) for every incoming WhatsApp message.

    - Fast commands (help / get / errors): answer directly in the TwiML response.
    - Slow commands (run): acknowledge right away in TwiML, then do the AI work in
      a background thread and send the result with the REST API. Twilio gives up
      on a webhook after ~15s (error 11200), so a slow reply would never arrive.
    """

    def get(self, request, *args, **kwargs):
        return HttpResponse("WhatsApp webhook is live. Set this URL in Twilio.")

    def post(self, request, *args, **kwargs):
        body = request.POST.get("Body", "")
        from_number = request.POST.get("From", "")  # e.g. "whatsapp:+9627XXXXXXXX"
        logger.info("Incoming WhatsApp from %s: %r", from_number, body)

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
            reply_text = WhatsAppService.handle(parsed)
        except Exception:  # noqa: BLE001
            logger.exception("WhatsApp handler failed")
            reply_text = "⚠️ Something went wrong. Please try again."
        return build_twiml_reply(reply_text)
