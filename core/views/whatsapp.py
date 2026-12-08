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
    return HttpResponse(str(response), content_type="application/xml")


def run_pipeline_in_background(to_number: str, parsed) -> None:
    close_old_connections()
    try:
        reply_text = WhatsAppService.handle(parsed)      # runs the AI agents
        WhatsAppService.send(to_number, reply_text)      # sends the result back
    except Exception:  # noqa: BLE001
        logger.exception("Background WhatsApp job failed")
        WhatsAppService.send(
            to_number,
            "⚠️ Sorry, the screening job failed. Please try again.",
        )
    finally:
        close_old_connections()



@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):

    def get(self, request, *args, **kwargs):
        return HttpResponse("WhatsApp webhook is live. Set this URL in Twilio.")

    
@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):

    def get(self, request, *args, **kwargs):
        return HttpResponse("WhatsApp webhook is live.")

    def post(self, request, *args, **kwargs):
        from twilio.twiml.messaging_response import MessagingResponse

        response = MessagingResponse()
        response.message("Hello! Twilio WhatsApp reply test successful.")

        return HttpResponse(
            str(response),
            content_type="text/xml"
        )
