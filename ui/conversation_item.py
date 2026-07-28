#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会话列表项（参考 box-im-master ChatItem.vue）"""

import os
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QFrame, QMenu
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap, QPainter, QFontMetrics, QFont
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS, avatar_color


class AvatarLabel(QLabel):
    """圆形头像，支持本地/网络图片或首字母占位"""

    _nam: QNetworkAccessManager = None

    def __init__(self, name: str, url: str = "", size: int = 44, parent=None):
        super().__init__(parent)
        self._name = name or "?"
        self._url = url or ""
        self._size = size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background-color: transparent;")
        self._draw_placeholder()
        if self._url:
            self._load_url(self._url)

    @classmethod
    def _nam_instance(cls):
        if cls._nam is None:
            cls._nam = QNetworkAccessManager()
        return cls._nam

    def _draw_placeholder(self):
        bg, fg = avatar_color(self._name)
        first = (self._name[0] if self._name else "?").upper()
        px = QPixmap(self._size, self._size)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(COLORS.get(bg, bg))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(0, 0, self._size, self._size)
        p.setPen(fg)
        font = self.font()
        font.setPixelSize(int(self._size * 0.45))
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        rect = p.boundingRect(px.rect(), Qt.AlignmentFlag.AlignCenter, first)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, first)
        p.end()
        self.setPixmap(px)

    def set_name(self, name: str):
        """更新占位头像显示的名称"""
        self._name = name or "?"
        self._draw_placeholder()

    def _load_url(self, url: str):
        if url.startswith("http://") or url.startswith("https://"):
            req = QNetworkRequest(url)
            reply = self._nam_instance().get(req)
            reply.finished.connect(lambda: self._on_reply(reply))
        elif os.path.exists(url):
            self._set_local_image(url)

    def _set_local_image(self, path: str):
        px = QPixmap(path)
        if px.isNull():
            return
        px = px.scaled(self._size, self._size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        target = QPixmap(self._size, self._size)
        target.fill(Qt.GlobalColor.transparent)
        p = QPainter(target)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.GlobalColor.white)
        p.drawEllipse(0, 0, self._size, self._size)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.drawPixmap((self._size - px.width()) // 2, (self._size - px.height()) // 2, px)
        p.end()
        self.setPixmap(target)

    def _on_reply(self, reply):
        try:
            if not isValid(self):
                reply.deleteLater()
                return
            if reply.error() == reply.NetworkError.NoError:
                data = reply.readAll()
                px = QPixmap()
                px.loadFromData(data)
                if not px.isNull():
                    self._set_local_image_from_pixmap(px)
        finally:
            reply.deleteLater()

    def _set_local_image_from_pixmap(self, px: QPixmap):
        px = px.scaled(self._size, self._size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        target = QPixmap(self._size, self._size)
        target.fill(Qt.GlobalColor.transparent)
        p = QPainter(target)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.GlobalColor.white)
        p.drawEllipse(0, 0, self._size, self._size)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.drawPixmap((self._size - px.width()) // 2, (self._size - px.height()) // 2, px)
        p.end()
        self.setPixmap(target)


class ConversationItem(QWidget):
    """会话列表项"""

    clicked = Signal(int, str, bool)
    top_toggled = Signal(int, str, bool, bool)  # chat_id, name, is_group, is_top
    dnd_toggled = Signal(int, str, bool, bool)  # chat_id, name, is_group, is_dnd

    def __init__(self, chat_id: int, chat_name: str, is_group: bool,
                 avatar_text: str = "", avatar_url: str = "",
                 last_message: str = "", last_time: str = "",
                 unread_count: int = 0, is_top: bool = False,
                 is_dnd: bool = False, parent=None):
        super().__init__(parent)
        self.chat_id = chat_id
        self.chat_name = chat_name
        self.is_group = is_group
        self._selected = False
        self._unread = unread_count
        self._is_top = is_top
        self._is_dnd = is_dnd
        self._last_time_ms = 0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(64)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self._build(avatar_text, avatar_url, last_message, last_time)
        self._update_style()

    def _build(self, avatar_text: str, avatar_url: str, last_message: str, last_time: str):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        # 头像
        self.avatar = AvatarLabel(avatar_text or self.chat_name, avatar_url, size=44)
        layout.addWidget(self.avatar)

        # 右侧信息
        right = QVBoxLayout()
        right.setSpacing(4)
        right.setContentsMargins(0, 0, 0, 0)

        # 第一行：名字 + 时间
        row1 = QHBoxLayout()
        row1.setSpacing(6)

        self.name_label = QLabel(self.chat_name)
        self.name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']}; font-weight: 500;")
        self.name_label.setFont(self.font())

        # 群聊标识
        self.group_label = QLabel("群")
        self.group_label.setStyleSheet(f"""
            color: {COLORS['primary']};
            background-color: {COLORS['bg_input']};
            border: 1px solid {COLORS['primary']};
            border-radius: {RADIUS['xs']};
            font-size: {FONTS['tiny']};
            padding: 0 4px;
        """)
        self.group_label.setVisible(self.is_group)

        # 置顶标识
        self.top_label = QLabel("置顶")
        self.top_label.setStyleSheet(f"""
            color: {COLORS['warning']};
            background-color: {COLORS['bg_input']};
            border: 1px solid {COLORS['warning']};
            border-radius: {RADIUS['xs']};
            font-size: {FONTS['tiny']};
            padding: 0 4px;
        """)
        self.top_label.setVisible(self._is_top)

        self.time_label = QLabel(self._format_time(last_time))
        self.time_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_row.addWidget(self.name_label)
        name_row.addWidget(self.group_label)
        name_row.addWidget(self.top_label)
        name_row.addStretch(1)

        row1.addLayout(name_row, 1)
        row1.addWidget(self.time_label)
        right.addLayout(row1)

        # 第二行：最后消息 + 未读/免打扰
        row2 = QHBoxLayout()
        row2.setSpacing(6)

        self.last_label = QLabel("")
        self.last_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        self.last_label.setMaximumWidth(180)
        self.last_label.setText(self._elide_text(last_message or ""))

        self.badge = QLabel("0")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setMinimumSize(18, 18)
        self.badge.setStyleSheet(f"""
            background-color: {COLORS['unread']};
            color: #FFFFFF;
            border-radius: 9px;
            font-size: {FONTS['tiny']};
            font-weight: 600;
            padding: 0 5px;
        """)
        self.badge.hide()

        self.dnd_label = QLabel("静音")
        self.dnd_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        self.dnd_label.hide()

        row2.addWidget(self.last_label, 1)
        row2.addWidget(self.dnd_label)
        row2.addWidget(self.badge)
        right.addLayout(row2)

        layout.addLayout(right, 1)

        self.set_unread_count(self._unread)
        self.set_dnd(self._is_dnd)

    def _parse_time_ms(self, t) -> int:
        if not t:
            return 0
        try:
            ts = int(t)
            if ts > 1_000_000_000_000:
                ts = ts // 1000
            return ts * 1000
        except Exception:
            return 0

    def _format_time(self, t) -> str:
        if not t:
            return ""
        try:
            ts = int(t)
            if ts > 1_000_000_000_000:
                ts = ts // 1000
            from datetime import datetime, timedelta
            dt = datetime.fromtimestamp(ts)
            now = datetime.now()
            delta = now - dt
            if delta.total_seconds() < 60:
                return "刚刚"
            if delta.total_seconds() < 3600:
                return f"{int(delta.total_seconds() // 60)}分钟前"
            if dt.date() == now.date():
                return dt.strftime("%H:%M")
            if dt.date() == (now.date() - timedelta(days=1)):
                return "昨天"
            if dt.year == now.year:
                return dt.strftime("%m-%d")
            return dt.strftime("%Y-%m-%d")
        except Exception:
            return str(t)

    def set_selected(self, selected: bool):
        self._selected = selected
        self._update_style()

    def set_last_message(self, text: str, t):
        self.last_label.setText(self._elide_text(text or ""))
        self.time_label.setText(self._format_time(t))
        self._last_time_ms = self._parse_time_ms(t)

    def set_unread_count(self, count: int):
        self._unread = count
        if count > 0:
            text = str(count) if count < 100 else "99+"
            self.badge.setText(text)
            self.badge.show()
        else:
            self.badge.hide()

    def set_dnd(self, dnd: bool):
        self._is_dnd = dnd
        self.dnd_label.setVisible(dnd)

    def set_top(self, top: bool):
        self._is_top = top
        self.top_label.setVisible(top)
        self._update_style()

    def set_chat_name(self, name: str):
        self.chat_name = name
        self.name_label.setText(name)

    def avatar_url(self) -> str:
        """返回当前头像 URL（网络或本地）"""
        return getattr(self.avatar, "_url", "")

    def _elide_text(self, text: str) -> str:
        fm = QFontMetrics(self.last_label.font())
        return fm.elidedText(text, Qt.TextElideMode.ElideRight, 180)

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {COLORS['bg_elevated']};
                color: {COLORS['text']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 4px;
            }}
            QMenu::item {{
                padding: 6px 16px;
                border-radius: {RADIUS['xs']};
            }}
            QMenu::item:selected {{
                background-color: {COLORS['bg_hover']};
            }}
        """)
        top_action = menu.addAction("取消置顶" if self._is_top else "置顶")
        dnd_action = menu.addAction("取消免打扰" if self._is_dnd else "免打扰")
        action = menu.exec(self.mapToGlobal(pos))
        if action == top_action:
            new_top = not self._is_top
            self.top_toggled.emit(self.chat_id, self.chat_name, self.is_group, new_top)
        elif action == dnd_action:
            new_dnd = not self._is_dnd
            self.dnd_toggled.emit(self.chat_id, self.chat_name, self.is_group, new_dnd)

    def _update_style(self):
        radius = RADIUS['md']
        if self._selected:
            bg = COLORS['bg_selected']
        elif self._is_top:
            bg = COLORS['bg_hover']
        else:
            bg = "transparent"
        self.setStyleSheet(f"""
            ConversationItem {{
                background-color: {bg};
                border-radius: {radius};
            }}
            ConversationItem:hover {{
                background-color: {COLORS['bg_hover'] if not self._selected else COLORS['bg_selected']};
            }}
        """)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.chat_id, self.chat_name, self.is_group)
        super().mousePressEvent(event)
