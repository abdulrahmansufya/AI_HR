
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator

from .interview_session import InterviewSession


class AnswerEvaluation(models.Model):

    class Recommendation(models.TextChoices):
        HIRE = "hire", "Hire"
        HOLD = "hold", "Hold"
        REJECT = "reject", "Reject"

    session = models.OneToOneField(
        InterviewSession,
        on_delete=models.CASCADE,
        related_name="evaluation",
    )

    per_answer = models.JSONField(default=list)

    interview_score = models.FloatField(
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ]
    )

    final_score = models.FloatField(
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ]
    )

    strengths = models.JSONField(default=list, blank=True)
    concerns = models.JSONField(default=list, blank=True)

    final_recommendation = models.CharField(
        max_length=10,
        choices=Recommendation.choices,
    )

    summary = models.TextField(blank=True)

    raw_report = models.JSONField(default=dict, blank=True)

    generated_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.session.candidate.full_name} - "
            f"{self.interview_score}%"
        )
