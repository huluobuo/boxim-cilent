#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 登录/注册页面（Linear 风）"""

import logging
from typing import Callable, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QFrame, QStackedWidget, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QFont
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _NavButton(QPushButton):
    """侧边文字按钮（无背景，hover 时显示下划线感）"""
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {COLORS['text_secondary']};
                border: none;
                padding: 4px 0;
                text-align: left;
                font-size: {FONTS['body']};
            }}
            QPushButton:hover {{ color: {COLORS['text']}; }}
        """)


class LoginPage(QWidget):
    """登录/注册页面"""

    login_success = Signal()

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._build_ui()
        self._wire()

    def _build_ui(self):
        """构建 UI"""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 顶部 brand bar（克制的高度，仅品牌 + 切换注册链接）
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(40, 28, 40, 0)

        brand = QLabel("BoxIM")
        brand.setStyleSheet(f"""
            color: {COLORS['text']};
            font-size: 15px;
            font-weight: 600;
            letter-spacing: 1px;
        """)
        top_bar.addWidget(brand)
        top_bar.addStretch()

        self.nav_register = _NavButton("注册账号")
        self.nav_register.setVisible(False)
        top_bar.addWidget(self.nav_register)
        outer.addLayout(top_bar)

        # 主体内容（垂直居中）
        body = QVBoxLayout()
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setContentsMargins(40, 40, 40, 40)
        body.setSpacing(0)

        # 居中容器（限制最大宽度 360）
        center = QVBoxLayout()
        center.setSpacing(28)
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 大标题（无营销口号，单纯标题）
        title = QLabel("登录")
        title.setStyleSheet(f"""
            color: {COLORS['text']};
            font-size: 28px;
            font-weight: 600;
        """)
        center.addWidget(title)

        subtitle = QLabel("使用账号继续")
        subtitle.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: {FONTS['body']};
        """)
        center.addWidget(subtitle)
        center.addSpacing(8)

        # 表单
        form = QVBoxLayout()
        form.setSpacing(12)

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("用户名")
        self.username_input.setFixedHeight(40)
        form.addWidget(self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("密码")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setFixedHeight(40)
        form.addWidget(self.password_input)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {COLORS['accent_danger']}; font-size: {FONTS['caption']};")
        self.status_label.hide()
        form.addWidget(self.status_label)

        center.addLayout(form)

        # 主操作按钮（满宽）
        self.login_btn = QPushButton("登录")
        self.login_btn.setFixedHeight(40)
        self.login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        center.addWidget(self.login_btn)

        # 分割线
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {COLORS['border']};")
        center.addWidget(divider)

        # 切换到注册
        bottom_row = QHBoxLayout()
        bottom_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bottom_row.setSpacing(6)
        no_account = QLabel("还没有账号？")
        no_account.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['caption']};")
        bottom_row.addWidget(no_account)
        self.to_register_btn = _NavButton("创建一个")
        bottom_row.addWidget(self.to_register_btn)
        center.addLayout(bottom_row)

        # 居中容器放进 body
        body.addLayout(center)
        outer.addLayout(body, 1)

        # 底部 brand 区域（版本 / 状态）
        outer.addStretch()

        # 隐藏的注册页（与登录共用 page）
        self.register_widget = self._build_register()
        self.register_widget.hide()
        outer.addWidget(self.register_widget)

    def _build_register(self) -> QWidget:
        """构建注册面板"""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(40, 28, 40, 40)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("BoxIM")
        brand.setStyleSheet(f"color: {COLORS['text']}; font-size: 15px; font-weight: 600;")
        top.addWidget(brand)
        top.addStretch()
        self.back_btn = _NavButton("返回登录")
        top.addWidget(self.back_btn)
        layout.addLayout(top)

        body = QVBoxLayout()
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setContentsMargins(40, 40, 40, 40)
        body.setSpacing(0)

        center = QVBoxLayout()
        center.setSpacing(20)
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("创建账号")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 28px; font-weight: 600;")
        center.addWidget(title)

        subtitle = QLabel("填写以下信息注册")
        subtitle.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['body']};")
        center.addWidget(subtitle)
        center.addSpacing(8)

        form = QVBoxLayout()
        form.setSpacing(12)

        self.reg_username = QLineEdit()
        self.reg_username.setPlaceholderText("用户名（登录用）")
        self.reg_username.setFixedHeight(40)
        form.addWidget(self.reg_username)

        self.reg_nickname = QLineEdit()
        self.reg_nickname.setPlaceholderText("昵称（选填）")
        self.reg_nickname.setFixedHeight(40)
        form.addWidget(self.reg_nickname)

        self.reg_password = QLineEdit()
        self.reg_password.setPlaceholderText("密码（≥6位）")
        self.reg_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.reg_password.setFixedHeight(40)
        form.addWidget(self.reg_password)

        self.reg_confirm_password = QLineEdit()
        self.reg_confirm_password.setPlaceholderText("再次输入密码")
        self.reg_confirm_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.reg_confirm_password.setFixedHeight(40)
        form.addWidget(self.reg_confirm_password)

        self.reg_status_label = QLabel("")
        self.reg_status_label.setStyleSheet(f"color: {COLORS['accent_danger']}; font-size: {FONTS['caption']};")
        self.reg_status_label.hide()
        form.addWidget(self.reg_status_label)

        center.addLayout(form)

        self.reg_btn = QPushButton("创建账号")
        self.reg_btn.setFixedHeight(40)
        self.reg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        center.addWidget(self.reg_btn)

        body.addLayout(center)
        layout.addLayout(body, 1)

        return w

    def _wire(self):
        """连接信号"""
        self.login_btn.clicked.connect(self._on_login_clicked)
        self.password_input.returnPressed.connect(self._on_login_clicked)
        self.to_register_btn.clicked.connect(self._on_to_register)
        self.back_btn.clicked.connect(self._on_back_to_login)
        self.reg_btn.clicked.connect(self._on_register_submit)

    # ===== 槽函数 =====
    def _on_login_clicked(self):
        username = self.username_input.text().strip()
        password = self.password_input.text().strip()
        if not username or not password:
            self._show_status("请输入用户名和密码")
            return
        self.login_btn.setEnabled(False)
        self.login_btn.setText("登录中...")
        self.status_label.hide()
        run_async(
            self._do_login(username, password),
            callback=lambda success: self._on_login_done(success, username),
            error_callback=self._on_login_error,
        )

    async def _do_login(self, username: str, password: str):
        success = await self.client_manager.login(username, password)
        if success:
            await self.client_manager.connect_websocket()
        return success

    def _on_login_done(self, success: bool, username: str):
        if not isValid(self):
            return
        if success:
            self.login_success.emit()
        else:
            self._show_status("登录失败，请检查用户名和密码")
        self.login_btn.setEnabled(True)
        self.login_btn.setText("登录")

    def _on_login_error(self, exc: Exception):
        if not isValid(self):
            return
        logger.error(f"登录异常: {exc}")
        self._show_status(f"登录失败: {exc}")
        self.login_btn.setEnabled(True)
        self.login_btn.setText("登录")

    def _on_to_register(self):
        self.register_widget.show()
        self.register_widget.raise_()

    def _on_back_to_login(self):
        self.register_widget.hide()

    def _on_register_submit(self):
        username = self.reg_username.text().strip()
        nickname = self.reg_nickname.text().strip()
        password = self.reg_password.text().strip()
        confirm = self.reg_confirm_password.text().strip()
        if not username or not password:
            self._show_reg_status("请填写用户名和密码")
            return
        if not nickname:
            nickname = username
        if password != confirm:
            self._show_reg_status("两次密码输入不一致")
            return
        if len(password) < 6:
            self._show_reg_status("密码长度至少6位")
            return
        self.reg_btn.setEnabled(False)
        self.reg_btn.setText("创建中...")
        self.reg_status_label.hide()
        run_async(
            self._do_register(username, password, nickname),
            callback=lambda success: self._on_register_done(success, username),
            error_callback=self._on_register_error,
        )

    async def _do_register(self, username: str, password: str, nickname: str):
        return await self.client_manager.register(username, password, nickname)

    def _on_register_done(self, success: bool, username: str):
        if not isValid(self):
            return
        if success:
            self._show_reg_status("注册成功，请登录", success_color=True)
            self.reg_username.clear()
            self.reg_nickname.clear()
            self.reg_password.clear()
            self.reg_confirm_password.clear()
            self.username_input.setText(username)
            self.password_input.setFocus()
            QTimer.singleShot(1500, self._on_back_to_login)
        else:
            self._show_reg_status("注册失败，用户名可能已存在")
        self.reg_btn.setEnabled(True)
        self.reg_btn.setText("创建账号")

    def _on_register_error(self, exc: Exception):
        if not isValid(self):
            return
        logger.error(f"注册异常: {exc}")
        self._show_reg_status(f"注册失败: {exc}")
        self.reg_btn.setEnabled(True)
        self.reg_btn.setText("创建账号")

    def _show_status(self, text: str):
        self.status_label.setStyleSheet(f"color: {COLORS['accent_danger']}; font-size: {FONTS['caption']};")
        self.status_label.setText(text)
        self.status_label.show()

    def _show_reg_status(self, text: str, success_color: bool = False):
        color = COLORS['accent_success'] if success_color else COLORS['accent_danger']
        self.reg_status_label.setStyleSheet(f"color: {color}; font-size: {FONTS['caption']};")
        self.reg_status_label.setText(text)
        self.reg_status_label.show()
