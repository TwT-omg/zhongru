import array
import asyncio
import json
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import httpx
from pypinyin import Style, pinyin

# Неофициальный публичный эндпоинт распознавания речи (тот же, что использовала
# библиотека SpeechRecognition). Работает без FLAC: принимает «сырой» PCM.
STT_ENDPOINT = "https://www.google.com/speech-api/v2/recognize"
STT_API_KEY = "AIzaSyBOti4mM-6x9WDnZIjIeyEU21OpBXqWBgw"
STT_LANGUAGE = "zh-CN"
STT_TIMEOUT_SECONDS = 25.0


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


def read_wav_as_mono_pcm16(wav_path: Path) -> Tuple[bytes, int]:
    """Reads a PCM16 WAV file and returns (mono little-endian PCM bytes, sample rate)."""
    try:
        with wave.open(str(wav_path), "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise AudioProcessingError(f"Unsupported or corrupted WAV file: {exc}") from exc

    if width != 2:
        raise AudioProcessingError(
            f"Expected 16-bit PCM audio, got {width * 8}-bit."
        )
    if not frames:
        raise AudioProcessingError("Recorded audio contains no samples.")

    if channels > 1:
        samples = array.array("h")
        samples.frombytes(frames[: len(frames) - len(frames) % (2 * channels)])
        mono = array.array(
            "h",
            (
                int(sum(samples[i : i + channels]) / channels)
                for i in range(0, len(samples), channels)
            ),
        )
        frames = mono.tobytes()

    return frames, rate


def parse_stt_response(text: str) -> str:
    """Extracts the best transcript from the multi-line JSON reply of the STT service."""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            results = json.loads(line).get("result", [])
        except json.JSONDecodeError:
            continue
        if not results:
            continue
        alternatives = results[0].get("alternative", [])
        if alternatives:
            transcript = alternatives[0].get("transcript", "")
            if transcript:
                return str(transcript).strip()
    raise AudioProcessingError(
        "Speech was unclear or could not be recognized as Mandarin."
    )


class CloudAudioProcessor:
    """Handles cloud speech-to-text transcription and Pinyin phonetic extraction."""

    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        self._client = client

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

    async def _transcribe(self, wav_path: Path) -> str:
        if not wav_path.exists() or wav_path.stat().st_size == 0:
            raise AudioProcessingError("Recorded audio file is missing or empty.")

        pcm, rate = await asyncio.to_thread(read_wav_as_mono_pcm16, wav_path)

        params = {
            "client": "chromium",
            "lang": STT_LANGUAGE,
            "key": STT_API_KEY,
            "pFilter": "0",
        }
        headers = {"Content-Type": f"audio/l16; rate={rate}"}

        try:
            if self._client is not None:
                response = await self._client.post(
                    STT_ENDPOINT, params=params, headers=headers, content=pcm
                )
            else:
                async with httpx.AsyncClient(timeout=STT_TIMEOUT_SECONDS) as client:
                    response = await client.post(
                        STT_ENDPOINT, params=params, headers=headers, content=pcm
                    )
        except httpx.RequestError as exc:
            raise AudioProcessingError(
                f"Cloud STT service is unreachable: {exc!r}"
            ) from exc

        if response.status_code != 200:
            raise AudioProcessingError(
                f"Cloud STT returned HTTP {response.status_code}: {response.text[:200]}"
            )
        return parse_stt_response(response.text)

    async def process_recording(
        self, wav_path: Path, target_hanzi: str
    ) -> PhoneticComparisonPayload:
        """Transcribes user audio asynchronously and builds a phonetic comparison payload."""
        recognized_hanzi = await self._transcribe(wav_path)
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
