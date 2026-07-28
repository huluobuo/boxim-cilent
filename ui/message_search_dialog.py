#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""聊天记录搜索弹窗（本地搜索当前会话）"""

import logging
from typing import List, Dict

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QFrame
)
from PySide6.QtCore import Qt, Signal

from core.models import Message
from .styles import COLORS, FONTS, RADIUS

logger = logging.getLogger(__name__)


class _ResultRow(QFrame):
    def __init__(self, msg: Dict, keyword: str, parent=None):
        super().__init__(parent)
        self.msg = msg
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"""
            _ResultRow {{
                background-color: {COLORS['bg_elevated']};
                border-radius: {RADIUS['sm']};
            }}
            _ResultRow:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        top = QHBoxLayout()
        sender = QLabel(msg.get("send_nickname") or "未知")
        sender.setStyleSheet(f"color: {COLORS['text']}; font-size: 13px; font-weight: 500;")
        top.addWidget(sender)
        top.addStretch()
        time_str = str(msg.get("send_time") or "")
        time_lbl = QLabel(time_str)
        time_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 11px;")
        top.addWidget(time_lbl)
        layout.addLayout(top)

        preview = Message(msg, is_group=bool(msg.get("is_group"))).preview()
        idx = preview.lower().find(keyword.lower())
        if idx >= 0:
            highlighted = (
                preview[:idx] +
                f"<span style='color: {COLORS['primary']}; font-weight: 600;'>{preview[idx:idx+len(keyword)]}</span>" +
                preview[idx+len(keyword):]
            )
        else:
            highlighted = preview
        content = QLabel(highlighted)
        content.setWordWrap(True)
        content.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(content)


class MessageSearchDialog(QDialog):
    """消息搜索弹窗"""

    jump_to_message = Signal(int)  # msg_id

    def __init__(self, messages: List[Dict], parent=None):
        super().__init__(parent)
        self.messages = messages or []
        self._rows: List[_ResultRow] = []
        self.setWindowTitle("搜索聊天记录")
        self.resize(420, 540)
        self.setStyleSheet(f"background-color: {COLORS['bg']}; font-family: {FONTS['family']};")
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        search_row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("搜索消息内容")
        self.input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 6px 10px;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
            }}
            QLineEdit:focus {{ border-color: {COLORS['primary']}; }}
        """)
        self.input.returnPressed.connect(self._do_search)
        search_row.addWidget(self.input, 1)

        btn = QPushButton("搜索")
        btn.setFixedHeight(34)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                padding: 0 16px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        btn.clicked.connect(self._do_search)
        search_row.addWidget(btn)
        layout.addLayout(search_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("border: none; background-color: transparent;")

        self.list_widget = QFrame()
        self.list_widget.setStyleSheet("background-color: transparent;")
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.list_widget)
        layout.addWidget(self.scroll, 1)

        self.empty_label = QLabel("输入关键词搜索")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px; padding: 32px 0;")
        self.list_layout.addWidget(self.empty_label)

    def _do_search(self):
        keyword = self.input.text().strip()
        for row in self._rows:
            self.list_layout.removeWidget(row)
            row.deleteLater()
        self._rows = []

        if not keyword:
            self.empty_label.setText("输入关键词搜索")
            self.empty_label.setVisible(True)
            return

        matched = []
        for msg in self.messages:
            try:
                preview = Message(msg, is_group=bool(msg.get("is_group"))).preview()
                if keyword.lower() in preview.lower():
                    matched.append(msg)
            except Exception:
                continue

        self.empty_label.setVisible(not matched)
        if not matched:
            self.empty_label.setText("无匹配结果")
            return

        for msg in matched:
            row = _ResultRow(msg, keyword)
            row.mousePressEvent = lambda e, m=msg: self._on_row_click(m)
            self._rows.append(row)
            self.list_layout.addWidget(row)

    def _on_row_click(self, msg: Dict):
        msg_id = msg.get("id")
        if msg_id:
            self.jump_to_message.emit(int(msg_id))
            self.accept()
