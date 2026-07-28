#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""个人设置页面（资料编辑、修改密码、系统设置）"""

import logging
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QFrame, QMessageBox, QComboBox, QTextEdit, QStackedWidget,
    QDialogButtonBox
)
from PySide6.QtCore import Qt, Signal
from shiboken6 import isValid

from core.models import UserInfo
from .styles import COLORS, FONTS, RADIUS
from .conversation_item import AvatarLabel
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _SectionTitle(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setStyleSheet(f"color: {COLORS['text']}; font-size: 16px; font-weight: 600; padding: 8px 0;")


class _FormRow(QFrame):
    def __init__(self, label: str, widget: QWidget, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(16)
        lbl = QLabel(label)
        lbl.setFixedWidth(80)
        lbl.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['body']};")
        layout.addWidget(lbl)
        layout.addWidget(widget, 1)


class ProfileEditTab(QWidget):
    """资料编辑"""

    profile_saved = Signal()

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.user_info: Optional[UserInfo] = None
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        layout.addWidget(_SectionTitle("编辑资料"))

        # 头像
        self.avatar = AvatarLabel("?", "", size=80)
        self.avatar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.avatar.mousePressEvent = lambda e: self._change_avatar() if e.button() == Qt.MouseButton.LeftButton else None
        layout.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignCenter)

        form = QVBoxLayout()
        form.setSpacing(4)

        self.nick_edit = QLineEdit()
        self.nick_edit.setPlaceholderText("昵称")
        self.nick_edit.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("昵称", self.nick_edit))

        self.sex_combo = QComboBox()
        self.sex_combo.addItems(["保密", "男", "女"])
        self.sex_combo.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("性别", self.sex_combo))

        self.sign_edit = QTextEdit()
        self.sign_edit.setPlaceholderText("编辑个性签名")
        self.sign_edit.setFixedHeight(80)
        self.sign_edit.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("签名", self.sign_edit))

        self.head_edit = QLineEdit()
        self.head_edit.setPlaceholderText("头像 URL")
        self.head_edit.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("头像", self.head_edit))

        layout.addLayout(form)

        save_btn = QPushButton("保存资料")
        save_btn.setFixedHeight(36)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        save_btn.clicked.connect(self._on_save)
        layout.addWidget(save_btn)
        layout.addStretch(1)

    def _input_style(self) -> str:
        return f"""
            QLineEdit, QTextEdit, QComboBox {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 6px 10px;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
            }}
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{ border-color: {COLORS['primary']}; }}
            QComboBox::drop-down {{ border: none; }}
        """

    def _load(self):
        self.user_info = self.client_manager.user_info
        if self.user_info:
            self._render(self.user_info)
        else:
            run_async(
                self.client_manager.get_self_info(),
                callback=self._on_loaded,
                error_callback=lambda exc: logger.error(f"加载用户信息失败: {exc}"),
            )

    def _on_loaded(self, info: Optional[UserInfo]):
        if not isValid(self):
            return
        if info:
            self.user_info = info
            self.client_manager.user_info = info
            self._render(info)

    def _render(self, info: UserInfo):
        name = info.nickName or info.userName or f"用户{info.id}"
        self.avatar.set_name(name)
        if info.headImageThumb or info.headImage:
            self.avatar._load_url(info.headImageThumb or info.headImage)
        self.nick_edit.setText(info.nickName or "")
        self.sex_combo.setCurrentIndex(min(2, max(0, int(info.sex or 0))))
        self.sign_edit.setPlainText(info.signature or "")
        self.head_edit.setText(info.headImage or "")

    def _change_avatar(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "选择头像", "", "图片 (*.png *.jpg *.jpeg *.gif *.webp)")
        if not path:
            return
        run_async(
            self.client_manager.upload_image(path),
            callback=self._on_avatar_uploaded,
            error_callback=lambda exc: logger.error(f"上传头像失败: {exc}"),
        )

    def _on_avatar_uploaded(self, result):
        if not isValid(self):
            return
        if result and isinstance(result, dict):
            origin = result.get("originUrl") or result.get("url")
            thumb = result.get("thumbUrl") or origin
            if origin:
                self.head_edit.setText(origin)
                self.avatar._load_url(thumb or origin)
        else:
            QMessageBox.warning(self, "提示", "头像上传失败")

    def _on_save(self):
        if not self.user_info:
            return
        nick = self.nick_edit.text().strip()
        if not nick:
            QMessageBox.warning(self, "提示", "昵称不能为空")
            return
        payload = {
            "id": self.user_info.id,
            "nickName": nick,
            "sex": self.sex_combo.currentIndex(),
            "signature": self.sign_edit.toPlainText().strip(),
            "headImage": self.head_edit.text().strip(),
            "headImageThumb": self.head_edit.text().strip(),
        }
        run_async(
            self.client_manager.update_user_info(payload),
            callback=lambda ok: self._on_save_done(ok),
            error_callback=lambda exc: logger.error(f"保存资料异常: {exc}"),
        )

    def _on_save_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "资料已保存")
            self.user_info.nickName = self.nick_edit.text().strip()
            self.user_info.sex = self.sex_combo.currentIndex()
            self.user_info.signature = self.sign_edit.toPlainText().strip()
            self.user_info.headImage = self.head_edit.text().strip()
            self.user_info.headImageThumb = self.head_edit.text().strip()
            self.profile_saved.emit()
        else:
            QMessageBox.warning(self, "提示", "保存失败")


