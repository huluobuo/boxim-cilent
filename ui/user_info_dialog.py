#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用户信息弹窗"""

import logging
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QMessageBox
)
from PySide6.QtCore import Qt
from shiboken6 import isValid

from core.models import UserInfo
from .styles import COLORS, FONTS, RADIUS
from .conversation_item import AvatarLabel
from .async_helper import run_async

logger = logging.getLogger(__name__)


class UserInfoDialog(QDialog):
    """用户资料弹窗"""

    def __init__(self, client_manager, user_id: Optional[int] = None,
                 user_info: Optional[UserInfo] = None, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.user_id = user_id
        self.user_info = user_info
        self.setWindowTitle("用户资料")
        self.setFixedSize(360, 420)
        self.setStyleSheet(f"background-color: {COLORS['bg_elevated']}; font-family: {FONTS['family']};")
        self._setup_ui()
        if self.user_info:
            self._render(self.user_info)
        elif self.user_id:
            self._load()

    def _setup_ui(self):
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(24, 24, 24, 24)
        self.layout.setSpacing(16)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.avatar = AvatarLabel("?", "", size=80)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignCenter)

        self.name_label = QLabel("加载中...")
        self.name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 20px; font-weight: 600;")
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.addWidget(self.name_label)

        self.id_label = QLabel("")
        self.id_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['small']};")
        self.id_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.addWidget(self.id_label)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        self.layout.addWidget(sep)

        self.info_layout = QVBoxLayout()
        self.info_layout.setSpacing(10)
        self.layout.addLayout(self.info_layout)

        self.btn_layout = QHBoxLayout()
        self.btn_layout.setSpacing(10)
        self.layout.addLayout(self.btn_layout)

    def _render(self, info: UserInfo):
        self.user_info = info
        name = info.nickName or info.userName or f"用户{info.id}"
        self.setWindowTitle(f"{name} 的资料")
        self.name_label.setText(name)
        self.id_label.setText(f"ID: {info.id}")
        self.avatar.set_name(name)
        if info.headImageThumb or info.headImage:
            self.avatar._load_url(info.headImageThumb or info.headImage)

        # 清空旧信息
        while self.info_layout.count():
            item = self.info_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        fields = [
            ("用户名", info.userName or "-"),
            ("昵称", info.nickName or "-"),
            ("签名", info.signature or "-"),
            ("性别", "男" if info.sex == 1 else "女" if info.sex == 2 else "-"),
            ("手机", info.phone or "-"),
            ("邮箱", info.email or "-"),
        ]
        for label, value in fields:
            row = QHBoxLayout()
            lbl = QLabel(f"{label}:")
            lbl.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['body']};")
            lbl.setFixedWidth(60)
            val = QLabel(value)
            val.setWordWrap(True)
            val.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']};")
            row.addWidget(lbl)
            row.addWidget(val, 1)
            self.info_layout.addLayout(row)

    def _load(self):
        if not self.user_id:
            return
        run_async(
            self.client_manager.find_user(self.user_id),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载用户资料失败: {exc}"),
        )

    def _on_loaded(self, info: Optional[UserInfo]):
        if not isValid(self):
            return
        if info:
            self._render(info)
        else:
            self.name_label.setText("用户不存在")

    def add_action_button(self, text: str, callback):
        btn = QPushButton(text)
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
        btn.clicked.connect(callback)
        self.btn_layout.addWidget(btn)
