import os
import tempfile
from pathlib import Path
from typing import Callable, Optional

import flet as ft
import flet_audio_recorder as far

from zhongru.core.config import DEFAULT_PHRASES, PracticePhrase
from zhongru.core.i18n import LocalizationManager
from zhongru.models.feedback import PronunciationReport, SyllableDiagnostic
from zhongru.services.audio_service import (
    AudioProcessingError,
    CloudAudioProcessor,
    PhoneticComparisonPayload,
)
from zhongru.services.deepseek_service import (
    DeepSeekPronunciationEvaluator,
    DeepSeekServiceError,
)


class PracticeView(ft.Container):
    """Primary view for recording Mandarin speech and displaying phonetic diagnostics."""

    def __init__(
        self,
        page: ft.Page,
        i18n: LocalizationManager,
        audio_processor: CloudAudioProcessor,
        evaluator: DeepSeekPronunciationEvaluator,
        on_notify: Callable[[str], None],
    ) -> None:
        super().__init__(expand=True, padding=16)
        self._page = page
        self._i18n = i18n
        self._audio_processor = audio_processor
        self._evaluator = evaluator
        self._on_notify = on_notify

        self._is_recording = False
        self._current_phrase: PracticePhrase = DEFAULT_PHRASES[0]
        # На Android нативный рекордер должен писать в папку приложения,
        # путь к ней Flet передаёт через переменную окружения.
        storage_dir = os.environ.get("FLET_APP_STORAGE_TEMP") or tempfile.gettempdir()
        self._wav_path = Path(storage_dir) / "zhongru_recording.wav"

        self._recorder = far.AudioRecorder()
        self._attach_recorder()

        self._build_controls()

    def _attach_recorder(self) -> None:
        """Registers the audio recorder service across Flet runtime versions."""
        if hasattr(self._page, "services"):
            if self._recorder not in self._page.services:
                self._page.services.append(self._recorder)
        elif hasattr(self._page, "overlay"):
            if self._recorder not in self._page.overlay:
                self._page.overlay.append(self._recorder)

    def _build_controls(self) -> None:
        self._phrase_input = ft.TextField(
            label=self._i18n.t("target_phrase_label"),
            value=self._current_phrase.hanzi,
            text_size=22,
            border_radius=12,
            on_change=self._handle_custom_phrase_change,
        )

        self._pinyin_subtitle = ft.Text(
            value=self._current_phrase.pinyin_display,
            size=16,
            italic=True,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )

        self._meaning_subtitle = ft.Text(
            value=self._get_phrase_meaning(self._current_phrase),
            size=14,
            color=ft.Colors.OUTLINE,
        )

        self._preset_row = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=8,
            controls=[
                ft.OutlinedButton(
                    content=ft.Text(phrase.hanzi, size=14),
                    on_click=lambda e, p=phrase: self._select_preset(p),
                )
                for phrase in DEFAULT_PHRASES
            ],
        )

        self._record_btn = ft.FilledButton(
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.MIC_ROUNDED),
                    ft.Text(self._i18n.t("btn_record_start"), size=16, weight=ft.FontWeight.W_600),
                ],
            ),
            height=54,
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=14),
            ),
            on_click=self._toggle_recording,
        )

        self._demo_btn = ft.TextButton(
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=6,
                controls=[
                    ft.Icon(ft.Icons.SCIENCE_OUTLINED, size=18),
                    ft.Text("Demo Check (No Mic)", size=13),
                ],
            ),
            on_click=self._run_demo_diagnostic,
        )

        self._status_row = ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            visible=False,
            controls=[
                ft.ProgressRing(width=20, height=20, stroke_width=2.5),
                ft.Text(self._i18n.t("status_analyzing"), size=14),
            ],
        )

        self._results_column = ft.Column(spacing=12, visible=False)

        self.content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.ADAPTIVE,
            spacing=16,
            controls=[
                ft.Card(
                    elevation=2,
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=8,
                            controls=[
                                self._phrase_input,
                                self._pinyin_subtitle,
                                self._meaning_subtitle,
                                ft.Divider(height=12),
                                self._preset_row,
                            ],
                        ),
                    ),
                ),
                ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    spacing=4,
                    controls=[
                        self._record_btn,
                        self._demo_btn,
                        self._status_row,
                    ],
                ),
                self._results_column,
            ],
        )

    def _get_phrase_meaning(self, phrase: PracticePhrase) -> str:
        return phrase.meaning_ru if self._i18n.locale == "ru" else phrase.meaning_en

    def _select_preset(self, phrase: PracticePhrase) -> None:
        self._current_phrase = phrase
        self._phrase_input.value = phrase.hanzi
        self._pinyin_subtitle.value = phrase.pinyin_display
        self._meaning_subtitle.value = self._get_phrase_meaning(phrase)
        self._page.update()

    def _handle_custom_phrase_change(self, e: ft.ControlEvent) -> None:
        raw_text = (self._phrase_input.value or "").strip()
        self._pinyin_subtitle.value = self._audio_processor.extract_pinyin_marked(raw_text)
        self._meaning_subtitle.value = ""
        self._page.update()

    def _update_record_button_ui(self) -> None:
        icon = ft.Icons.STOP_CIRCLE_ROUNDED if self._is_recording else ft.Icons.MIC_ROUNDED
        label_key = "btn_record_stop" if self._is_recording else "btn_record_start"
        bgcolor = ft.Colors.ERROR if self._is_recording else None

        self._record_btn.content = ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=8,
            controls=[
                ft.Icon(icon),
                ft.Text(self._i18n.t(label_key), size=16, weight=ft.FontWeight.W_600),
            ],
        )
        self._record_btn.style = ft.ButtonStyle(
            bgcolor=bgcolor,
            shape=ft.RoundedRectangleBorder(radius=14),
        )

    async def _start_native_recording(self) -> None:
        if not await self._recorder.has_permission():
            raise RuntimeError("Microphone permission was not granted.")
        self._wav_path.parent.mkdir(parents=True, exist_ok=True)
        started = await self._recorder.start_recording(
            output_path=str(self._wav_path),
            configuration=far.AudioRecorderConfiguration(
                encoder=far.AudioEncoder.WAV,
                channels=1,
                sample_rate=16000,
            ),
        )
        if not started:
            raise RuntimeError("Recorder failed to start.")

    async def _stop_native_recording(self) -> Optional[str]:
        return await self._recorder.stop_recording()

    async def _toggle_recording(self, e: ft.ControlEvent) -> None:
        target_text = (self._phrase_input.value or "").strip()
        if not target_text:
            return

        if not self._is_recording:
            try:
                await self._start_native_recording()
                self._is_recording = True
                self._update_record_button_ui()
                self._page.update()
            except Exception as exc:
                self._on_notify(f"Microphone error: {exc}")
        else:
            self._is_recording = False
            self._update_record_button_ui()
            self._set_loading(True)

            try:
                output = await self._stop_native_recording()
                recorded_file = Path(output) if output else self._wav_path
                payload = await self._audio_processor.process_recording(
                    wav_path=recorded_file,
                    target_hanzi=target_text,
                )
                await self._evaluate_payload(payload)
            except (AudioProcessingError, DeepSeekServiceError) as exc:
                self._on_notify(str(exc))
            except Exception as exc:
                self._on_notify(f"Unexpected error: {exc}")
            finally:
                self._set_loading(False)

    async def _run_demo_diagnostic(self, e: ft.ControlEvent) -> None:
        """Simulates a typical phonetic mistake on the active phrase to test DeepSeek."""
        target_text = (self._phrase_input.value or "").strip()
        if not target_text:
            return

        simulated_spoken = target_text
        if len(target_text) >= 2:
            simulated_spoken = "西" + target_text[1:]

        self._set_loading(True)
        try:
            payload = self._audio_processor.build_payload(
                target_hanzi=target_text,
                recognized_hanzi=simulated_spoken,
            )
            await self._evaluate_payload(payload)
        except DeepSeekServiceError as exc:
            self._on_notify(str(exc))
        finally:
            self._set_loading(False)

    async def _evaluate_payload(self, payload: PhoneticComparisonPayload) -> None:
        report = await self._evaluator.evaluate(
            payload=payload,
            ui_locale=self._i18n.locale,
        )
        self._render_report(report, payload)

    def _set_loading(self, is_loading: bool) -> None:
        self._record_btn.disabled = is_loading
        self._demo_btn.disabled = is_loading
        self._status_row.visible = is_loading
        self._page.update()

    @staticmethod
    def _build_syllable_chip(item: SyllableDiagnostic) -> ft.Container:
        if item.is_tone_correct and item.is_phoneme_correct:
            border_color = ft.Colors.GREEN_600
        elif item.is_phoneme_correct and not item.is_tone_correct:
            border_color = ft.Colors.AMBER_700
        else:
            border_color = ft.Colors.RED_600

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            border=ft.Border.all(2, border_color),
            border_radius=10,
            tooltip=item.error_explanation or None,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=2,
                controls=[
                    ft.Text(item.hanzi, size=22, weight=ft.FontWeight.BOLD),
                    ft.Text(item.expected_pinyin, size=13, weight=ft.FontWeight.W_500),
                    ft.Text(
                        item.detected_pinyin or "—",
                        size=11,
                        color=border_color,
                    ),
                ],
            ),
        )

    def _render_report(
        self, report: PronunciationReport, payload: PhoneticComparisonPayload
    ) -> None:
        score_color = (
            ft.Colors.GREEN_600
            if report.overall_score >= 80
            else ft.Colors.AMBER_700
            if report.overall_score >= 50
            else ft.Colors.RED_600
        )

        syllable_cards = [self._build_syllable_chip(s) for s in report.syllables]

        self._results_column.controls = [
            ft.Card(
                content=ft.Container(
                    padding=16,
                    content=ft.Column(
                        spacing=12,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        self._i18n.t("score_label"),
                                        size=18,
                                        weight=ft.FontWeight.W_600,
                                    ),
                                    ft.Container(
                                        padding=ft.Padding.symmetric(horizontal=14, vertical=6),
                                        bgcolor=score_color,
                                        border_radius=20,
                                        content=ft.Text(
                                            f"{report.overall_score} / 100",
                                            color=ft.Colors.WHITE,
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                    ),
                                ],
                            ),
                            ft.Text(
                                f"STT: {payload.recognized_hanzi} ({payload.recognized_pinyin_marked})",
                                size=13,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Row(
                                wrap=True,
                                spacing=8,
                                run_spacing=8,
                                controls=syllable_cards,
                            ),
                        ],
                    ),
                ),
            ),
            self._build_feedback_section(
                icon=ft.Icons.GRAPHIC_EQ_ROUNDED,
                title=self._i18n.t("tone_feedback"),
                body=report.tone_summary,
            ),
            self._build_feedback_section(
                icon=ft.Icons.RECORD_VOICE_OVER_ROUNDED,
                title=self._i18n.t("phoneme_feedback"),
                body=report.phoneme_summary,
            ),
            self._build_feedback_section(
                icon=ft.Icons.TIPS_AND_UPDATES_OUTLINED,
                title=self._i18n.t("articulation_tip"),
                body=report.articulation_advice,
            ),
        ]
        self._results_column.visible = True
        self._page.update()

    @staticmethod
    def _build_feedback_section(icon: ft.Icons, title: str, body: str) -> ft.Card:
        return ft.Card(
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.Icon(icon, size=20, color=ft.Colors.PRIMARY),
                                ft.Text(title, size=16, weight=ft.FontWeight.W_600),
                            ],
                        ),
                        ft.Text(body, size=14),
                    ],
                ),
            )
        )

    def refresh_translations(self) -> None:
        """Updates all static labels when the user switches the interface language."""
        self._phrase_input.label = self._i18n.t("target_phrase_label")
        self._meaning_subtitle.value = self._get_phrase_meaning(self._current_phrase)
        self._status_row.controls[1].value = self._i18n.t("status_analyzing")
        self._update_record_button_ui()
