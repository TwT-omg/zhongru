from typing import List
from pydantic import BaseModel, Field


class SyllableDiagnostic(BaseModel):
    """Represents phonetic evaluation for a single Mandarin syllable."""

    hanzi: str = Field(..., description="Target Chinese character")
    expected_pinyin: str = Field(..., description="Standard Pinyin with tone mark or number")
    detected_pinyin: str = Field(..., description="Actual Pinyin produced by the speaker")
    is_tone_correct: bool = Field(..., description="Whether the pitch contour matched the target tone")
    is_phoneme_correct: bool = Field(..., description="Whether initial and final sounds matched")
    error_explanation: str = Field(default="", description="Specific explanation if an error occurred")


class PronunciationReport(BaseModel):
    """Structured pedagogical response returned by the DeepSeek analysis engine."""

    overall_score: int = Field(..., ge=0, le=100, description="Overall pronunciation score from 0 to 100")
    syllables: List[SyllableDiagnostic] = Field(default_factory=list)
    tone_summary: str = Field(..., description="Detailed feedback on tone accuracy and sandhi")
    phoneme_summary: str = Field(..., description="Detailed feedback on initials (shengmu) and finals (yunmu)")
    articulation_advice: str = Field(..., description="Actionable physical tongue/lip positioning advice")