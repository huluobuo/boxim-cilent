#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""群聊消息已读回执详情弹窗"""

import logging
from typing import Dict, List, Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QTabWidget, QWidget, QPushButton
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS, avatar_color
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _AvatarLabel(QLabel):
    def __init__(self, name: str, url: str = "", size: int = 32, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bg, fg = avatar_color(name)
        first = (name[0] if name else "?").upper()
        self.setStyleSheet(
            f"background-color: {COLORS.get(bg, bg)}; color: {fg}; "
            f"border-radius: {size // 2}px; font-weight: 600; font-size: {size // 2}px;"
        )
        self.setText(first)


class GroupReadedDialog(QDialog):
    """展示群消息已读/未读成员"""

    def __init__(self, client_manager, message: Dict, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.message = message
        self.group_id = int(message.get("group_id") or 0)
        self.msg_id = int(message.get("id") or 0)
        self.setWindowTitle("已读详情")
        self.setFixedSize(320, 420)
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        info = QLabel(f"消息已读详情 (消息ID: {self.msg_id})")
        info.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        layout.addWidget(info)

        self.tabs = QTabWidget(self)
        self.readed_list = QListWidget()
        self.unread_list = QListWidget()
        self.readed_list.setStyleSheet(self._list_style())
        self.unread_list.setStyleSheet(self._list_style())
        self.tabs.addTab(self.readed_list, "已读")
        self.tabs.addTab(self.unread_list, "未读")
        layout.addWidget(self.tabs)

        btn = QPushButton("关闭")
        btn.setFixedHeight(32)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        btn.clicked.connect(self.accept)
        layout.addWidget(btn)

    def _list_style(self) -> str:
        return f"""
            QListWidget {{
                background-color: {COLORS['bg_input']};
                border: none;
                outline: none;
            }}
            QListWidget::item {{
                padding: 6px 4px;
                border-bottom: 1px solid {COLORS['border']};
            }}
        """

    def _load(self):
        if not self.group_id or not self.msg_id:
            return
        run_async(
            self._fetch(),
            callback=self._render,
            error_callback=lambda exc: logger.error(f"加载已读详情失败: {exc}"),
        )

    async def _fetch(self):
        members = await self.client_manager.get_group_members(self.group_id)
        readed_ids = await self.client_manager.get_group_readed_users(self.group_id, self.msg_id)
        readed_set = set(int(uid) for uid in readed_ids)
        readed = []
        unread = []
        for m in members:
            uid = int(getattr(m, "id", 0) or getattr(m, "userId", 0))
            if uid in readed_set:
                readed.append(m)
            else:
                unread.append(m)
        return readed, unread

    def _render(self, result):
        if not isValid(self):
            return
        readed, unread = result
        self._fill(self.readed_list, readed)
        self._fill(self.unread_list, unread)
        self.tabs.setTabText(0, f"已读 ({len(readed)})")
        self.tabs.setTabText(1, f"未读 ({len(unread)})")

    def _fill(self, lst: QListWidget, members: List):
        lst.clear()
        for m in members:
            name = getattr(m, "nickName", "") or getattr(m, "userName", "") or f"用户{m.id}"
            item = QListWidgetItem()
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(4, 2, 4, 2)
            layout.setSpacing(10)
            avatar = _AvatarLabel(name, getattr(m, "headImage", "") or "", size=32)
            lbl = QLabel(name)
            lbl.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']};")
            layout.addWidget(avatar)
            layout.addWidget(lbl)
            layout.addStretch(1)
            item.setSizeHint(row.sizeHint())
            lst.addItem(item)
            lst.setItemWidget(item, row)
