#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""联系人管理页面（Linear 风）"""

import logging
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QFrame, QMessageBox, QDialog, QDialogButtonBox
)
from PySide6.QtCore import Qt, Signal, QTimer
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS
from .conversation_item import AvatarLabel
from .user_info_dialog import UserInfoDialog
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _Row(QFrame):
    """联系人/群组通用行：头像 + 名称 + 操作"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setStyleSheet(f"""
            _Row {{
                background-color: transparent;
                border-radius: {RADIUS['sm']};
            }}
            _Row:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)


class ContactsPage(QWidget):
    """联系人管理页"""

    chat_requested = Signal(int, str, bool)  # chat_id, name, is_group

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

        title = QLabel("联系人")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 20px; font-weight: 600;")
        top_layout.addWidget(title)
        top_layout.addStretch()

        # 搜索
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索联系人")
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

        add_btn = QPushButton("添加")
        add_btn.setFixedHeight(34)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setStyleSheet(f"""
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
        add_btn.clicked.connect(self._on_add_friend)
        top_layout.addWidget(add_btn)

        requests_btn = QPushButton("好友申请")
        requests_btn.setFixedHeight(34)
        requests_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        requests_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['primary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 16px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        requests_btn.clicked.connect(self._on_show_friend_requests)
        top_layout.addWidget(requests_btn)

        blacklist_btn = QPushButton("黑名单")
        blacklist_btn.setFixedHeight(34)
        blacklist_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        blacklist_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['primary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 16px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        blacklist_btn.clicked.connect(self._on_show_blacklist)
        top_layout.addWidget(blacklist_btn)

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

        # 空状态
        self.empty_label = QLabel("暂无联系人")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px; padding: 32px 0;")
        self.list_layout.addWidget(self.empty_label)

        self._load()

    def _load(self):
        run_async(
            self._fetch(),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载好友列表失败: {exc}"),
        )

    async def _fetch(self):
        return await self.client_manager.get_friend_list()

    def _on_loaded(self, friends):
        if not isValid(self):
            return
        for w in self._items:
            self.list_layout.removeWidget(w)
            w.deleteLater()
        self._items = []

        try:
            for friend in friends or []:
                name = getattr(friend, "remark", "") or getattr(friend, "nickName", "") or getattr(friend, "userName", "")
                if not isinstance(name, str):
                    name = str(name) if name else "?"
                row = self._build_friend_row(friend, name)
                self._items.append(row)
                self.list_layout.insertWidget(self.list_layout.count() - 1, row)
        except Exception as exc:
            logger.error(f"加载好友列表失败: {exc}")

        self.empty_label.setVisible(len(self._items) == 0)

    def _build_friend_row(self, friend, name: str) -> _Row:
        row = _Row()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        avatar_url = getattr(friend, "headImageThumb", "") or getattr(friend, "headImage", "") or ""
        avatar = AvatarLabel(name, avatar_url, size=36)
        layout.addWidget(avatar)

        info = QVBoxLayout()
        info.setSpacing(2)
        info.setContentsMargins(0, 0, 0, 0)
        name_label = QLabel(name)
        name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 14px; font-weight: 500;")
        info.addWidget(name_label)
        user_id = getattr(friend, "id", 0)
        id_label = QLabel(f"ID: {user_id}")
        id_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 11px;")
        info.addWidget(id_label)
        layout.addLayout(info, 1)

        # 点击头像/名称查看资料
        for w in (avatar, name_label, id_label):
            w.setCursor(Qt.CursorShape.PointingHandCursor)
        avatar.mousePressEvent = lambda e, f=friend: self._show_user_info(f) if e.button() == Qt.MouseButton.LeftButton else None
        name_label.mousePressEvent = lambda e, f=friend: self._show_user_info(f) if e.button() == Qt.MouseButton.LeftButton else None
        id_label.mousePressEvent = lambda e, f=friend: self._show_user_info(f) if e.button() == Qt.MouseButton.LeftButton else None

        chat_btn = QPushButton("聊天")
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
        chat_btn.clicked.connect(lambda: self.chat_requested.emit(friend.id, name, False))
        layout.addWidget(chat_btn)

        return row

    def _show_user_info(self, friend):
        from core.models import UserInfo
        info = UserInfo(
            id=friend.id,
            userName=getattr(friend, "userName", ""),
            nickName=getattr(friend, "nickName", ""),
            sex=getattr(friend, "sex", 0),
            signature=getattr(friend, "signature", ""),
            headImage=getattr(friend, "headImage", ""),
            headImageThumb=getattr(friend, "headImageThumb", ""),
            phone=getattr(friend, "phone", ""),
            email=getattr(friend, "email", ""),
        )
        dlg = UserInfoDialog(self.client_manager, user_info=info, parent=self)
        name = getattr(friend, "remark", "") or getattr(friend, "nickName", "") or getattr(friend, "userName", "") or f"用户{friend.id}"
        dlg.add_action_button("聊天", lambda: (dlg.accept(), self.chat_requested.emit(friend.id, name, False)))
        dlg.add_action_button("修改备注", lambda: self._update_remark(friend.id, dlg))
        dlg.add_action_button("删除好友", lambda: self._delete_friend(friend.id, dlg))
        dlg.add_action_button("拉黑", lambda: self._blacklist(friend.id, dlg))
        dlg.exec()

    def _delete_friend(self, friend_id: int, dlg: QDialog):
        reply = QMessageBox.question(
            self, "确认", "确定删除该好友？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        run_async(
            self.client_manager.delete_friend(friend_id),
            callback=lambda ok: self._on_friend_action_done(ok, "删除", dlg),
            error_callback=lambda exc: logger.error(f"删除好友异常: {exc}"),
        )

    def _blacklist(self, friend_id: int, dlg: QDialog):
        reply = QMessageBox.question(
            self, "确认", "确定将该用户加入黑名单？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        run_async(
            self.client_manager.add_blacklist(friend_id),
            callback=lambda ok: self._on_friend_action_done(ok, "拉黑", dlg),
            error_callback=lambda exc: logger.error(f"拉黑异常: {exc}"),
        )

    def _update_remark(self, friend_id: int, dlg: QDialog):
        from PySide6.QtWidgets import QInputDialog
        remark, ok = QInputDialog.getText(self, "修改备注", "请输入备注名：")
        if not ok:
            return
        run_async(
            self.client_manager.update_friend_remark(friend_id, remark.strip()),
            callback=lambda result: self._on_remark_done(result, dlg),
            error_callback=lambda exc: logger.error(f"修改备注异常: {exc}"),
        )

    def _on_remark_done(self, ok: bool, dlg: QDialog):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "备注修改成功")
            dlg.accept()
            self._load()
        else:
            QMessageBox.warning(self, "提示", "备注修改失败")

    def _on_friend_action_done(self, ok: bool, action: str, dlg: QDialog):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", f"{action}成功")
            dlg.accept()
            self._load()
        else:
            QMessageBox.warning(self, "提示", f"{action}失败")

    def _on_search_text_changed(self, text: str):
        text = (text or "").lower()
        for item in self._items:
            # 取 name label
            labels = item.findChildren(QLabel)
            name = labels[1].text() if len(labels) > 1 else ""
            item.setVisible(text in name.lower() if text else True)

    def _on_add_friend(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("添加好友")
        dlg.setFixedWidth(360)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        layout.addWidget(QLabel("输入用户ID或用户名"))
        edit = QLineEdit()
        edit.setPlaceholderText("用户ID / 用户名 / 昵称")
        edit.setFixedHeight(36)
        layout.addWidget(edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        text = edit.text().strip()
        if not text:
            return
        if text.isdigit():
            uid = int(text)
            run_async(
                self.client_manager.apply_friend(uid),
                callback=lambda ok: self._on_add_done(ok),
                error_callback=lambda exc: logger.error(f"添加好友异常: {exc}"),
            )
        else:
            run_async(
                self.client_manager.search_user(text),
                callback=lambda users: self._on_search_user_done(users, text),
                error_callback=lambda exc: logger.error(f"搜索用户异常: {exc}"),
            )

    def _on_search_user_done(self, users, keyword: str):
        if not isValid(self):
            return
        if not users:
            QMessageBox.information(self, "提示", f"未找到用户：{keyword}")
            return
        if len(users) == 1:
            uid = getattr(users[0], "id", 0)
            if uid:
                run_async(
                    self.client_manager.apply_friend(uid),
                    callback=lambda ok: self._on_add_done(ok),
                    error_callback=lambda exc: logger.error(f"添加好友异常: {exc}"),
                )
            return
        # 多个结果，简单弹窗选择
        from PySide6.QtWidgets import QListWidget, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle("选择用户")
        dlg.setFixedSize(320, 300)
        layout = QVBoxLayout(dlg)
        list_widget = QListWidget()
        for u in users:
            name = getattr(u, "nickName", "") or getattr(u, "userName", "") or f"用户{getattr(u, 'id', 0)}"
            list_widget.addItem(f"{name} (ID: {getattr(u, 'id', 0)})")
        layout.addWidget(list_widget)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        layout.addWidget(btns)
        if dlg.exec() == QDialog.DialogCode.Accepted and list_widget.currentRow() >= 0:
            uid = getattr(users[list_widget.currentRow()], "id", 0)
            if uid:
                run_async(
                    self.client_manager.apply_friend(uid),
                    callback=lambda ok: self._on_add_done(ok),
                    error_callback=lambda exc: logger.error(f"添加好友异常: {exc}"),
                )

    def _on_add_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "好友请求已发送")
            self._load()
        else:
            QMessageBox.warning(self, "提示", "添加失败")

    def _on_show_friend_requests(self):
        dlg = FriendRequestsDialog(self.client_manager, self)
        dlg.exec()

    def _on_show_blacklist(self):
        dlg = BlacklistDialog(self.client_manager, self)
        dlg.exec()


class FriendRequestsDialog(QDialog):
    """好友申请列表弹窗"""

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.setWindowTitle("好友申请")
        self.setFixedSize(420, 520)
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none; background-color: transparent;")
        scroll.setWidget(self.list_widget)
        layout.addWidget(scroll)

        self.empty_label = QLabel("暂无好友申请")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px; padding: 32px 0;")
        self.list_layout.addWidget(self.empty_label)

        close_btn = QPushButton("关闭")
        close_btn.setFixedHeight(34)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['bg_elevated']};
                color: {COLORS['text']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

    def _load(self):
        run_async(
            self.client_manager.get_friend_requests(),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载好友申请失败: {exc}"),
        )

    def _on_loaded(self, requests):
        if not isValid(self):
            return
        # 清空旧项
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        for req in requests or []:
            row = self._build_request_row(req)
            self.list_layout.insertWidget(self.list_layout.count() - 1, row)

        self.empty_label.setVisible(not requests)

    def _build_request_row(self, req):
        row = QFrame()
        row.setFixedHeight(64)
        row.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border-radius: {RADIUS['sm']};
            }}
        """)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        name = req.friendNickName or f"用户{req.friendId}"
        avatar = AvatarLabel(name, req.friendHeadImage, size=40)
        layout.addWidget(avatar)

        info = QVBoxLayout()
        info.setSpacing(2)
        info.setContentsMargins(0, 0, 0, 0)
        name_label = QLabel(name)
        name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 14px; font-weight: 500;")
        info.addWidget(name_label)
        reason = req.applyReason or "请求添加你为好友"
        reason_label = QLabel(reason)
        reason_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        reason_label.setMaximumWidth(180)
        info.addWidget(reason_label)
        layout.addLayout(info, 1)

        status_text = {0: "待处理", 1: "已同意", 2: "已拒绝"}.get(req.status, "未知")
        if req.status == 0:
            agree_btn = QPushButton("同意")
            agree_btn.setFixedHeight(28)
            agree_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            agree_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {COLORS['primary']};
                    color: {COLORS['text_on_primary']};
                    border: none;
                    border-radius: {RADIUS['xs']};
                    padding: 0 12px;
                    font-size: 12px;
                }}
                QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
            """)
            agree_btn.clicked.connect(lambda _, r=req: self._approve(r))
            layout.addWidget(agree_btn)

            reject_btn = QPushButton("拒绝")
            reject_btn.setFixedHeight(28)
            reject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            reject_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: {COLORS['text_secondary']};
                    border: 1px solid {COLORS['border_strong']};
                    border-radius: {RADIUS['xs']};
                    padding: 0 12px;
                    font-size: 12px;
                }}
                QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
            """)
            reject_btn.clicked.connect(lambda _, r=req: self._reject(r))
            layout.addWidget(reject_btn)
        else:
            status_label = QLabel(status_text)
            status_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 12px;")
            layout.addWidget(status_label)

        return row

    def _approve(self, req):
        run_async(
            self.client_manager.approve_friend_request(req.id),
            callback=lambda ok: self._on_action_done(ok, "同意"),
            error_callback=lambda exc: logger.error(f"同意好友申请异常: {exc}"),
        )

    def _reject(self, req):
        run_async(
            self.client_manager.reject_friend_request(req.id),
            callback=lambda ok: self._on_action_done(ok, "拒绝"),
            error_callback=lambda exc: logger.error(f"拒绝好友申请异常: {exc}"),
        )

    def _on_action_done(self, ok: bool, action: str):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", f"{action}成功")
            self._load()
        else:
            QMessageBox.warning(self, "提示", f"{action}失败")


