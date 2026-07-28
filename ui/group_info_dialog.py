#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""群聊信息与管理弹窗"""

import logging
from typing import List, Optional, Set

from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextEdit, QScrollArea, QFrame, QMenu, QMessageBox,
    QCheckBox, QDialogButtonBox
)
from PySide6.QtCore import Qt, Signal, QTimer
from shiboken6 import isValid

from core.models import GroupInfo, GroupMember
from .styles import COLORS, FONTS, RADIUS
from .conversation_item import AvatarLabel
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _CheckFriendRow(QFrame):
    """邀请好友列表中的可勾选行"""

    def __init__(self, friend, parent=None):
        super().__init__(parent)
        self.friend = friend
        self.setFixedHeight(48)
        self.setStyleSheet(f"""
            _CheckFriendRow {{
                background-color: transparent;
                border-radius: {RADIUS['sm']};
            }}
            _CheckFriendRow:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(10)

        self.checkbox = QCheckBox(self)
        self.checkbox.setStyleSheet(f"color: {COLORS['text']};")
        layout.addWidget(self.checkbox)

        avatar = AvatarLabel(
            friend.display_name,
            getattr(friend, "headImageThumb", "") or getattr(friend, "headImage", "") or "",
            size=32,
            parent=self,
        )
        layout.addWidget(avatar)

        name = QLabel(friend.display_name)
        name.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']};")
        layout.addWidget(name)
        layout.addStretch(1)


class _MemberRow(QFrame):
    """群成员行"""

    def __init__(self, member: GroupMember, is_online: bool, parent=None):
        super().__init__(parent)
        self.member = member
        self.is_online = is_online
        self.setFixedHeight(52)
        self.setStyleSheet(f"""
            _MemberRow {{
                background-color: transparent;
                border-radius: {RADIUS['sm']};
            }}
            _MemberRow:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(10)

        avatar = AvatarLabel(
            member.display_name,
            member.headImageThumb or member.headImage or "",
            size=36,
            parent=self,
        )
        layout.addWidget(avatar)

        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        name = QLabel(member.display_name)
        name.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['body']}; font-weight: 500;")
        top.addWidget(name)

        roles = []
        if member.isOwner:
            roles.append("群主")
        elif member.isManager:
            roles.append("管理员")
        if member.isMuted:
            roles.append("禁言")
        if is_online:
            roles.append("在线")
        if roles:
            role_lbl = QLabel(" ".join(roles))
            role_lbl.setStyleSheet(
                f"color: {COLORS['primary']}; font-size: {FONTS['tiny']};"
                f"background-color: {COLORS['primary_dim']}; padding: 1px 5px; border-radius: {RADIUS['xs']};"
            )
            top.addWidget(role_lbl)
        top.addStretch(1)
        col.addLayout(top)
        layout.addLayout(col, 1)


class InviteFriendDialog(QDialog):
    """邀请好友进群弹窗"""

    def __init__(self, client_manager, group_id: int, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.group_id = group_id
        self.setWindowTitle("邀请好友进群")
        self.setFixedSize(360, 480)
        self._rows: List[_CheckFriendRow] = []
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        self.setStyleSheet(f"background-color: {COLORS['bg']}; font-family: {FONTS['family']};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none; background-color: transparent;")

        self.list_widget = QWidget()
        self.list_widget.setStyleSheet("background-color: transparent;")
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(4)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(self.list_widget)
        layout.addWidget(scroll, 1)

        self.empty_label = QLabel("没有可邀请的好友")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['caption']};")
        self.list_layout.addWidget(self.empty_label)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        btns.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                padding: 6px 16px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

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
        for row in self._rows:
            self.list_layout.removeWidget(row)
            row.deleteLater()
        self._rows = []

        self.empty_label.setVisible(not friends)
        for friend in friends or []:
            row = _CheckFriendRow(friend, self)
            self._rows.append(row)
            self.list_layout.addWidget(row)

    def _on_ok(self):
        ids = [row.friend.id for row in self._rows if row.checkbox.isChecked()]
        if not ids:
            self.reject()
            return
        run_async(
            self.client_manager.invite_to_group(self.group_id, ids),
            callback=lambda ok: self._on_invite_done(ok),
            error_callback=lambda exc: logger.error(f"邀请好友失败: {exc}"),
        )

    def _on_invite_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "邀请已发送")
            self.accept()
        else:
            QMessageBox.warning(self, "提示", "邀请发送失败")


