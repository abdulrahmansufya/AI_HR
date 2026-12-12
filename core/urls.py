
from django.urls import path
from core.views import TwilioWhatsAppWebhookView

from .views import (
    create_department,
    create_job_position,
    create_candidate,
    upload_resume,
    get_screening_result,
    get_interview_questions,
    send_interview,
    interview_detail,
    record_interview_answer,
    evaluate_interview,
)

urlpatterns = [
    path("departments/", create_department, name="department-create"),
    path("job-positions/", create_job_position, name="job-position-create"),
    path("candidates/", create_candidate, name="candidate-create"),
    path("resumes/", upload_resume, name="resume-upload"),
    path("screening-results/<int:pk>/", get_screening_result, name="screening-result-detail"),
    path("interview-questions/<int:pk>/", get_interview_questions, name="interview-question-detail"),
    path("whatsapp/webhook/",TwilioWhatsAppWebhookView.as_view(),name="whatsapp-webhook"),
    path("interviews/send/", send_interview, name="interview-send"),
    path("interviews/<int:pk>/", interview_detail, name="interview-detail"),
    path("interviews/<int:pk>/answer/",record_interview_answer,name="interview-answer",),
    path("interviews/<int:pk>/evaluate/",evaluate_interview,name="interview-evaluate",),
]