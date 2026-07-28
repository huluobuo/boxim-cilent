#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""表情选择面板（参考 box-im-master 的 Emotion.vue）

使用纯文本 [xx] 标记，与 master 的 emotion.js 协议一致：
发送方将 [微笑] 等表情文本嵌入消息，接收方在渲染时
将 [xx] 替换为 emoji 图片（这里用首字符占位）。
"""

import logging
from PySide6.QtWidgets import (
    QWidget, QGridLayout, QPushButton, QVBoxLayout, QHBoxLayout, QLabel, QFrame
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from core.enums import EMO_TEXT_LIST
from .styles import COLORS, FONTS, RADIUS

logger = logging.getLogger(__name__)


class EmotionPanel(QWidget):
    """表情面板"""

    emoji_selected = Signal(str)  # [xx]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._build()

    def _build(self):
        self.setFixedSize(440, 260)
        self.setStyleSheet(f"""
            background-color: {COLORS['bg']};
            border: 1px solid {COLORS['border']};
            border-radius: {RADIUS['md']};
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(6)

        # 标题
        title = QLabel("表情")
        title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px; padding: 4px;")
        outer.addWidget(title)

        # 网格
        grid = QWidget()
        layout = QGridLayout(grid)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        cols = 10
        for i, name in enumerate(EMO_TEXT_LIST):
            btn = QPushButton(name)
            btn.setFixedSize(36, 36)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent;
                    color: {COLORS['text']};
                    border: 1px solid transparent;
                    border-radius: {RADIUS['xs']};
                    font-size: 12px;
                }}
                QPushButton:hover {{
                    background-color: {COLORS['primary_light']};
                    border-color: {COLORS['primary']};
                }}
            """)
            btn.clicked.connect(lambda _, n=name: self._on_pick(n))
            layout.addWidget(btn, i // cols, i % cols)
        outer.addWidget(grid, 1)

    def _on_pick(self, name: str):
        """发送 [name] 格式的文本（与 master emotion.js 一致）"""
        if name == "OK":
            self.emoji_selected.emit("[OK]")
        else:
            self.emoji_selected.emit(f"[{name}]")
        self.hide()

    def mousePressEvent(self, event):
        # 点击面板外不处理（实际关闭由 chat_widget 控制）
        super().mousePressEvent(event)
