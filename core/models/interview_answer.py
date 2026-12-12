
from django.db import models

from .interview_session import InterviewSession


class InterviewAnswer(models.Model):

    class Category(models.TextChoices):
        TECHNICAL = "technical", "Technical"
        BEHAVIORAL = "behavioral", "Behavioral"
        FOLLOW_UP = "follow_up", "Follow Up"

    session = models.ForeignKey(
        InterviewSession,
        on_delete=models.CASCADE,
        related_name="answers",
    )

    order = models.PositiveIntegerField()

    category = models.CharField(
        max_length=20,
        choices=Category.choices,
    )

    question_text = models.TextField()
    answer_text = models.TextField()

    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order"]
        unique_together = ("session", "order")

    def __str__(self):
        return f"{self.session.candidate.full_name} - Answer {self.order}"
