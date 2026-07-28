#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语音消息录制弹窗（使用 PySide6.QtMultimedia）"""

import logging
import os
import tempfile
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
)
from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtMultimedia import QMediaCaptureSession, QAudioInput, QMediaRecorder

from .styles import COLORS, FONTS, RADIUS

logger = logging.getLogger(__name__)


class VoiceRecorderDialog(QDialog):
    """简单语音录制弹窗"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.audio_path: str = ""
        self.duration_ms: int = 0
        self.setWindowTitle("录制语音")
        self.setFixedSize(300, 200)
        self.setStyleSheet(f"background-color: {COLORS['bg_elevated']}; font-family: {FONTS['family']};")

        self._capture_session = QMediaCaptureSession(self)
        self._audio_input = QAudioInput(self)
        self._recorder = QMediaRecorder(self)
        self._capture_session.setAudioInput(self._audio_input)
        self._capture_session.setRecorder(self._recorder)

        self._recorder.recorderStateChanged.connect(self._on_state_changed)
        self._recorder.durationChanged.connect(self._on_duration_changed)
        self._recorder.errorOccurred.connect(self._on_error)

        self._setup_ui()
        self._update_ui_state(False)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.status_label = QLabel("点击开始录制")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 16px; font-weight: 500;")
        layout.addWidget(self.status_label)

        self.time_label = QLabel("00:00")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 14px;")
        layout.addWidget(self.time_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(16)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.record_btn = QPushButton("● 录制")
        self.record_btn.setFixedSize(80, 36)
        self.record_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.record_btn.setStyleSheet(self._btn_style(COLORS['danger']))
        self.record_btn.clicked.connect(self._on_record)
        btn_row.addWidget(self.record_btn)

        self.stop_btn = QPushButton("■ 停止")
        self.stop_btn.setFixedSize(80, 36)
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setStyleSheet(self._btn_style(COLORS['text_secondary']))
        self.stop_btn.clicked.connect(self._on_stop)
        btn_row.addWidget(self.stop_btn)

        layout.addLayout(btn_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(12)
        action_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.send_btn = QPushButton("发送")
        self.send_btn.setFixedHeight(34)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                padding: 0 20px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        self.send_btn.clicked.connect(self.accept)
        action_row.addWidget(self.send_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.setFixedHeight(34)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 20px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        cancel_btn.clicked.connect(self.reject)
        action_row.addWidget(cancel_btn)

        layout.addLayout(action_row)

    def _btn_style(self, color: str) -> str:
        return f"""
            QPushButton {{
                background-color: {color};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {color}dd; }}
        """

    def _on_record(self):
        try:
            self.audio_path = ""
            fd, path = tempfile.mkstemp(prefix="voice_", suffix=".m4a", dir=tempfile.gettempdir())
            os.close(fd)
            self._recorder.setOutputLocation(QUrl.fromLocalFile(path))
            self._recorder.record()
            self.audio_path = path
            self.duration_ms = 0
            self._update_ui_state(True)
        except Exception as exc:
            logger.error(f"开始录音失败: {exc}")
            self.status_label.setText("录音失败")

    def _on_stop(self):
        try:
            self._recorder.stop()
            self.duration_ms = self._recorder.duration()
            self._update_ui_state(False)
        except Exception as exc:
            logger.error(f"停止录音失败: {exc}")

    def _on_state_changed(self, state):
        recording = state == QMediaRecorder.RecorderState.RecordingState
        self._update_ui_state(recording)

    def _on_duration_changed(self, duration: int):
        self.duration_ms = duration
        seconds = duration // 1000
        self.time_label.setText(f"{seconds // 60:02d}:{seconds % 60:02d}")

    def _on_error(self, error, error_string):
        logger.error(f"录音错误: {error_string}")
        self.status_label.setText(f"录音错误: {error_string}")

    def _update_ui_state(self, recording: bool):
        if recording:
            self.status_label.setText("正在录制...")
            self.record_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
            self.send_btn.setEnabled(False)
        else:
            if self.audio_path and os.path.exists(self.audio_path):
                self.status_label.setText("录制完成")
                self.send_btn.setEnabled(True)
            else:
                self.status_label.setText("点击开始录制")
                self.send_btn.setEnabled(False)
            self.record_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)

    def closeEvent(self, event):
        try:
            if self._recorder.recorderState() == QMediaRecorder.RecorderState.RecordingState:
                self._recorder.stop()
        except Exception:
            pass
        super().closeEvent(event)