class PasswordTab(QWidget):
    """修改密码"""

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        layout.addWidget(_SectionTitle("修改密码"))

        form = QVBoxLayout()
        form.setSpacing(4)

        self.old_pwd = QLineEdit()
        self.old_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.old_pwd.setPlaceholderText("原密码")
        self.old_pwd.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("原密码", self.old_pwd))

        self.new_pwd = QLineEdit()
        self.new_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.new_pwd.setPlaceholderText("新密码")
        self.new_pwd.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("新密码", self.new_pwd))

        self.confirm_pwd = QLineEdit()
        self.confirm_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_pwd.setPlaceholderText("确认密码")
        self.confirm_pwd.setStyleSheet(self._input_style())
        form.addWidget(_FormRow("确认密码", self.confirm_pwd))

        layout.addLayout(form)

        save_btn = QPushButton("确认修改")
        save_btn.setFixedHeight(36)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        save_btn.clicked.connect(self._on_save)
        layout.addWidget(save_btn)
        layout.addStretch(1)

    def _input_style(self) -> str:
        return f"""
            QLineEdit {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 6px 10px;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
            }}
            QLineEdit:focus {{ border-color: {COLORS['primary']}; }}
        """

    def _on_save(self):
        old = self.old_pwd.text().strip()
        new = self.new_pwd.text().strip()
        confirm = self.confirm_pwd.text().strip()
        if not old or not new:
            QMessageBox.warning(self, "提示", "请填写完整")
            return
        if new != confirm:
            QMessageBox.warning(self, "提示", "两次输入的新密码不一致")
            return
        if new == old:
            QMessageBox.warning(self, "提示", "新密码不能和原密码相同")
            return
        run_async(
            self.client_manager.modify_password(old, new),
            callback=lambda ok: self._on_save_done(ok),
            error_callback=lambda exc: logger.error(f"修改密码异常: {exc}"),
        )

    def _on_save_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "密码已修改")
            self.old_pwd.clear()
            self.new_pwd.clear()
            self.confirm_pwd.clear()
        else:
            QMessageBox.warning(self, "提示", "修改失败")