class GroupInfoDialog(QDialog):
    """群聊信息与管理弹窗"""

    group_info_changed = Signal(int, str)  # group_id, new_name
    group_quit_or_deleted = Signal(int)  # group_id

    def __init__(self, client_manager, group_id: int, group_name: str = "", parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.group_id = group_id
        self.group_name = group_name
        self.my_user_id = client_manager.user_id or 0
        self.group_info: Optional[GroupInfo] = None
        self.members: List[GroupMember] = []
        self.online_ids: Set[int] = set()
        self._member_rows: List[_MemberRow] = []
        self.setWindowTitle("群聊信息")
        self.resize(520, 640)
        self.setMinimumSize(420, 480)
        self._setup_ui()
        self._load()

        # 定时自动刷新（每 5 秒）
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._load)
        self._refresh_timer.start(5000)

    def _setup_ui(self):
        self.setStyleSheet(f"background-color: {COLORS['bg_elevated']}; font-family: {FONTS['family']};")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部标题栏
        header = QWidget(self)
        header.setFixedHeight(56)
        header.setStyleSheet(f"background-color: {COLORS['bg_elevated']};")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 0, 20, 0)
        title = QLabel("群聊信息")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 18px; font-weight: 600;")
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.setFixedHeight(32)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 14px;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; color: {COLORS['text']}; }}
        """)
        close_btn.clicked.connect(self.accept)
        header_layout.addWidget(close_btn)
        root.addWidget(header)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        root.addWidget(sep)

        # 可滚动内容区
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none; background-color: transparent;")

        container = QWidget()
        container.setStyleSheet("background-color: transparent;")
        self.content_layout = QVBoxLayout(container)
        self.content_layout.setContentsMargins(20, 16, 20, 16)
        self.content_layout.setSpacing(16)
        self.content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        # 群头像与名称
        name_row = QHBoxLayout()
        name_row.setSpacing(12)
        self.avatar_label = AvatarLabel(self.group_name, "", size=56, parent=container)
        name_row.addWidget(self.avatar_label)
        name_col = QVBoxLayout()
        name_col.setSpacing(6)
        self.name_edit = QLineEdit(self.group_name)
        self.name_edit.setPlaceholderText("群名称")
        self.name_edit.setStyleSheet(f"""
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
        name_col.addWidget(self.name_edit)
        self.count_label = QLabel("成员: 加载中...")
        self.count_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['caption']};")
        name_col.addWidget(self.count_label)
        name_row.addLayout(name_col, 1)
        self.content_layout.addLayout(name_row)

        # 保存名称按钮
        self.save_name_btn = QPushButton("保存名称")
        self.save_name_btn.setFixedHeight(32)
        self.save_name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_name_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                padding: 0 14px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        self.save_name_btn.clicked.connect(self._on_save_name)
        self.content_layout.addWidget(self.save_name_btn, alignment=Qt.AlignmentFlag.AlignRight)

        # 群公告
        notice_title = QLabel("群公告")
        notice_title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        self.content_layout.addWidget(notice_title)
        self.notice_edit = QTextEdit()
        self.notice_edit.setPlaceholderText("暂无群公告")
        self.notice_edit.setFixedHeight(90)
        self.notice_edit.setStyleSheet(f"""
            QTextEdit {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 8px;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
            }}
            QTextEdit:focus {{ border-color: {COLORS['primary']}; }}
        """)
        self.content_layout.addWidget(self.notice_edit)
        self.save_notice_btn = QPushButton("保存公告")
        self.save_notice_btn.setFixedHeight(32)
        self.save_notice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_notice_btn.setStyleSheet(self.save_name_btn.styleSheet())
        self.save_notice_btn.clicked.connect(self._on_save_notice)
        self.content_layout.addWidget(self.save_notice_btn, alignment=Qt.AlignmentFlag.AlignRight)

        # 群设置开关
        settings_title = QLabel("群设置")
        settings_title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        self.content_layout.addWidget(settings_title)
        toggles = QHBoxLayout()
        toggles.setSpacing(10)
        self.mute_all_btn = self._make_toggle_btn("全员禁言")
        self.allow_invite_btn = self._make_toggle_btn("允许邀请")
        self.allow_share_card_btn = self._make_toggle_btn("允许分享名片")
        toggles.addWidget(self.mute_all_btn)
        toggles.addWidget(self.allow_invite_btn)
        toggles.addWidget(self.allow_share_card_btn)
        toggles.addStretch(1)
        self.content_layout.addLayout(toggles)
        # 开关事件只绑定一次
        self.mute_all_btn.clicked.connect(self._on_toggle_mute_all)
        self.allow_invite_btn.clicked.connect(self._on_toggle_allow_invite)
        self.allow_share_card_btn.clicked.connect(self._on_toggle_allow_share_card)

        # 操作按钮
        actions_title = QLabel("群操作")
        actions_title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        self.content_layout.addWidget(actions_title)
        actions = QHBoxLayout()
        actions.setSpacing(10)

        self.invite_btn = self._make_action_btn("邀请好友")
        self.invite_btn.clicked.connect(self._on_invite)
        actions.addWidget(self.invite_btn)

        self.qrcode_btn = self._make_action_btn("复制二维码")
        self.qrcode_btn.clicked.connect(self._on_copy_qrcode)
        actions.addWidget(self.qrcode_btn)

        self.card_btn = self._make_action_btn("复制名片")
        self.card_btn.clicked.connect(self._on_copy_card)
        actions.addWidget(self.card_btn)

        self.quit_delete_btn = self._make_action_btn("退出群聊", danger=False)
        self.quit_delete_btn.clicked.connect(self._on_quit_or_delete)
        actions.addWidget(self.quit_delete_btn)
        actions.addStretch(1)
        self.content_layout.addLayout(actions)

        # 成员搜索
        members_title = QLabel("群成员")
        members_title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        self.content_layout.addWidget(members_title)
        self.member_search = QLineEdit()
        self.member_search.setPlaceholderText("搜索成员")
        self.member_search.setFixedHeight(34)
        self.member_search.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 10px;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
            }}
            QLineEdit:focus {{ border-color: {COLORS['primary']}; }}
        """)
        self.member_search.textChanged.connect(self._filter_members)
        self.content_layout.addWidget(self.member_search)

        # 成员列表
        self.members_widget = QWidget()
        self.members_widget.setStyleSheet("background-color: transparent;")
        self.members_layout = QVBoxLayout(self.members_widget)
        self.members_layout.setContentsMargins(0, 0, 0, 0)
        self.members_layout.setSpacing(2)
        self.members_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.content_layout.addWidget(self.members_widget, 1)

        scroll.setWidget(container)
        root.addWidget(scroll, 1)

    def _make_toggle_btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setFixedHeight(32)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['bg_input']};
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 12px;
                font-weight: 500;
            }}
            QPushButton:checked {{
                background-color: {COLORS['primary_dim']};
                color: {COLORS['primary']};
                border-color: {COLORS['primary']};
            }}
        """)
        return btn

    def _make_action_btn(self, text: str, danger: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setFixedHeight(32)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        color = COLORS['danger'] if danger else COLORS['primary']
        hover = COLORS['danger'] if danger else COLORS['primary_hover']
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {color};
                border: 1px solid {color};
                border-radius: {RADIUS['sm']};
                padding: 0 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {color}33;
            }}
        """)
        return btn

    def _load(self):
        run_async(
            self._fetch_all(),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载群信息失败: {exc}"),
        )

    async def _fetch_all(self):
        group_info = await self.client_manager.find_group(self.group_id)
        members = await self.client_manager.get_group_members(self.group_id)
        online_ids = await self.client_manager.get_group_online_members(self.group_id)
        return group_info, members, set(online_ids or [])

    def _on_loaded(self, result):
        if not isValid(self):
            return
        group_info, members, online_ids = result
        self.group_info = group_info
        self.members = members or []
        self.online_ids = online_ids or set()

        if group_info:
            self.group_name = group_info.display_name or self.group_name
            self.name_edit.setText(group_info.name or "")
            self.notice_edit.setPlainText(group_info.notice or "")
            self.avatar_label._name = self.group_name
            self.avatar_label._draw_placeholder()
            if group_info.headImageThumb or group_info.headImage:
                self.avatar_label._load_url(group_info.headImageThumb or group_info.headImage)
            self.count_label.setText(f"成员: {len(self.members)} 人")

            self.mute_all_btn.setChecked(bool(group_info.isAllMuted))
            self.allow_invite_btn.setChecked(bool(getattr(group_info, "isAllowInvite", True)))
            self.allow_share_card_btn.setChecked(bool(getattr(group_info, "isAllowShareCard", True)))
        else:
            self.count_label.setText(f"成员: {len(self.members)} 人")

        self._refresh_members_ui()
        self._update_permissions()

    def _update_permissions(self):
        can_manage = self._is_owner() or self._is_manager()
        self.save_name_btn.setVisible(can_manage)
        self.save_notice_btn.setVisible(can_manage)
        self.mute_all_btn.setEnabled(can_manage)
        self.allow_invite_btn.setEnabled(can_manage)
        self.allow_share_card_btn.setEnabled(can_manage)

        is_owner = self._is_owner()
        self.quit_delete_btn.setText("解散群聊" if is_owner else "退出群聊")
        # 更新按钮样式：解散用危险色
        if is_owner:
            self.quit_delete_btn.setStyleSheet(self._make_action_btn("解散群聊", danger=True).styleSheet())
        else:
            self.quit_delete_btn.setStyleSheet(self._make_action_btn("退出群聊", danger=False).styleSheet())



    def _is_owner(self) -> bool:
        if self.group_info and self.group_info.ownerId:
            return self.group_info.ownerId == self.my_user_id
        for m in self.members:
            if m.isOwner and m.userId == self.my_user_id:
                return True
        return False

    def _is_manager(self) -> bool:
        for m in self.members:
            if m.userId == self.my_user_id and m.isManager:
                return True
        return False

    def _can_manage_member(self, member: GroupMember) -> bool:
        if member.userId == self.my_user_id:
            return False
        if member.isOwner:
            return False
        if self._is_owner():
            return True
        if self._is_manager() and not member.isManager:
            return True
        return False

    def _refresh_members_ui(self):
        for row in self._member_rows:
            self.members_layout.removeWidget(row)
            row.deleteLater()
        self._member_rows = []

        keyword = (self.member_search.text() or "").lower()
        for member in self.members:
            if keyword and keyword not in member.display_name.lower():
                continue
            is_online = member.userId in self.online_ids
            row = _MemberRow(member, is_online, self.members_widget)
            row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            row.customContextMenuRequested.connect(lambda pos, r=row: self._show_member_menu(r, pos))
            self._member_rows.append(row)
            self.members_layout.addWidget(row)

    def _filter_members(self):
        self._refresh_members_ui()

    def _show_member_menu(self, row: _MemberRow, pos):
        member = row.member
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
            QMenu::item:selected {{ background-color: {COLORS['bg_hover']}; }}
        """)

        if self._is_owner() and member.userId != self.my_user_id:
            if member.isManager:
                act = menu.addAction("取消管理员")
                act.triggered.connect(lambda: self._do_manager(member.userId, False))
            else:
                act = menu.addAction("设为管理员")
                act.triggered.connect(lambda: self._do_manager(member.userId, True))

        if self._can_manage_member(member):
            if member.isMuted:
                act = menu.addAction("取消禁言")
                act.triggered.connect(lambda: self._do_mute(member.userId, False))
            else:
                act = menu.addAction("禁言")
                act.triggered.connect(lambda: self._do_mute(member.userId, True))

            act = menu.addAction("移出群聊")
            act.triggered.connect(lambda: self._do_remove(member.userId))

        if menu.isEmpty():
            return
        menu.exec(row.mapToGlobal(pos))

    def _do_manager(self, user_id: int, add: bool):
        if add:
            run_async(
                self.client_manager.add_group_manager(self.group_id, user_id),
                callback=lambda ok: self._on_action_done(ok, "设为管理员"),
                error_callback=lambda exc: logger.error(f"设为管理员异常: {exc}"),
            )
        else:
            run_async(
                self.client_manager.remove_group_manager(self.group_id, user_id),
                callback=lambda ok: self._on_action_done(ok, "取消管理员"),
                error_callback=lambda exc: logger.error(f"取消管理员异常: {exc}"),
            )

    def _do_mute(self, user_id: int, muted: bool):
        run_async(
            self.client_manager.set_member_muted(self.group_id, user_id, muted),
            callback=lambda ok: self._on_action_done(ok, "禁言设置"),
            error_callback=lambda exc: logger.error(f"成员禁言异常: {exc}"),
        )

    def _do_remove(self, user_id: int):
        reply = QMessageBox.question(
            self, "确认", "确定将该成员移出群聊？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        run_async(
            self.client_manager.remove_group_member(self.group_id, user_id),
            callback=lambda ok: self._on_action_done(ok, "移出群聊"),
            error_callback=lambda exc: logger.error(f"移出群成员异常: {exc}"),
        )

    def _on_action_done(self, ok: bool, action: str):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", f"{action}成功")
            self._load()
        else:
            QMessageBox.warning(self, "提示", f"{action}失败")

    def _on_save_name(self):
        name = self.name_edit.text().strip()
        if not name:
            return
        run_async(
            self.client_manager.modify_group_info(self.group_id, {"name": name}),
            callback=lambda ok: self._on_save_done(ok, name),
            error_callback=lambda exc: logger.error(f"修改群名称异常: {exc}"),
        )

    def _on_save_notice(self):
        notice = self.notice_edit.toPlainText().strip()
        run_async(
            self.client_manager.modify_group_info(self.group_id, {"notice": notice}),
            callback=lambda ok: self._on_save_done(ok, None),
            error_callback=lambda exc: logger.error(f"修改群公告异常: {exc}"),
        )

    def _on_save_done(self, ok: bool, new_name: Optional[str]):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", "保存成功")
            if new_name:
                self.group_name = new_name
                self.group_info_changed.emit(self.group_id, new_name)
            self._load()
        else:
            QMessageBox.warning(self, "提示", "保存失败")

    def _on_toggle_mute_all(self, checked: bool):
        run_async(
            self.client_manager.set_group_muted(self.group_id, checked),
            callback=lambda ok: self._on_toggle_done(ok, "全员禁言"),
            error_callback=lambda exc: logger.error(f"全员禁言异常: {exc}"),
        )

    def _on_toggle_allow_invite(self, checked: bool):
        run_async(
            self.client_manager.set_group_allow_invite(self.group_id, checked),
            callback=lambda ok: self._on_toggle_done(ok, "允许邀请"),
            error_callback=lambda exc: logger.error(f"允许邀请异常: {exc}"),
        )

    def _on_toggle_allow_share_card(self, checked: bool):
        run_async(
            self.client_manager.set_group_allow_share_card(self.group_id, checked),
            callback=lambda ok: self._on_toggle_done(ok, "允许分享名片"),
            error_callback=lambda exc: logger.error(f"允许分享名片异常: {exc}"),
        )

    def _on_toggle_done(self, ok: bool, action: str):
        if not isValid(self):
            return
        if not ok:
            QMessageBox.warning(self, "提示", f"{action}设置失败")
            self._load()

    def _on_invite(self):
        dlg = InviteFriendDialog(self.client_manager, self.group_id, self)
        dlg.exec()

    def _on_copy_qrcode(self):
        run_async(
            self.client_manager.get_group_qrcode_token(self.group_id),
            callback=lambda token: self._do_copy(token, "群二维码"),
            error_callback=lambda exc: logger.error(f"获取群二维码异常: {exc}"),
        )

    def _on_copy_card(self):
        run_async(
            self.client_manager.get_group_card_token(self.group_id),
            callback=lambda token: self._do_copy(token, "群名片"),
            error_callback=lambda exc: logger.error(f"获取群名片异常: {exc}"),
        )

    def _do_copy(self, token, category: str = ""):
        if not isValid(self):
            return
        if token:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(str(token))
            label = f"{category} " if category else ""
            QMessageBox.information(self, "提示", f"{label}Token 已复制到剪贴板")
        else:
            QMessageBox.warning(self, "提示", "获取 Token 失败")

    def _on_quit_or_delete(self):
        if self._is_owner():
            reply = QMessageBox.question(
                self, "确认", "确定解散该群聊？此操作不可恢复。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            run_async(
                self.client_manager.delete_group(self.group_id),
                callback=lambda ok: self._on_quit_delete_done(ok, "解散群聊"),
                error_callback=lambda exc: logger.error(f"解散群聊异常: {exc}"),
            )
        else:
            reply = QMessageBox.question(
                self, "确认", "确定退出该群聊？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            run_async(
                self.client_manager.quit_group(self.group_id),
                callback=lambda ok: self._on_quit_delete_done(ok, "退出群聊"),
                error_callback=lambda exc: logger.error(f"退出群聊异常: {exc}"),
            )

    def _on_quit_delete_done(self, ok: bool, action: str):
        if not isValid(self):
            return
        if ok:
            QMessageBox.information(self, "提示", f"{action}成功")
            self.group_quit_or_deleted.emit(self.group_id)
            self.accept()
        else:
            QMessageBox.warning(self, "提示", f"{action}失败")

    def closeEvent(self, event):
        if hasattr(self, "_refresh_timer") and self._refresh_timer:
            self._refresh_timer.stop()
        super().closeEvent(event)
