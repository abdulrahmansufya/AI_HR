
from rest_framework import serializers

from core.models import (
    Candidate,
    JobPosition,
    InterviewSession,
    InterviewAnswer,
    AnswerEvaluation,
)


class InterviewAnswerSerializer(serializers.ModelSerializer):

    class Meta:
        model = InterviewAnswer
        fields = "__all__"
        read_only_fields = tuple(
            field.name for field in InterviewAnswer._meta.fields
        )


class AnswerEvaluationSerializer(serializers.ModelSerializer):

    class Meta:
        model = AnswerEvaluation
        fields = "__all__"
        read_only_fields = tuple(
            field.name for field in AnswerEvaluation._meta.fields
        )


class InterviewSessionSerializer(serializers.ModelSerializer):
    answers = InterviewAnswerSerializer(many=True, read_only=True)
    evaluation = AnswerEvaluationSerializer(read_only=True)

    class Meta:
        model = InterviewSession
        fields = [
            "id",
            "candidate",
            "job_position",
            "question_set",
            "screening_result",
            "questions",
            "current_index",
            "status",
            "candidate_number",
            "hr_number",
            "created_at",
            "started_at",
            "completed_at",
            "answers",
            "evaluation",
        ]
        read_only_fields = fields


class SendInterviewSerializer(serializers.Serializer):
    candidate_id = serializers.PrimaryKeyRelatedField(
        queryset=Candidate.objects.all(),
        source="candidate",
    )
    job_position_id = serializers.PrimaryKeyRelatedField(
        queryset=JobPosition.objects.all(),
        source="job_position",
    )
    hr_number = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )


class RecordAnswerSerializer(serializers.Serializer):
    text = serializers.CharField(
        allow_blank=True,
        trim_whitespace=True,
    )