class BlacklistDialog(QDialog):
    """黑名单列表弹窗"""

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.setWindowTitle("黑名单")
        self.setFixedSize(420, 520)
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none; background-color: transparent;")
        scroll.setWidget(self.list_widget)
        layout.addWidget(scroll)

        self.empty_label = QLabel("暂无黑名单")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px; padding: 32px 0;")
        self.list_layout.addWidget(self.empty_label)

        close_btn = QPushButton("关闭")
        close_btn.setFixedHeight(34)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['bg_elevated']};
                color: {COLORS['text']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

    def _load(self):
        run_async(
            self.client_manager.get_blacklist(),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载黑名单失败: {exc}"),
        )

    def _on_loaded(self, items):
        if not isValid(self):
            return
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        for item in items or []:
            row = self._build_row(item)
            self.list_layout.insertWidget(self.list_layout.count() - 1, row)

        self.empty_label.setVisible(not items)

    def _build_row(self, item):
        row = QFrame()
        row.setFixedHeight(56)
        row.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border-radius: {RADIUS['sm']};
            }}
        """)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        name = item.nickName or item.userName or f"用户{item.userId}"
        avatar = AvatarLabel(name, item.headImageThumb or item.headImage, size=36)
        layout.addWidget(avatar)

        name_label = QLabel(name)
        name_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 14px; font-weight: 500;")
        layout.addWidget(name_label, 1)

        remove_btn = QPushButton("移除")
        remove_btn.setFixedHeight(28)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['xs']};
                padding: 0 12px;
                font-size: 12px;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        remove_btn.clicked.connect(lambda _, i=item: self._remove(i))
        layout.addWidget(remove_btn)

        return row

    def _remove(self, item):
        run_async(
            self.client_manager.remove_blacklist(item.userId),
            callback=lambda ok: self._on_action_done(ok, "移除"),
            error_callback=lambda exc: logger.error(f"移除黑名单异常: {exc}"),
        )

    def _on_action_done(self, ok: bool, action: str):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", f"{action}成功")
            self._load()
        else:
            QMessageBox.warning(self, "提示", f"{action}失败")
