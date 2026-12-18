import unicodedata
from typing import Any, List

from pydantic import BaseModel, Field, field_validator, model_validator

# Комбинируемые знаки тонов (макрон, акут, гачек, гравис). Умлаут ü (U+0308) не трогаем.
_TONE_MARKS = {"\u0304", "\u0301", "\u030c", "\u0300"}


def _strip_tone(pinyin: str) -> str:
    """Removes tone marks and tone digits so only the sound itself remains."""
    decomposed = unicodedata.normalize("NFD", pinyin.lower())
    kept = [ch for ch in decomposed if ch not in _TONE_MARKS and not ch.isdigit()]
    return unicodedata.normalize("NFC", "".join(kept)).replace(" ", "")


class SyllableDiagnostic(BaseModel):
    """Represents phonetic evaluation for a single Mandarin syllable."""

    hanzi: str = Field(..., description="Target Chinese character")
    expected_pinyin: str = Field(..., description="Standard Pinyin with tone mark or number")
    detected_pinyin: str = Field(default="", description="Actual Pinyin produced by the speaker")
    is_tone_correct: bool = Field(..., description="Whether the pitch contour matched the target tone")
    is_phoneme_correct: bool = Field(..., description="Whether initial and final sounds matched")
    error_explanation: str = Field(default="", description="Specific explanation if an error occurred")

    @model_validator(mode="before")
    @classmethod
    def _fill_missing_flags(cls, data: Any) -> Any:
        """DeepSeek sometimes omits a flag; derive it by comparing the two Pinyin strings."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        expected = str(data.get("expected_pinyin") or "")
        detected = str(data.get("detected_pinyin") or "")

        if data.get("is_phoneme_correct") is None:
            data["is_phoneme_correct"] = bool(detected) and _strip_tone(expected) == _strip_tone(detected)
        if data.get("is_tone_correct") is None:
            data["is_tone_correct"] = bool(detected) and expected.strip().lower() == detected.strip().lower()
        return data


class PronunciationReport(BaseModel):
    """Structured pedagogical response returned by the DeepSeek analysis engine."""

    overall_score: int = Field(..., ge=0, le=100, description="Overall pronunciation score from 0 to 100")
    syllables: List[SyllableDiagnostic] = Field(default_factory=list)
    tone_summary: str = Field(default="", description="Detailed feedback on tone accuracy and sandhi")
    phoneme_summary: str = Field(default="", description="Detailed feedback on initials (shengmu) and finals (yunmu)")
    articulation_advice: str = Field(default="", description="Actionable physical tongue/lip positioning advice")

    @field_validator("overall_score", mode="before")
    @classmethod
    def _round_and_clamp_score(cls, value: Any) -> Any:
        """Accepts 85.5, '85' or 120 from the model and brings it into 0..100."""
        try:
            return max(0, min(100, round(float(value))))
        except (TypeError, ValueError):
            return value
