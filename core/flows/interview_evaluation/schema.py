
from typing import Optional, Dict, Any

from pydantic import BaseModel, Field


class InterviewEvaluationState(BaseModel):

    # Session
    session_id: Optional[int] = None

    # Inputs
    job_title: str = ""
    job_description: str = ""
    required_skills: str = ""
    screening_report: str = ""
    qa_pairs: str = ""

    # Output
    evaluation_output: Dict[str, Any] = Field(default_factory=dict)
