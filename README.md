# ZhongRu — Mandarin Chinese (Putonghua) Phonetic & Tone Tutor

**ZhongRu** is a cross-platform mobile application built with Python and Flutter (via Flet) designed to help language learners master Mandarin Chinese (*Putonghua*) pronunciation. By combining acoustic Speech-to-Text (STT) transcription, deterministic Pinyin tone extraction, and large language model (LLM) phonetic reasoning powered by **DeepSeek**, ZhongRu diagnoses both tonal contour errors and segmental (initial/final) mispronunciations.

---

## Key Features

- **Syllable-Level Diagnostics:** Evaluates every character independently, highlighting exact tone discrepancies (1st, 2nd, 3rd, 4th, neutral tone, and tone sandhi rules) alongside initial (*shengmu*) and final (*yunmu*) phoneme accuracy.
- **Actionable Articulation Coaching:** Generates targeted physical advice on tongue placement, retroflex vs. palatal contrast (`zh/ch/sh` vs. `j/q/x` vs. `z/c/s`), and aspiration.
- **Trilingual Interface & Feedback:** Full UI localization and AI diagnostic generation in **Russian**, **English**, and **Simplified Chinese** (`ru`, `en`, `zh`).
- **Adaptive Material 3 UI:** Clean, responsive interface with native Light and Dark themes and non-blocking asynchronous network I/O.
- **Built-in Simulation Mode:** Allows evaluators and reviewers to test the DeepSeek diagnostic pipeline on desktop environments without requiring physical microphone input.

---

## System Architecture

Because standard text-based LLMs cannot directly process raw pitch contours ($F_0$) from audio waveforms, ZhongRu implements a **two-stage phonetic pipeline**:

1. **Acoustic & Phonetic Layer (`CloudAudioProcessor`):**
   Captures raw PCM `.wav` audio from the device microphone, performs Mandarin (`zh-CN`) cloud transcription on a background worker thread, and extracts both tone-marked and tone-numbered Pinyin representations (`pypinyin`) for the target and recognized utterances.
2. **Pedagogical Reasoning Layer (`DeepSeekPronunciationEvaluator`):**
   Dispatches a structured phonetic comparison payload to the DeepSeek API (`deepseek-chat`) operating in strict `json_object` mode (`temperature = 0.2`). The response is validated against strongly-typed **Pydantic** schemas (`PronunciationReport`, `SyllableDiagnostic`) before rendering.

```text
zhongru-app/
├── src/
│   ├── main.py                      # Application entry point & asset resolution
│   ├── assets/locales/              # JSON localization catalogs (ru, en, zh)
│   └── zhongru/
│       ├── core/                    # Configuration, i18n engine, Material 3 themes
│       ├── models/                  # Pydantic data validation schemas
│       ├── services/                # Async STT/Pinyin processor & DeepSeek API client
│       └── ui/                      # AppShell controller & modular views
├── .github/workflows/build-apk.yml  # Automated CI/CD pipeline for Android APK
└── pyproject.toml                   # Project metadata & Android manifest permissions