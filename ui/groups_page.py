#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""群组管理页面（Linear 风）"""

import logging
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QFrame, QMessageBox, QDialog, QDialogButtonBox
)
from PySide6.QtCore import Qt, Signal
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS
from .conversation_item import AvatarLabel
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _Row(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setStyleSheet(f"""
            _Row {{ background-color: transparent; border-radius: {RADIUS['sm']}; }}
            _Row:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)


class GroupsPage(QWidget):
    """群组管理页"""

    chat_requested = Signal(int, str, bool)

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._items: list = []
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶栏
        top = QWidget()
        top.setFixedHeight(64)
        top.setStyleSheet(f"background-color: {COLORS['bg_elevated']};")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(24, 0, 24, 0)
        top_layout.setSpacing(12)

        title = QLabel("群组")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 20px; font-weight: 600;")
        top_layout.addWidget(title)
        top_layout.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索群组")
        self.search_input.setFixedWidth(220)
        self.search_input.setFixedHeight(34)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border']};
                border-radius: {RADIUS['sm']};
                padding: 0 12px;
                color: {COLORS['text']};
            }}
            QLineEdit:focus {{ border-color: {COLORS['primary']}; }}
        """)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        top_layout.addWidget(self.search_input)

        create_btn = QPushButton("创建")
        create_btn.setFixedHeight(34)
        create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        create_btn.setStyleSheet(f"""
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
        create_btn.clicked.connect(self._on_create_group)
        top_layout.addWidget(create_btn)

        root.addWidget(top)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        root.addWidget(sep)

        # 列表
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setStyleSheet("border: none; background-color: transparent;")

        self.list_widget = QWidget()
        self.list_widget.setStyleSheet("background-color: transparent;")
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(20, 16, 20, 16)
        self.list_layout.setSpacing(2)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.list_scroll.setWidget(self.list_widget)
        root.addWidget(self.list_scroll, 1)

        self.empty_label = QLabel("暂未加入群组")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px; padding: 32px 0;")
        self.list_layout.addWidget(self.empty_label)

        self._load()

    def _load(self):
        run_async(
            self._fetch(),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载群组列表失败: {exc}"),
        )

    async def _fetch(self):
        return await self.client_manager.get_group_list()

    def _on_loaded(self, groups):
        if not isValid(self):
            return
        for w in self._items:
            self.list_layout.removeWidget(w)
            w.deleteLater()
        self._items = []

        try:
            for group in groups or []:
                name = getattr(group, "name", "") or "未命名群组"
                if not isinstance(name, str):
                    name = str(name) if name else "?"
                row = self._build_group_row(group, name)
                self._items.append(row)
                self.list_layout.insertWidget(self.list_layout.count() - 1, row)
        except Exception as exc:
            logger.error(f"加载群组列表失败: {exc}")

        self.empty_label.setVisible(len(self._items) == 0)

    def _build_group_row(self, group, name: str) -> _Row:
        row = _Row()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        avatar_url = getattr(group, "headImageThumb", "") or getattr(group, "headImage", "") or ""
        avatar = AvatarLabel(name, avatar_url, size=36)
        layout.addWidget(avatar)

        info = QVBoxLayout()
        info.setSpacing(2)
        info.setContentsMargins(0, 0, 0, 0)
        name_label = QLabel(name)
        name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 14px; font-weight: 500;")
        info.addWidget(name_label)

        member_count = getattr(group, "memberCount", 0)
        desc = getattr(group, "description", "") or ""
        subtitle = f"{member_count} 位成员" + (f" · {desc[:20]}" if desc else "")
        sub_label = QLabel(subtitle)
        sub_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 11px;")
        info.addWidget(sub_label)
        layout.addLayout(info, 1)

        chat_btn = QPushButton("进入")
        chat_btn.setFixedHeight(28)
        chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        chat_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['primary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['xs']};
                padding: 0 12px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['primary_hover']};
            }}
        """)
        chat_btn.clicked.connect(lambda: self.chat_requested.emit(group.id, name, True))
        layout.addWidget(chat_btn)

        return row

    def _on_search_text_changed(self, text: str):
        text = (text or "").lower()
        for item in self._items:
            labels = item.findChildren(QLabel)
            name = labels[1].text() if len(labels) > 1 else ""
            item.setVisible(text in name.lower() if text else True)

    def _on_create_group(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("创建群组")
        dlg.setFixedWidth(360)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        layout.addWidget(QLabel("群组名称"))
        edit = QLineEdit()
        edit.setPlaceholderText("例如：技术交流")
        edit.setFixedHeight(36)
        layout.addWidget(edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = edit.text().strip()
            if name:
                run_async(
                    self.client_manager.create_group(name),
                    callback=lambda ok: self._on_create_done(ok),
                    error_callback=lambda exc: logger.error(f"创建群组异常: {exc}"),
                )

    def _on_create_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "群组已创建")
            self._load()
        else:
            QMessageBox.warning(self, "提示", "创建失败")
