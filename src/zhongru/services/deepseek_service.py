import json
import httpx
from pydantic import ValidationError

from zhongru.core.config import DEEPSEEK_API_URL, DEEPSEEK_MODEL, HTTP_TIMEOUT_SECONDS
from zhongru.models.feedback import PronunciationReport
from zhongru.services.audio_service import PhoneticComparisonPayload


PARSE_ATTEMPTS = 2


class DeepSeekServiceError(Exception):
    """Raised when the DeepSeek API request fails or returns malformed data."""


LANGUAGE_NAMES = {
    "ru": "Russian (Русский язык)",
    "en": "English",
    "zh": "Simplified Chinese (简体中文)",
}


class DeepSeekPronunciationEvaluator:
    """Communicates with the DeepSeek API to evaluate Mandarin phonetics and tones."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key.strip()

    def update_api_key(self, api_key: str) -> None:
        self._api_key = api_key.strip()

    @staticmethod
    def _build_system_prompt(ui_locale: str) -> str:
        feedback_lang = LANGUAGE_NAMES.get(ui_locale, "English")
        return (
            "You are an expert Mandarin Chinese (Putonghua) phonetics professor. "
            "Your task is to compare the learner's recognized speech against the target phrase "
            "and diagnose pronunciation errors in tones (1st, 2nd, 3rd, 4th, neutral, and tone sandhi) "
            "as well as initials (shengmu, e.g., zh/ch/sh vs j/q/x vs z/c/s) and finals (yunmu, e.g., -n vs -ng, u vs ü).\n\n"
            f"IMPORTANT: Write all explanatory text fields ('error_explanation', 'tone_summary', "
            f"'phoneme_summary', 'articulation_advice') strictly in {feedback_lang}.\n\n"
            "Return ONLY a valid JSON object matching this exact structure. "
            "EVERY syllable object MUST contain ALL six keys (hanzi, expected_pinyin, detected_pinyin, "
            "is_tone_correct, is_phoneme_correct, error_explanation); never omit a key, and use "
            "true/false (not strings) for the two boolean fields:\n"
            "{\n"
            '  "overall_score": <int 0-100>,\n'
            '  "syllables": [\n'
            "    {\n"
            '      "hanzi": "<single target character>",\n'
            '      "expected_pinyin": "<tone-marked pinyin>",\n'
            '      "detected_pinyin": "<detected tone-marked pinyin or empty if missed>",\n'
            '      "is_tone_correct": <bool>,\n'
            '      "is_phoneme_correct": <bool>,\n'
            '      "error_explanation": "<concise explanation of what went wrong for this syllable>"\n'
            "    }\n"
            "  ],\n"
            '  "tone_summary": "<detailed feedback on tone contours and sandhi>",\n'
            '  "phoneme_summary": "<detailed feedback on initials and finals>",\n'
            '  "articulation_advice": "<concrete physical advice on tongue, teeth, and airflow>"\n'
            "}"
        )

    @staticmethod
    def _build_user_prompt(payload: PhoneticComparisonPayload) -> str:
        return json.dumps(
            {
                "target_hanzi": payload.target_hanzi,
                "target_pinyin_marked": payload.target_pinyin_marked,
                "target_pinyin_numbered": payload.target_pinyin_numbered,
                "learner_recognized_hanzi": payload.recognized_hanzi,
                "learner_recognized_pinyin_marked": payload.recognized_pinyin_marked,
                "learner_recognized_pinyin_numbered": payload.recognized_pinyin_numbered,
            },
            ensure_ascii=False,
        )

    async def evaluate(
        self, payload: PhoneticComparisonPayload, ui_locale: str = "ru"
    ) -> PronunciationReport:
        """Sends phonetic payload to DeepSeek and returns a validated PronunciationReport."""
        if not self._api_key:
            raise DeepSeekServiceError(
                "DeepSeek API key is missing. Please set it in the Settings tab."
            )

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        request_body = {
            "model": DEEPSEEK_MODEL,
            "messages": [
                {"role": "system", "content": self._build_system_prompt(ui_locale)},
                {"role": "user", "content": self._build_user_prompt(payload)},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }

        last_parse_error: Exception | None = None
        for _attempt in range(PARSE_ATTEMPTS):
            try:
                async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
                    response = await client.post(
                        DEEPSEEK_API_URL, headers=headers, json=request_body
                    )
            except httpx.RequestError as exc:
                raise DeepSeekServiceError(f"Network error while contacting DeepSeek: {exc}") from exc

            if response.status_code != 200:
                raise DeepSeekServiceError(
                    f"DeepSeek API returned HTTP {response.status_code}: {response.text}"
                )

            try:
                raw_json = response.json()
                content_str = raw_json["choices"][0]["message"]["content"]
                return PronunciationReport.model_validate_json(content_str)
            except (KeyError, IndexError, ValidationError, json.JSONDecodeError) as exc:
                # Модель иногда отвечает неполным JSON; второй запрос обычно возвращает корректный.
                last_parse_error = exc

        raise DeepSeekServiceError(
            f"Failed to parse DeepSeek response schema: {last_parse_error}"
        ) from last_parse_error