class SystemTab(QWidget):
    """系统设置"""

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        layout.addWidget(_SectionTitle("系统设置"))

        self.verify_row = self._create_switch_row("好友验证", self._on_verify_changed)
        self.audio_row = self._create_switch_row("语音提醒", self._on_audio_changed)
        layout.addWidget(self.verify_row)
        layout.addWidget(self.audio_row)
        layout.addStretch(1)

    def _load(self):
        info = self.client_manager.user_info
        if not info:
            run_async(
                self.client_manager.get_self_info(),
                callback=self._on_info_loaded,
                error_callback=lambda exc: logger.error(f"加载用户信息失败: {exc}"),
            )
            return
        self._render_switches(info)

    def _on_info_loaded(self, info: Optional[UserInfo]):
        if not isValid(self):
            return
        if info:
            self.client_manager.user_info = info
            self._render_switches(info)

    def _render_switches(self, info: UserInfo):
        self._set_switch_checked(self.verify_row, bool(getattr(info, "manualApprove", False)))
        self._set_switch_checked(self.audio_row, bool(getattr(info, "audioTip", False)))

    def _create_switch_row(self, label: str, callback):
        row = QFrame()
        row.setStyleSheet("background-color: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(16)
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']};")
        layout.addWidget(lbl)
        layout.addStretch(1)
        btn = QPushButton("关闭")
        btn.setCheckable(True)
        btn.setFixedSize(48, 24)
        btn.setStyleSheet(self._switch_style(False))
        btn.toggled.connect(lambda checked: self._on_switch_toggled(btn, checked))
        btn.clicked.connect(callback)
        layout.addWidget(btn)
        return row

    def _set_switch_checked(self, row: QFrame, checked: bool):
        btn = row.findChild(QPushButton)
        if not btn:
            return
        btn.blockSignals(True)
        btn.setChecked(checked)
        btn.blockSignals(False)
        self._on_switch_toggled(btn, checked)

    def _switch_style(self, checked: bool) -> str:
        color = COLORS['primary'] if checked else COLORS['text_muted']
        return f"""
            QPushButton {{
                background-color: {color};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: 12px;
                font-size: 11px;
                font-weight: 500;
            }}
        """

    def _on_switch_toggled(self, btn: QPushButton, checked: bool):
        btn.setStyleSheet(self._switch_style(checked))
        btn.setText("开启" if checked else "关闭")

    def _on_verify_changed(self):
        btn = self.verify_row.findChild(QPushButton)
        if not btn:
            return
        checked = btn.isChecked()
        run_async(
            self.client_manager.set_manual_approve(checked),
            callback=lambda ok: self._on_switch_done(ok, "好友验证", "manualApprove", checked),
            error_callback=lambda exc: logger.error(f"设置好友验证异常: {exc}"),
        )

    def _on_audio_changed(self):
        btn = self.audio_row.findChild(QPushButton)
        if not btn:
            return
        checked = btn.isChecked()
        run_async(
            self.client_manager.set_audio_tip(checked),
            callback=lambda ok: self._on_switch_done(ok, "语音提醒", "audioTip", checked),
            error_callback=lambda exc: logger.error(f"设置语音提醒异常: {exc}"),
        )

    def _on_switch_done(self, ok: bool, action: str, attr: str, checked: bool):
        if not isValid(self):
            return
        if not ok:
            QMessageBox.warning(self, "提示", f"{action}设置失败")
            return
        info = self.client_manager.user_info
        if info:
            setattr(info, attr, checked)


class SettingsPage(QWidget):
    """个人设置页面"""

    profile_saved = Signal()

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._setup_ui()

    def _setup_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 左侧菜单
        sidebar = QFrame()
        sidebar.setFixedWidth(180)
        sidebar.setStyleSheet(f"background-color: {COLORS['bg_sidebar']};")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 24, 12, 24)
        sidebar_layout.setSpacing(8)
        sidebar_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.tabs = QStackedWidget()

        titles = [("资料编辑", 0), ("修改密码", 1), ("系统设置", 2)]
        self._tab_btns = []
        for title, idx in titles:
            btn = QPushButton(title)
            btn.setCheckable(True)
            btn.setFixedHeight(36)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(self._tab_style(False))
            btn.clicked.connect(lambda _, i=idx: self._switch_tab(i))
            sidebar_layout.addWidget(btn)
            self._tab_btns.append(btn)

        sidebar_layout.addStretch(1)
        root.addWidget(sidebar)

        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        root.addWidget(sep)

        # 右侧内容
        self.profile_tab = ProfileEditTab(self.client_manager)
        self.profile_tab.profile_saved.connect(self.profile_saved.emit)
        self.password_tab = PasswordTab(self.client_manager)
        self.system_tab = SystemTab(self.client_manager)
        self.tabs.addWidget(self.profile_tab)
        self.tabs.addWidget(self.password_tab)
        self.tabs.addWidget(self.system_tab)
        root.addWidget(self.tabs, 1)

        self._switch_tab(0)

    def _tab_style(self, active: bool) -> str:
        color = COLORS['text'] if active else COLORS['text_secondary']
        bg = COLORS['bg_hover'] if active else "transparent"
        return f"""
            QPushButton {{
                background-color: {bg};
                color: {color};
                border: none;
                border-radius: {RADIUS['sm']};
                font-size: {FONTS['body']};
                font-weight: 500;
                text-align: left;
                padding-left: 12px;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; color: {COLORS['text']}; }}
        """

    def _switch_tab(self, index: int):
        self.tabs.setCurrentIndex(index)
        for i, btn in enumerate(self._tab_btns):
            btn.setChecked(i == index)
            btn.setStyleSheet(self._tab_style(i == index))
