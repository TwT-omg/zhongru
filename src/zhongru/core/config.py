from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class PracticePhrase:
    """Immutable representation of a built-in Mandarin training item."""

    hanzi: str
    pinyin_display: str
    meaning_ru: str
    meaning_en: str


DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"
HTTP_TIMEOUT_SECONDS = 25.0

STORAGE_KEY_API_TOKEN = "zhongru.deepseek_api_key"
STORAGE_KEY_LOCALE = "zhongru.locale"
STORAGE_KEY_THEME = "zhongru.theme_mode"

DEFAULT_PHRASES: Tuple[PracticePhrase, ...] = (
    PracticePhrase(
        hanzi="你好，很高兴认识你",
        pinyin_display="Nǐ hǎo, hěn gāoxìng rènshi nǐ",
        meaning_ru="Привет, очень приятно познакомиться",
        meaning_en="Hello, nice to meet you",
    ),
    PracticePhrase(
        hanzi="我是俄罗斯留学生",
        pinyin_display="Wǒ shì Éluósī liúxuéshēng",
        meaning_ru="Я иностранный студент из России",
        meaning_en="I am an international student from Russia",
    ),
    PracticePhrase(
        hanzi="四是四，十是十",
        pinyin_display="Sì shì sì, shí shì shí",
        meaning_ru="Четыре — это четыре, десять — это десять (тренировка s/sh и тонов)",
        meaning_en="Four is four, ten is ten (s/sh and tone drill)",
    ),
    PracticePhrase(
        hanzi="我想喝一杯冰水",
        pinyin_display="Wǒ xiǎng hē yì bēi bīngshuǐ",
        meaning_ru="Я хочу выпить стакан ледяной воды",
        meaning_en="I would like to drink a glass of ice water",
    ),
)