import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import List

import speech_recognition as sr
from pypinyin import Style, pinyin


class AudioProcessingError(Exception):
    """Raised when audio capture or cloud transcription fails."""


@dataclass(frozen=True)
class PhoneticComparisonPayload:
    """Pre-processed phonetic data prepared for the LLM evaluation engine."""

    target_hanzi: str
    target_pinyin_marked: str
    target_pinyin_numbered: List[str]
    recognized_hanzi: str
    recognized_pinyin_marked: str
    recognized_pinyin_numbered: List[str]


class CloudAudioProcessor:
    """Handles cloud speech-to-text transcription and Pinyin phonetic extraction."""

    def __init__(self) -> None:
        self._recognizer = sr.Recognizer()

    @staticmethod
    def extract_pinyin_marked(text: str) -> str:
        """Converts Chinese characters into tone-marked Pinyin (e.g., 'nǐ hǎo')."""
        syllables = pinyin(text, style=Style.TONE, errors="ignore")
        return " ".join(item[0] for item in syllables if item)

    @staticmethod
    def extract_pinyin_numbered(text: str) -> List[str]:
        """Converts Chinese characters into numbered tone syllables (e.g., ['ni3', 'hao3'])."""
        syllables = pinyin(
            text,
            style=Style.TONE3,
            neutral_tone_with_five=True,
            errors="ignore",
        )
        return [item[0] for item in syllables if item]

    def _transcribe_sync(self, wav_path: Path) -> str:
        if not wav_path.exists() or wav_path.stat().st_size == 0:
            raise AudioProcessingError("Recorded audio file is missing or empty.")

        try:
            with sr.AudioFile(str(wav_path)) as source:
                audio_data = self._recognizer.record(source)
            transcript = self._recognizer.recognize_google(audio_data, language="zh-CN")
            return str(transcript).strip()
        except sr.UnknownValueError as exc:
            raise AudioProcessingError(
                "Speech was unclear or could not be recognized as Mandarin."
            ) from exc
        except sr.RequestError as exc:
            raise AudioProcessingError(
                f"Cloud STT service is unreachable: {exc}"
            ) from exc
        except Exception as exc:
            raise AudioProcessingError(f"Failed to process WAV file: {exc}") from exc

    async def process_recording(
        self, wav_path: Path, target_hanzi: str
    ) -> PhoneticComparisonPayload:
        """Transcribes user audio asynchronously and builds a phonetic comparison payload."""
        recognized_hanzi = await asyncio.to_thread(self._transcribe_sync, wav_path)
        return self.build_payload(target_hanzi=target_hanzi, recognized_hanzi=recognized_hanzi)

    @classmethod
    def build_payload(
        cls, target_hanzi: str, recognized_hanzi: str
    ) -> PhoneticComparisonPayload:
        """Constructs structured Pinyin comparison data from target and recognized strings."""
        clean_target = "".join(ch for ch in target_hanzi if "\u4e00" <= ch <= "\u9fff")
        clean_recognized = "".join(ch for ch in recognized_hanzi if "\u4e00" <= ch <= "\u9fff")

        return PhoneticComparisonPayload(
            target_hanzi=clean_target or target_hanzi,
            target_pinyin_marked=cls.extract_pinyin_marked(clean_target),
            target_pinyin_numbered=cls.extract_pinyin_numbered(clean_target),
            recognized_hanzi=clean_recognized or recognized_hanzi,
            recognized_pinyin_marked=cls.extract_pinyin_marked(clean_recognized),
            recognized_pinyin_numbered=cls.extract_pinyin_numbered(clean_recognized),
        )