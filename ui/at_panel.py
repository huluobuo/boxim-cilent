#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""@ 提及选择面板（参考 box-im-master 的 ChatAtBox.vue）"""

import logging
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QScrollArea
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent

from .styles import COLORS, FONTS, RADIUS

logger = logging.getLogger(__name__)


class _MemberRow(QFrame):
    """成员行"""
    def __init__(self, member: dict, parent=None):
        super().__init__(parent)
        self.member = member
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        # 头像
        name = member.get("remarkNickName") or member.get("showNickName") or "?"
        avatar = QLabel((name or "?")[:1].upper())
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(f"""
            background-color: {COLORS['primary_soft']};
            color: {COLORS['primary_hover']};
            border-radius: 14px;
            font-size: 12px;
            font-weight: 600;
        """)
        layout.addWidget(avatar)

        info = QVBoxLayout()
        info.setSpacing(0)
        info.setContentsMargins(0, 0, 0, 0)
        n = QLabel(name)
        n.setStyleSheet(f"color: {COLORS['text']}; font-size: 13px;")
        info.addWidget(n)
        if member.get("userId", 0) == -1:
            sub = QLabel("全体")
        else:
            sub = QLabel(f"ID: {member.get('userId', '')}")
        sub.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 11px;")
        info.addWidget(sub)
        layout.addLayout(info, 1)

    def set_active(self, active: bool):
        if active:
            self.setStyleSheet(f"_MemberRow {{ background-color: {COLORS['primary_light']}; }}")
        else:
            self.setStyleSheet("background-color: transparent;")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            # 通过父级 QApplication 处理选择
            top = self.window() if hasattr(self, "window") else self.parent()
            if hasattr(self.parent(), "member_selected"):
                self.parent().member_selected.emit(self.member)


class AtPanel(QWidget):
    """@ 选择浮层"""

    member_selected = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list = []
        self._rows: list = []
        self._active_idx: int = 0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._build()

    def _build(self):
        self.setStyleSheet(f"""
            background-color: {COLORS['bg']};
            border: 1px solid {COLORS['border']};
            border-radius: {RADIUS['md']};
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("border: none; background-color: transparent;")
        outer.addWidget(self.scroll)

    def set_members(self, members: list):
        self._items = members or []
        widget = QWidget()
        widget.setStyleSheet("background-color: transparent;")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._rows = []
        for m in self._items:
            row = _MemberRow(m, self)
            row.mousePressEvent = self._make_handler(m)
            self._rows.append(row)
            layout.addWidget(row)
        layout.addStretch()
        self.scroll.setWidget(widget)
        self._active_idx = 0
        self._refresh_active()

    def _make_handler(self, member: dict):
        def handler(event):
            if event.button() == Qt.MouseButton.LeftButton:
                self.member_selected.emit(member)
        return handler

    def _refresh_active(self):
        for i, r in enumerate(self._rows):
            r.set_active(i == self._active_idx)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Down:
            if self._active_idx < len(self._rows) - 1:
                self._active_idx += 1
                self._refresh_active()
        elif event.key() == Qt.Key.Key_Up:
            if self._active_idx > 0:
                self._active_idx -= 1
                self._refresh_active()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if 0 <= self._active_idx < len(self._rows):
                self.member_selected.emit(self._rows[self._active_idx].member)
        else:
            super().keyPressEvent(event)
