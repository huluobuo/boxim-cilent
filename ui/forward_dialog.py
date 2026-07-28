#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""消息转发目标选择弹窗"""

import json
import logging
from typing import Optional, Dict, List

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QWidget, QScrollArea, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, Signal
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS
from .async_helper import run_async
from .conversation_item import AvatarLabel

logger = logging.getLogger(__name__)


class _TargetItem(QFrame):
    """转发目标项（好友/群聊）"""

    clicked = Signal(object)

    def __init__(self, target_id: int, name: str, avatar: str, is_group: bool, parent=None):
        super().__init__(parent)
        self.target_id = target_id
        self.is_group = is_group
        self._selected = False
        self.setFixedHeight(52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background-color: transparent;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(10)

        self.avatar = AvatarLabel(name, avatar, size=36)
        layout.addWidget(self.avatar)

        self.name_label = QLabel(name)
        self.name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']};")
        layout.addWidget(self.name_label, 1)

        self.tag_label = QLabel("群" if is_group else "友")
        self.tag_label.setStyleSheet(f"""
            color: {COLORS['primary'] if is_group else COLORS['success']};
            background-color: {COLORS['bg_input']};
            border: 1px solid {COLORS['primary'] if is_group else COLORS['success']};
            border-radius: {RADIUS['xs']};
            font-size: {FONTS['tiny']};
            padding: 0 4px;
        """)
        layout.addWidget(self.tag_label)

    def set_selected(self, selected: bool):
        self._selected = selected
        color = COLORS['bg_selected'] if selected else "transparent"
        self.setStyleSheet(f"background-color: {color}; border-radius: {RADIUS['sm']};")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self)
        super().mousePressEvent(event)


class ForwardDialog(QDialog):
    """选择转发目标弹窗"""

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.selected_target: Optional[Dict] = None
        self._items: List[_TargetItem] = []
        self.setWindowTitle("转发消息")
        self.setFixedSize(360, 480)
        self.setStyleSheet(f"background-color: {COLORS['bg_elevated']};")
        self._setup_ui()
        self._load_data()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        title = QLabel("选择转发目标")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['title']}; font-weight: 600;")
        layout.addWidget(title)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background-color: {COLORS['bg']}; border-radius: {RADIUS['sm']}; }}
            QTabBar::tab {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                padding: 8px 16px;
                font-size: {FONTS['body']};
            }}
            QTabBar::tab:selected {{
                color: {COLORS['text']};
                border-bottom: 2px solid {COLORS['primary']};
            }}
        """)

        self.friend_scroll, self.friend_widget = self._create_tab("好友")
        self.group_scroll, self.group_widget = self._create_tab("群聊")

        self.tabs.addTab(self.friend_scroll, "好友")
        self.tabs.addTab(self.group_scroll, "群聊")
        layout.addWidget(self.tabs, 1)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch(1)

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setFixedSize(70, 32)
        self.cancel_btn.setStyleSheet(self._btn_style(COLORS['bg_hover'], COLORS['text']))
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        self.ok_btn = QPushButton("发送")
        self.ok_btn.setFixedSize(70, 32)
        self.ok_btn.setStyleSheet(self._btn_style(COLORS['primary'], COLORS['text_on_primary']))
        self.ok_btn.setEnabled(False)
        self.ok_btn.clicked.connect(self._on_confirm)
        btn_layout.addWidget(self.ok_btn)

        layout.addLayout(btn_layout)

    def _create_tab(self, title: str):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("""
            QScrollArea { border: none; background-color: transparent; }
            QScrollBar:vertical { background-color: transparent; width: 6px; }
            QScrollBar::handle:vertical { background-color: #202225; border-radius: 3px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)
        widget = QWidget()
        widget.setStyleSheet("background-color: transparent;")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(widget)
        return scroll, widget

    def _btn_style(self, bg: str, fg: str) -> str:
        return f"""
            QPushButton {{
                background-color: {bg};
                color: {fg};
                border: none;
                border-radius: {RADIUS['sm']};
                font-size: {FONTS['body']};
            }}
            QPushButton:hover {{ background-color: {bg}dd; }}
            QPushButton:disabled {{ background-color: {COLORS['bg_hover']}; color: {COLORS['text_muted']}; }}
        """

    def _load_data(self):
        run_async(
            self._fetch_targets(),
            callback=self._on_data_loaded,
            error_callback=lambda exc: logger.error(f"加载转发目标失败: {exc}"),
        )

    async def _fetch_targets(self):
        friends = await self.client_manager.get_friend_list()
        groups = await self.client_manager.get_group_list()
        return friends, groups

    def _on_data_loaded(self, result):
        if not isValid(self):
            return
        friends, groups = result
        self._fill_tab(self.friend_widget, [
            (f.id, f.display_name, f.headImageThumb or f.headImage, False)
            for f in (friends or [])
        ])
        self._fill_tab(self.group_widget, [
            (g.id, g.display_name, g.headImageThumb or g.headImage, True)
            for g in (groups or [])
        ])

    def _fill_tab(self, widget: QWidget, targets: List[tuple]):
        layout = widget.layout()
        # 清除旧内容
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not targets:
            empty = QLabel("暂无数据")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {COLORS['text_muted']}; padding: 32px 0;")
            layout.addWidget(empty)
            return

        for tid, name, avatar, is_group in targets:
            item = _TargetItem(tid, name, avatar, is_group)
            item.clicked.connect(self._on_item_clicked)
            self._items.append(item)
            layout.addWidget(item)

    def _on_item_clicked(self, clicked_item: _TargetItem):
        for item in self._items:
            item.set_selected(item is clicked_item)
        self.selected_target = {
            "id": clicked_item.target_id,
            "is_group": clicked_item.is_group,
            "name": clicked_item.name_label.text(),
        }
        self.ok_btn.setEnabled(True)

    def _on_confirm(self):
        if not self.selected_target:
            QMessageBox.warning(self, "提示", "请先选择转发目标")
            return
        self.accept()

    def get_target(self) -> Optional[Dict]:
        return self.selected_target
