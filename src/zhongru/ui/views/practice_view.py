import array
import asyncio
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Callable, List, Optional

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

BAR_COUNT = 28
BAR_MIN_HEIGHT = 6
BAR_MAX_HEIGHT = 52
TICK_SECONDS = 0.1
MAX_RECORD_SECONDS = 30
WAV_HEADER_BYTES = 44

TEXTS = {
    "ru": {
        "listening": "Слушаю…",
        "no_phrase": "Введите фразу, которую хотите произнести.",
        "no_permission": "Нет доступа к микрофону. Разрешите его в настройках приложения.",
        "start_failed": "Не удалось начать запись",
        "stop_failed": "Не удалось остановить запись",
        "error": "Ошибка",
    },
    "en": {
        "listening": "Listening…",
        "no_phrase": "Enter the phrase you want to pronounce.",
        "no_permission": "No microphone access. Allow it in the app settings.",
        "start_failed": "Could not start recording",
        "stop_failed": "Could not stop recording",
        "error": "Error",
    },
    "zh": {
        "listening": "正在聆听…",
        "no_phrase": "请输入要朗读的句子。",
        "no_permission": "没有麦克风权限，请在应用设置中允许。",
        "start_failed": "无法开始录音",
        "stop_failed": "无法停止录音",
        "error": "错误",
    },
}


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
        self._busy = False
        self._ticker: Optional[asyncio.Task] = None
        self._record_started_at = 0.0
        self._last_wav_size = 0
        self._levels: List[float] = [0.0] * BAR_COUNT
        self._current_phrase: PracticePhrase = DEFAULT_PHRASES[0]

        # На Android нативный рекордер должен писать в папку приложения,
        # путь к ней Flet передаёт через переменную окружения.
        storage_dir = os.environ.get("FLET_APP_STORAGE_TEMP") or tempfile.gettempdir()
        self._wav_path = Path(storage_dir) / "zhongru_recording.wav"

        self._recorder = far.AudioRecorder()
        self._attach_recorder()

        self._build_controls()

    def _tr(self, key: str) -> str:
        return TEXTS.get(self._i18n.locale, TEXTS["en"])[key]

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

        # --- Индикатор записи: мигающая точка, таймер и «волны» по уровню звука ---
        self._rec_dot = ft.Container(
            width=14,
            height=14,
            border_radius=7,
            bgcolor=ft.Colors.RED_500,
            opacity=1.0,
            animate_opacity=ft.Animation(450, ft.AnimationCurve.EASE_IN_OUT),
        )
        self._rec_label = ft.Text(
            self._tr("listening"), size=15, weight=ft.FontWeight.W_600
        )
        self._rec_timer = ft.Text("0:00", size=15, color=ft.Colors.ON_SURFACE_VARIANT)
        self._bars = [
            ft.Container(
                width=5,
                height=BAR_MIN_HEIGHT,
                border_radius=3,
                bgcolor=ft.Colors.PRIMARY,
                animate=ft.Animation(100, ft.AnimationCurve.EASE_OUT),
            )
            for _ in range(BAR_COUNT)
        ]
        self._viz_panel = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            content=ft.Column(
                spacing=8,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=8,
                        controls=[self._rec_dot, self._rec_label, self._rec_timer],
                    ),
                    ft.Container(
                        height=BAR_MAX_HEIGHT,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.CENTER,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=3,
                            controls=self._bars,
                        ),
                    ),
                ],
            ),
        )

        self._error_text = ft.Text(
            "", color=ft.Colors.ERROR, size=13, selectable=True, visible=False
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
                    spacing=10,
                    controls=[
                        self._viz_panel,
                        self._record_btn,
                        self._error_text,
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

    # ------------------------------------------------------------------ UI state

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

    def _show_error(self, message: str) -> None:
        """Shows an error right inside the screen (a snackbar alone can be missed)."""
        self._error_text.value = f"{self._tr('error')}: {message}"
        self._error_text.visible = True
        self._page.update()
        try:
            self._on_notify(message)
        except Exception:
            pass

    def _clear_error(self) -> None:
        self._error_text.value = ""
        self._error_text.visible = False

    def _set_loading(self, is_loading: bool) -> None:
        self._record_btn.disabled = is_loading
        self._status_row.visible = is_loading
        self._page.update()

    # ----------------------------------------------------------- level visualizer

    def _read_level(self) -> Optional[float]:
        """Returns the current loudness (0..1) from the tail of the growing WAV file.

        Returns None when the file is not growing (the level is unknown).
        """
        try:
            size = self._wav_path.stat().st_size
            if size <= WAV_HEADER_BYTES or size == self._last_wav_size:
                return None
            self._last_wav_size = size
            count = min(3200, size - WAV_HEADER_BYTES)
            count -= count % 2
            with self._wav_path.open("rb") as file:
                file.seek(size - count)
                data = file.read(count)
            samples = array.array("h")
            samples.frombytes(data[: len(data) - len(data) % 2])
            if not samples:
                return None
            rms = math.sqrt(sum(x * x for x in samples) / len(samples)) / 32768.0
            return min(1.0, (rms * 10.0) ** 0.7)
        except Exception:
            return None

    def _render_bars(self) -> None:
        for bar, level in zip(self._bars, self._levels):
            bar.height = BAR_MIN_HEIGHT + level * (BAR_MAX_HEIGHT - BAR_MIN_HEIGHT)

    async def _ticker_loop(self) -> None:
        """Updates the timer, blinking dot and level bars while recording."""
        tick = 0
        try:
            while self._is_recording:
                tick += 1
                elapsed = time.monotonic() - self._record_started_at

                level = self._read_level()
                if level is None:
                    # Уровень неизвестен: спокойная «дышащая» волна показывает, что запись идёт.
                    level = 0.12 + 0.06 * math.sin(tick / 3.0)
                self._levels = self._levels[1:] + [level]
                self._render_bars()

                self._rec_dot.opacity = 1.0 if (tick // 5) % 2 == 0 else 0.25
                self._rec_timer.value = f"{int(elapsed) // 60}:{int(elapsed) % 60:02d}"
                self._page.update(self._viz_panel)

                if elapsed >= MAX_RECORD_SECONDS:
                    await self._toggle_recording(None)
                    return
                await asyncio.sleep(TICK_SECONDS)
        except asyncio.CancelledError:
            pass

    def _show_viz(self, visible: bool) -> None:
        self._viz_panel.visible = visible
        if visible:
            self._levels = [0.0] * BAR_COUNT
            self._render_bars()
            self._rec_dot.opacity = 1.0
            self._rec_timer.value = "0:00"

    def _stop_ticker(self) -> None:
        if self._ticker is not None and self._ticker is not asyncio.current_task():
            self._ticker.cancel()
        self._ticker = None

    # ------------------------------------------------------------ recording logic

    async def _recorder_is_recording(self) -> Optional[bool]:
        """Asks the native recorder whether it is recording; None if it can't tell."""
        try:
            return bool(await asyncio.wait_for(self._recorder.is_recording(), 5))
        except Exception:
            return None

    async def _begin_recording(self) -> None:
        self._clear_error()

        try:
            granted = await asyncio.wait_for(self._recorder.has_permission(), 90)
        except Exception as exc:
            self._show_error(f"{self._tr('no_permission')} ({exc!r})")
            return
        if not granted:
            self._show_error(self._tr("no_permission"))
            return

        try:
            self._wav_path.parent.mkdir(parents=True, exist_ok=True)
            self._wav_path.unlink(missing_ok=True)
        except Exception:
            pass
        self._last_wav_size = 0

        start_error: Optional[Exception] = None
        try:
            await asyncio.wait_for(
                self._recorder.start_recording(
                    output_path=str(self._wav_path),
                    configuration=far.AudioRecorderConfiguration(
                        encoder=far.AudioEncoder.WAV,
                        channels=1,
                        sample_rate=16000,
                    ),
                ),
                20,
            )
        except Exception as exc:
            start_error = exc

        # Верим самому рекордеру: он мог начать запись, даже если вызов вернул странный ответ.
        actually_recording = await self._recorder_is_recording()
        if actually_recording is None:
            actually_recording = start_error is None
        if not actually_recording:
            detail = f": {start_error!r}" if start_error else ""
            self._show_error(f"{self._tr('start_failed')}{detail}")
            return

        self._is_recording = True
        self._record_started_at = time.monotonic()
        self._update_record_button_ui()
        self._show_viz(True)
        self._page.update()
        self._ticker = asyncio.create_task(self._ticker_loop())

    async def _finish_recording(self, target_text: str) -> None:
        self._is_recording = False
        self._stop_ticker()
        self._show_viz(False)
        self._update_record_button_ui()
        self._set_loading(True)

        try:
            try:
                output = await asyncio.wait_for(self._recorder.stop_recording(), 20)
            except Exception as exc:
                try:
                    await self._recorder.cancel_recording()
                except Exception:
                    pass
                self._show_error(f"{self._tr('stop_failed')}: {exc!r}")
                return

            recorded_file = Path(output) if output else self._wav_path
            payload = await self._audio_processor.process_recording(
                wav_path=recorded_file,
                target_hanzi=target_text,
            )
            await self._evaluate_payload(payload)
        except (AudioProcessingError, DeepSeekServiceError) as exc:
            self._show_error(str(exc))
        except Exception as exc:
            self._show_error(f"Unexpected error: {exc!r}")
        finally:
            self._set_loading(False)

    async def _toggle_recording(self, e: Optional[ft.ControlEvent]) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            # Сверяем своё состояние с реальным, чтобы кнопка «Стоп» всегда работала.
            real_state = await self._recorder_is_recording()
            if real_state is not None and real_state != self._is_recording:
                self._is_recording = real_state
                self._update_record_button_ui()
                self._show_viz(real_state)
                if real_state and (self._ticker is None or self._ticker.done()):
                    self._record_started_at = time.monotonic()
                    self._ticker = asyncio.create_task(self._ticker_loop())

            target_text = (self._phrase_input.value or "").strip()
            if self._is_recording:
                await self._finish_recording(target_text)
            else:
                if not target_text:
                    self._show_error(self._tr("no_phrase"))
                    return
                await self._begin_recording()
        finally:
            self._busy = False

    async def _evaluate_payload(self, payload: PhoneticComparisonPayload) -> None:
        report = await self._evaluator.evaluate(
            payload=payload,
            ui_locale=self._i18n.locale,
        )
        self._render_report(report, payload)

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
        self._rec_label.value = self._tr("listening")
        self._update_record_button_ui()
