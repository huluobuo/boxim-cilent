#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 主窗口（深色三栏布局，参考 box-im-master Home.vue）"""

import json
import logging
import os
from datetime import datetime
from typing import Optional, List, Dict

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QScrollArea, QStackedWidget, QSizePolicy,
    QApplication, QMessageBox, QLineEdit, QDialog, QTextEdit,
    QDialogButtonBox
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QFont, QColor, QPainter, QIcon, QPixmap
from shiboken6 import isValid

from collections import deque

from core.client import ClientManager
from core.enums import MessageType, MessageStatus
from core.models import Message, _as_int, GroupInfo
from notifications.notifier import Notifier
from .styles import COLORS, FONTS, RADIUS, SHADOW
from .chat_widget import ChatWidget, MessageBubble
from .contacts_page import ContactsPage
from .groups_page import GroupsPage
from .settings_page import SettingsPage
from .conversation_item import ConversationItem
from .group_info_dialog import GroupInfoDialog
from .message_search_dialog import MessageSearchDialog
from .rtc_dialog import RTCPrivateDialog, RTCGroupDialog
from .forward_dialog import ForwardDialog
from .async_helper import run_async

logger = logging.getLogger(__name__)


def _ui_callback(func):
    """装饰异步回调：在主线程执行前检查窗口是否已被销毁"""
    def wrapper(self, *args, **kwargs):
        if not isValid(self):
            return
        return func(self, *args, **kwargs)
    return wrapper


class IconButton(QPushButton):
    """左侧导航图标按钮"""

    def __init__(self, text: str, tooltip: str = "", parent=None):
        super().__init__(text, parent)
        self.setFixedSize(48, 48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self._active = False
        self._apply_style()

    def set_active(self, active: bool):
        self._active = active
        self._apply_style()

    def _apply_style(self):
        if self._active:
            color = COLORS['text']
            border = f"border-left: 3px solid {COLORS['primary']};"
        else:
            color = COLORS['text_secondary']
            border = "border-left: 3px solid transparent;"
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {color};
                border: none;
                {border}
                border-radius: 0px;
                font-size: 18px;
                font-weight: 500;
                padding-left: 3px;
            }}
            QPushButton:hover {{
                color: {COLORS['text']};
                background-color: {COLORS['bg_hover']};
            }}
        """)


class ConsoleHandler(logging.Handler):
    """内存日志处理器，保存最近日志供控制台查看"""

    new_record = Signal(str)

    def __init__(self, capacity: int = 500):
        super().__init__()
        self.capacity = capacity
        self.records: deque = deque(maxlen=capacity)
        self.setFormatter(logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%H:%M:%S",
        ))

    def emit(self, record: logging.LogRecord):
        try:
            text = self.format(record)
            self.records.append(text)
            self.new_record.emit(text)
        except Exception:
            pass


class ConsoleDialog(QDialog):
    """控制台日志查看窗口"""

    def __init__(self, handler: ConsoleHandler, parent=None):
        super().__init__(parent)
        self.setWindowTitle("控制台")
        self.resize(800, 500)
        self.setStyleSheet(f"background-color: {COLORS['bg']};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setStyleSheet(f"""
            QTextEdit {{
                background-color: {COLORS['bg_sidebar']};
                color: {COLORS['text']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                font-family: Consolas, monospace;
                font-size: {FONTS['small']};
            }}
        """)
        layout.addWidget(self.text)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        clear_btn = btns.addButton("清空", QDialogButtonBox.ButtonRole.ActionRole)
        clear_btn.clicked.connect(self.text.clear)
        layout.addWidget(btns)

        self._handler = handler
        self.text.setPlainText("\n".join(handler.records))
        handler.new_record.connect(self._append)

    def _append(self, text: str):
        self.text.append(text)


class MainWindow(QMainWindow):
    """主窗口"""

    logout_requested = Signal()
    _private_message_received = Signal(dict)
    _group_message_received = Signal(dict)

    def __init__(self, client_manager: ClientManager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._conversations: Dict[str, ConversationItem] = {}
        self._current_chat_key: Optional[str] = None
        self._load_seq: int = 0
        self._online_status: Dict[int, bool] = {}
        self._notifier = Notifier()
        self._log_handler = ConsoleHandler()
        logging.getLogger().addHandler(self._log_handler)
        self._setup_ui()
        self._setup_connections()
        self._setup_heartbeat()
        self._update_self_avatar()
        self._load_initial_data()

    def _setup_ui(self):
        self.setWindowTitle("BoxIM")
        self.resize(1280, 800)
        self.setStyleSheet(f"background-color: {COLORS['bg']}; font-family: {FONTS['family']};")

        root = QWidget()
        root.setStyleSheet(f"background-color: {COLORS['bg']};")
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ===== 左侧导航栏 =====
        sidebar = QWidget()
        sidebar.setFixedWidth(64)
        sidebar.setStyleSheet(f"background-color: {COLORS['bg_sidebar']};")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(8, 16, 8, 16)
        sidebar_layout.setSpacing(8)
        sidebar_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # 当前用户头像占位（点击打开设置）
        self.user_avatar = QLabel("我")
        self.user_avatar.setFixedSize(40, 40)
        self.user_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.user_avatar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.user_avatar.setStyleSheet(f"""
            background-color: {COLORS['primary']};
            color: {COLORS['text_on_primary']};
            border-radius: {RADIUS['avatar']};
            font-size: 14px;
            font-weight: 600;
        """)
        self.user_avatar.mousePressEvent = lambda e: self._on_show_settings() if e.button() == Qt.MouseButton.LeftButton else None
        sidebar_layout.addWidget(self.user_avatar)
        sidebar_layout.addSpacing(20)

        self.btn_chat = IconButton("✉", "聊天")
        self.btn_contacts = IconButton("☺", "联系人")
        self.btn_groups = IconButton("☰", "群组")
        self.btn_favorites = IconButton("★", "收藏")
        sidebar_layout.addWidget(self.btn_chat)
        sidebar_layout.addWidget(self.btn_contacts)
        sidebar_layout.addWidget(self.btn_groups)
        sidebar_layout.addWidget(self.btn_favorites)
        sidebar_layout.addStretch(1)

        self.btn_console = IconButton("⚙", "控制台")
        sidebar_layout.addWidget(self.btn_console)

        self.btn_logout = IconButton("↵", "退出登录")
        sidebar_layout.addWidget(self.btn_logout)

        main_layout.addWidget(sidebar)

        # ===== 中间会话列表 =====
        self.conv_panel = QWidget()
        self.conv_panel.setFixedWidth(300)
        self.conv_panel.setStyleSheet(f"background-color: {COLORS['bg_list']};")
        conv_layout = QVBoxLayout(self.conv_panel)
        conv_layout.setContentsMargins(0, 0, 0, 0)
        conv_layout.setSpacing(0)

        header = QWidget()
        header.setStyleSheet(f"background-color: {COLORS['bg_list']};")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(16, 16, 16, 12)
        header_layout.setSpacing(10)
        title = QLabel("消息")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 18px; font-weight: 600;")
        header_layout.addWidget(title)

        # 筛选标签：全部 / 未读 / @我
        self._filter_mode = "all"
        self._unread_counts: Dict[str, int] = {}
        self._at_counts: Dict[str, int] = {}
        self._max_seq_nos: Dict[str, int] = {}
        tab_layout = QHBoxLayout()
        tab_layout.setSpacing(16)
        tab_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self._tab_all = self._make_filter_tab("全部", "all")
        self._tab_unread = self._make_filter_tab("未读", "unread")
        self._tab_at = self._make_filter_tab("@我", "at")
        tab_layout.addWidget(self._tab_all)
        tab_layout.addWidget(self._tab_unread)
        tab_layout.addWidget(self._tab_at)
        tab_layout.addStretch(1)
        header_layout.addLayout(tab_layout)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索")
        self.search_input.setFixedHeight(34)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 0 12px;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
            }}
            QLineEdit:focus {{ border-color: {COLORS['primary']}; }}
        """)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        header_layout.addWidget(self.search_input)
        conv_layout.addWidget(header)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        conv_layout.addWidget(sep)

        self.conv_scroll = QScrollArea()
        self.conv_scroll.setWidgetResizable(True)
        self.conv_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.conv_scroll.setStyleSheet("""
            QScrollArea { border: none; background-color: transparent; }
            QScrollBar:vertical { background-color: transparent; width: 6px; }
            QScrollBar::handle:vertical { background-color: #202225; border-radius: 3px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)
        self.conv_list_widget = QWidget()
        self.conv_list_widget.setStyleSheet("background-color: transparent;")
        self.conv_list_layout = QVBoxLayout(self.conv_list_widget)
        self.conv_list_layout.setContentsMargins(8, 6, 8, 6)
        self.conv_list_layout.setSpacing(4)
        self.conv_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.conv_scroll.setWidget(self.conv_list_widget)
        conv_layout.addWidget(self.conv_scroll, 1)

        self.conv_empty_label = QLabel("暂无会话")
        self.conv_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.conv_empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['caption']}; padding: 32px 0;")
        self.conv_empty_label.hide()
        self.conv_list_layout.addWidget(self.conv_empty_label)

        main_layout.addWidget(self.conv_panel)

        # ===== 右侧内容区 =====
        right_container = QWidget()
        right_container.setStyleSheet(f"background-color: {COLORS['bg']};")
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.content_stack = QStackedWidget()
        self.content_stack.setStyleSheet("background-color: transparent;")

        self.chat_widget = ChatWidget(self.client_manager)
        self.content_stack.addWidget(self.chat_widget)

        self.contacts_page = ContactsPage(self.client_manager)
        self.contacts_page.chat_requested.connect(self._on_conversation_clicked)
        self.content_stack.addWidget(self.contacts_page)

        self.groups_page = GroupsPage(self.client_manager)
        self.groups_page.chat_requested.connect(self._on_conversation_clicked)
        self.content_stack.addWidget(self.groups_page)

        self.favorites_page = FavoritesPage(self.client_manager)
        self.content_stack.addWidget(self.favorites_page)

        self.settings_page = SettingsPage(self.client_manager)
        self.settings_page.profile_saved.connect(self._on_profile_saved)
        self.content_stack.addWidget(self.settings_page)

        right_layout.addWidget(self.content_stack, 1)
        main_layout.addWidget(right_container, 1)

        self.btn_chat.set_active(True)

    def _make_filter_tab(self, text: str, mode: str) -> QLabel:
        lbl = QLabel(f"{text} 0")
        lbl.setProperty("mode", mode)
        lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        lbl.setStyleSheet(self._filter_tab_style(False))
        lbl.mousePressEvent = lambda e, m=mode: self._set_filter(m) if e.button() == Qt.MouseButton.LeftButton else None
        return lbl

    def _filter_tab_style(self, active: bool) -> str:
        color = COLORS['primary'] if active else COLORS['text_secondary']
        weight = "600" if active else "500"
        return f"color: {color}; font-size: {FONTS['small']}; font-weight: {weight};"

    def _set_filter(self, mode: str):
        self._filter_mode = mode
        self._update_filter_tabs()
        self._apply_filter()
        self._update_empty_state()

    def _update_filter_tabs(self):
        total = len(self._conversations)
        unread = sum(c for c in self._unread_counts.values() if c > 0)
        at = sum(c for c in self._at_counts.values() if c > 0)
        self._tab_all.setText(f"全部 {total if total < 100 else '99+'}")
        self._tab_unread.setText(f"未读 {unread if unread < 100 else '99+'}")
        self._tab_at.setText(f"@我 {at if at < 100 else '99+'}")
        for lbl in (self._tab_all, self._tab_unread, self._tab_at):
            lbl.setStyleSheet(self._filter_tab_style(lbl.property("mode") == self._filter_mode))

    def _apply_filter(self):
        keyword = (self.search_input.text() or "").lower()
        for key, item in self._conversations.items():
            visible = True
            if self._filter_mode == "unread":
                visible = self._unread_counts.get(key, 0) > 0
            elif self._filter_mode == "at":
                visible = self._at_counts.get(key, 0) > 0
            if visible and keyword:
                visible = keyword in item.chat_name.lower()
            item.setVisible(visible)

    def _setup_connections(self):
        self.btn_chat.clicked.connect(lambda: self._switch_page(0, self.btn_chat))
        self.btn_contacts.clicked.connect(lambda: self._switch_page(1, self.btn_contacts))
        self.btn_groups.clicked.connect(lambda: self._switch_page(2, self.btn_groups))
        self.btn_favorites.clicked.connect(self._on_show_favorites)
        self.btn_console.clicked.connect(self._on_show_console)
        self.btn_logout.clicked.connect(self._on_logout)

        self.chat_widget.send_message.connect(self._on_send_message_with_meta)
        self.chat_widget.send_image.connect(self._on_send_image)
        self.chat_widget.send_file.connect(self._on_send_file)
        self.chat_widget.send_audio.connect(self._on_send_audio)
        self.chat_widget.send_sticker.connect(self._on_send_sticker)
        self.chat_widget.recall_message.connect(self._on_recall_message)
        self.chat_widget.delete_message.connect(self._on_delete_message)
        self.chat_widget.favorite_message.connect(self._on_favorite_message)
        self.chat_widget.forward_message.connect(self._on_forward_message)
        self.chat_widget.search_requested.connect(self._on_search_messages)
        self.chat_widget.group_info_requested.connect(self._on_show_group_info)
        self.chat_widget.load_more_requested.connect(self._on_load_more_history)
        self.chat_widget.private_call_requested.connect(self._on_private_call_requested)
        self.chat_widget.group_call_requested.connect(self._on_group_call_requested)
        self.chat_widget.show_favorites_requested.connect(self._on_show_favorites)
        self.chat_widget.show_readed_requested.connect(self._on_show_readed)

        self._private_message_received.connect(self._on_private_message_received)
        self._group_message_received.connect(self._on_group_message_received)

        # 通过 ClientManager 注册消息处理器，重连后自动恢复
        self.client_manager.on_private_message(self._on_ws_private_message)
        self.client_manager.on_group_message(self._on_ws_group_message)

    def _setup_heartbeat(self):
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.timeout.connect(self._send_heartbeat)
        self._heartbeat_timer.start(20000)

    def _send_heartbeat(self):
        if self.client_manager.ws and self.client_manager.ws.is_connected:
            run_async(self.client_manager.ws.send_heartbeat())

    def _load_initial_data(self):
        self._load_conversations()

    async def _fetch_conversations(self):
        friends = await self.client_manager.get_friend_list()
        groups = await self.client_manager.get_group_list()
        return friends, groups

    @_ui_callback
    def _on_conversations_loaded(self, result):
        friends, groups = result
        try:
            for friend in friends:
                name = friend.display_name
                self._online_status[friend.id] = bool(friend.online)
                self._add_conversation(
                    chat_id=friend.id,
                    chat_name=name,
                    is_group=False,
                    avatar_text=name,
                    avatar_url=friend.headImageThumb or friend.headImage or "",
                    last_message="",
                    last_time="",
                    unread_count=0,
                    is_top=friend.isTop,
                    is_dnd=friend.isDnd,
                )
            for group in groups:
                name = group.display_name
                self._add_conversation(
                    chat_id=group.id,
                    chat_name=name,
                    is_group=True,
                    avatar_text=name,
                    avatar_url=group.headImageThumb or group.headImage or "",
                    last_message="",
                    last_time="",
                    unread_count=0,
                    is_top=group.isTop,
                    is_dnd=group.isDnd,
                )
            self._sort_conversations()
            self._update_filter_tabs()
            self._update_empty_state()
            logger.info(f"加载会话列表完成: {len(friends)}个好友, {len(groups)}个群组")
            self._load_offline_messages()
        except Exception as exc:
            logger.error(f"加载会话列表失败: {exc}")

    def _load_conversations(self):
        run_async(
            self._fetch_conversations(),
            callback=self._on_conversations_loaded,
            error_callback=lambda exc: logger.error(f"加载会话列表失败: {exc}"),
        )

    def _load_offline_messages(self):
        cache = getattr(self.client_manager, "offline_cache", None)
        if not cache:
            return
        min_private_id = cache.get_last_private_message_id()
        min_group_id = cache.get_last_group_message_id()
        run_async(
            self._fetch_offline_messages(min_private_id, min_group_id),
            callback=self._on_offline_messages_loaded,
            error_callback=lambda exc: logger.error(f"拉取离线消息失败: {exc}"),
        )

    async def _fetch_offline_messages(self, min_private_id: int, min_group_id: int):
        private_msgs = await self.client_manager.load_offline_private_messages(min_private_id)
        group_msgs = await self.client_manager.load_offline_group_messages(min_group_id)
        return private_msgs, group_msgs

    @_ui_callback
    def _on_offline_messages_loaded(self, result):
        try:
            private_msgs, group_msgs = result
            cache = self.client_manager.offline_cache
            max_private_id = cache.get_last_private_message_id()
            max_group_id = cache.get_last_group_message_id()
            stats: Dict[str, Dict] = {}

            def _ensure_stats(key: str):
                if key not in stats:
                    stats[key] = {"last_msg": None, "unread": 0, "at": 0}

            for msg in private_msgs or []:
                if not msg.id:
                    continue
                max_private_id = max(max_private_id, int(msg.id))
                is_mine = msg.send_id == self.client_manager.user_id
                friend_id = msg.recv_id if is_mine else msg.send_id
                key = f"p_{friend_id}"
                _ensure_stats(key)
                stats[key]["last_msg"] = msg
                self._max_seq_nos[key] = max(self._max_seq_nos.get(key, 0), int(msg.seq_no or 0))
                if self._should_count_unread(msg, is_mine):
                    stats[key]["unread"] += 1
                if self._should_count_at(msg, is_mine):
                    stats[key]["at"] += 1

            for msg in group_msgs or []:
                if not msg.id:
                    continue
                max_group_id = max(max_group_id, int(msg.id))
                is_mine = msg.send_id == self.client_manager.user_id
                key = f"g_{msg.group_id}"
                _ensure_stats(key)
                stats[key]["last_msg"] = msg
                self._max_seq_nos[key] = max(self._max_seq_nos.get(key, 0), int(msg.seq_no or 0))
                if self._should_count_unread(msg, is_mine):
                    stats[key]["unread"] += 1
                if self._should_count_at(msg, is_mine):
                    stats[key]["at"] += 1

            for key, s in stats.items():
                item = self._conversations.get(key)
                if not item or not s["last_msg"]:
                    continue
                last_msg = s["last_msg"]
                item.set_last_message(last_msg.preview(), str(last_msg.send_time or ""))
                if s["unread"] > 0:
                    self._unread_counts[key] = self._unread_counts.get(key, 0) + s["unread"]
                    item.set_unread_count(self._unread_counts[key])
                if s["at"] > 0:
                    self._at_counts[key] = self._at_counts.get(key, 0) + s["at"]

            cache.update_last_private_message_id(max_private_id)
            cache.update_last_group_message_id(max_group_id)
            self._sort_conversations_by_time()
            self._update_filter_tabs()
            self._apply_filter()
            self._update_empty_state()
            total = len(private_msgs or []) + len(group_msgs or [])
            logger.info(f"离线消息处理完成: 私聊{len(private_msgs or [])}条, 群聊{len(group_msgs or [])}条")
        except Exception as exc:
            logger.error(f"处理离线消息失败: {exc}")

    def _should_count_unread(self, msg: Message, is_mine: bool) -> bool:
        if is_mine:
            return False
        if msg.status in (MessageStatus.READED, MessageStatus.RECALL):
            return False
        if msg.type in (MessageType.RECALL, MessageType.TIP_TEXT, MessageType.SYSTEM):
            return False
        return True

    def _should_count_at(self, msg: Message, is_mine: bool) -> bool:
        if is_mine:
            return False
        if msg.status in (MessageStatus.READED, MessageStatus.RECALL):
            return False
        user_id = self.client_manager.user_id
        at_ids = getattr(msg, "at_user_ids", []) or []
        return user_id in at_ids or -1 in at_ids

    def _sort_conversations_by_time(self):
        """按置顶+最后消息时间排序"""
        items = []
        for i in range(self.conv_list_layout.count()):
            w = self.conv_list_layout.itemAt(i).widget()
            if isinstance(w, ConversationItem):
                items.append(w)
        for w in items:
            self.conv_list_layout.removeWidget(w)
        def _sort_key(w: ConversationItem):
            return (not w._is_top, -(self._last_message_time_ms(w)))
        items.sort(key=_sort_key)
        for w in items:
            self.conv_list_layout.insertWidget(self.conv_list_layout.count() - 1, w)

    def _last_message_time_ms(self, item: ConversationItem) -> int:
        return getattr(item, "_last_time_ms", 0)

    def _update_empty_state(self):
        has = any(
            isinstance(self.conv_list_layout.itemAt(i).widget(), ConversationItem)
            and self.conv_list_layout.itemAt(i).widget().isVisible()
            for i in range(self.conv_list_layout.count())
        )
        self.conv_empty_label.setVisible(not has)

    def _add_conversation(self, chat_id: int, chat_name: str, is_group: bool,
                          avatar_text: str = "", avatar_url: str = "",
                          last_message: str = "", last_time: str = "",
                          unread_count: int = 0, is_top: bool = False,
                          is_dnd: bool = False):
        key = f"{'g' if is_group else 'p'}_{chat_id}"
        if key in self._conversations:
            return
        item = ConversationItem(
            chat_id=chat_id,
            chat_name=chat_name,
            is_group=is_group,
            avatar_text=avatar_text,
            avatar_url=avatar_url,
            last_message=last_message,
            last_time=last_time,
            unread_count=unread_count,
            is_top=is_top,
            is_dnd=is_dnd,
        )
        self._unread_counts[key] = unread_count
        self._at_counts[key] = 0
        item.clicked.connect(self._on_conversation_clicked)
        item.top_toggled.connect(self._on_conversation_top_toggled)
        item.dnd_toggled.connect(self._on_conversation_dnd_toggled)
        self._conversations[key] = item
        self.conv_list_layout.insertWidget(self.conv_list_layout.count() - 1, item)
        self._update_filter_tabs()

    def _on_search_text_changed(self, text: str):
        self._apply_filter()
        self._update_empty_state()

    @_ui_callback
    def _on_conversation_top_toggled(self, chat_id: int, chat_name: str, is_group: bool, is_top: bool):
        key = f"{'g' if is_group else 'p'}_{chat_id}"
        item = self._conversations.get(key)
        if item:
            item.set_top(is_top)
        if is_group:
            coro = self.client_manager.set_group_top(chat_id, is_top)
        else:
            coro = self.client_manager.set_friend_top(chat_id, is_top)
        run_async(
            coro,
            callback=lambda ok: self._on_top_dnd_done(ok, "置顶" if is_top else "取消置顶"),
            error_callback=lambda exc: logger.error(f"置顶操作失败: {exc}"),
        )
        self._sort_conversations()

    @_ui_callback
    def _on_conversation_dnd_toggled(self, chat_id: int, chat_name: str, is_group: bool, is_dnd: bool):
        key = f"{'g' if is_group else 'p'}_{chat_id}"
        item = self._conversations.get(key)
        if item:
            item.set_dnd(is_dnd)
        if is_group:
            coro = self.client_manager.set_group_dnd(chat_id, is_dnd)
        else:
            coro = self.client_manager.set_friend_dnd(chat_id, is_dnd)
        run_async(
            coro,
            callback=lambda ok: self._on_top_dnd_done(ok, "免打扰" if is_dnd else "取消免打扰"),
            error_callback=lambda exc: logger.error(f"免打扰操作失败: {exc}"),
        )

    @_ui_callback
    def _on_top_dnd_done(self, ok: bool, action: str):
        if not ok:
            logger.warning(f"{action} 服务端同步失败")

    def _sort_conversations(self):
        """置顶项排在最前面"""
        items = []
        for i in range(self.conv_list_layout.count()):
            w = self.conv_list_layout.itemAt(i).widget()
            if isinstance(w, ConversationItem):
                items.append(w)
        for w in items:
            self.conv_list_layout.removeWidget(w)
        items.sort(key=lambda x: (not x._is_top, x.chat_name.lower()))
        for w in items:
            self.conv_list_layout.insertWidget(self.conv_list_layout.count() - 1, w)

    def _on_conversation_clicked(self, chat_id: int, chat_name: str, is_group: bool):
        if self._current_chat_key:
            prev = self._conversations.get(self._current_chat_key)
            if prev:
                prev.set_selected(False)
        key = f"{'g' if is_group else 'p'}_{chat_id}"
        self._current_chat_key = key
        item = self._conversations.get(key)
        if item:
            item.set_selected(True)
            item.set_unread_count(0)
        self._unread_counts[key] = 0
        self._at_counts[key] = 0
        self._update_filter_tabs()
        self._apply_filter()
        self._update_empty_state()
        self._switch_page(0, self.btn_chat)
        user_id = self.client_manager.user_id or 0
        avatar_url = item.avatar_url() if item else ""
        self.chat_widget.set_chat(chat_id, chat_name, is_group, user_id, avatar_url)
        if not is_group:
            self.chat_widget.set_online_status(self._online_status.get(chat_id))
        if is_group:
            self._load_group_members(chat_id)
        self._load_seq += 1
        seq = self._load_seq
        self._load_chat_messages(chat_id, is_group, user_id, seq)

    async def _fetch_chat_messages(self, chat_id: int, is_group: bool, user_id: int,
                                    max_seq_no: int = 0, min_seq_no: int = 0):
        if is_group:
            messages = await self.client_manager.get_group_history_messages(
                chat_id, max_seq_no=max_seq_no, min_seq_no=min_seq_no
            )
        else:
            messages = await self.client_manager.get_private_history_messages(
                chat_id, max_seq_no=max_seq_no, min_seq_no=min_seq_no
            )
        msg_list = []
        for msg in (messages or []):
            msg_list.append({
                "id": msg.id,
                "seq_no": getattr(msg, "seq_no", 0),
                "type": msg.type,
                "content": msg.content,
                "send_id": msg.send_id,
                "send_nickname": msg.send_nickname,
                "send_time": msg.send_time,
                "is_group": is_group,
                "at_user_ids": getattr(msg, "at_user_ids", []),
                "readed_count": getattr(msg, "readed_count", 0),
                "receipt": getattr(msg, "receipt", False),
                "receipt_ok": getattr(msg, "receipt_ok", None),
                "status": getattr(msg, "status", 0),
                "parsed_content": getattr(msg, "parsed_content", {}),
            })
        return msg_list, user_id

    @_ui_callback
    def _on_chat_messages_loaded(self, result, seq: int):
        if seq != self._load_seq:
            return
        msg_list, user_id = result
        try:
            self.chat_widget.set_messages(msg_list, user_id)
            self._update_chat_pagination(msg_list)
            if msg_list and self._current_chat_key:
                last_id = msg_list[-1].get("id")
                if last_id:
                    self._mark_current_readed(int(last_id))
        except Exception as exc:
            logger.error(f"加载聊天消息失败: {exc}")

    def _update_chat_pagination(self, msg_list: List[Dict]):
        if not msg_list:
            self.chat_widget.set_history_has_more(False)
            return
        seqs = [int(m.get("seq_no") or 0) for m in msg_list if m.get("seq_no")]
        min_seq = min(seqs) if seqs else 0
        max_seq = max(seqs) if seqs else 0
        expected = getattr(self.chat_widget, "_last_load_count", 25)
        has_more = min_seq > 1 and len(msg_list) >= expected
        self.chat_widget.set_history_state(min_seq=min_seq, max_seq=max_seq, has_more=has_more)

    def _on_load_more_history(self):
        if self.chat_widget._history_loading or not self.chat_widget._history_has_more:
            return
        chat_id = self.chat_widget.chat_id
        is_group = self.chat_widget.is_group
        if not chat_id:
            return
        min_loaded = self.chat_widget._history_min_seq_no
        if min_loaded <= 1:
            self.chat_widget.set_history_has_more(False)
            return
        self.chat_widget._history_loading = True
        self.chat_widget._last_load_count = 1
        max_seq_no = max(1, min_loaded - 1)
        min_seq_no = max_seq_no  # 每次向上滑动只加载 1 条
        run_async(
            self._fetch_chat_messages(chat_id, is_group, self.client_manager.user_id or 0,
                                      max_seq_no=max_seq_no, min_seq_no=min_seq_no),
            callback=self._on_more_chat_messages_loaded,
            error_callback=lambda exc: (
                logger.error(f"加载更多历史消息失败: {exc}"),
                setattr(self.chat_widget, "_history_loading", False),
            ),
        )

    @_ui_callback
    def _on_more_chat_messages_loaded(self, result):
        self.chat_widget._history_loading = False
        msg_list, _ = result
        if not msg_list:
            self.chat_widget.set_history_has_more(False)
            return
        self.chat_widget.prepend_messages(msg_list)
        self._update_chat_pagination(msg_list + [])

    def _mark_current_readed(self, message_id: int):
        """将当前聊天标记为已读"""
        if not self._current_chat_key:
            return
        if self._current_chat_key.startswith("g_"):
            chat_id = int(self._current_chat_key[2:])
            run_async(
                self.client_manager.mark_group_readed(chat_id, message_id),
                callback=None,
                error_callback=lambda exc: logger.error(f"上报群已读失败: {exc}"),
            )
        else:
            chat_id = int(self._current_chat_key[2:])
            run_async(
                self.client_manager.mark_private_readed(chat_id, message_id),
                callback=None,
                error_callback=lambda exc: logger.error(f"上报私聊已读失败: {exc}"),
            )

    def _load_chat_messages(self, chat_id: int, is_group: bool, user_id: int, seq: int):
        # 初始加载：窗口可视容量 + 10 条，保证上方始终有至少 10 条可滚动历史消息
        capacity = self.chat_widget.estimate_visible_capacity()
        self.chat_widget._last_load_count = capacity + 10
        key = f"g_{chat_id}" if is_group else f"p_{chat_id}"
        known_max = self._max_seq_nos.get(key, 0)
        if known_max > 0:
            max_seq_no = known_max
        else:
            # 没有已知 seqNo 时使用一个足够大的值，避免服务端返回最旧的消息
            max_seq_no = 2**62
        min_seq_no = max(1, max_seq_no - self.chat_widget._last_load_count + 1)
        run_async(
            self._fetch_chat_messages(chat_id, is_group, user_id,
                                      max_seq_no=max_seq_no, min_seq_no=min_seq_no),
            callback=lambda result: self._on_chat_messages_loaded(result, seq),
            error_callback=lambda exc: logger.error(f"加载聊天消息失败: {exc}"),
        )

    def _load_group_members(self, group_id: int):
        run_async(
            self.client_manager.get_group_members(group_id),
            callback=lambda members: self._on_group_members_loaded(group_id, members),
            error_callback=lambda exc: logger.error(f"加载群成员失败: {exc}"),
        )

    @_ui_callback
    def _on_group_members_loaded(self, group_id: int, members: list):
        try:
            owner_id = 0
            for m in (members or []):
                if hasattr(m, "isOwner") and m.isOwner:
                    owner_id = getattr(m, "userId", 0)
                    break
            data = [m.to_dict() if hasattr(m, "to_dict") else m.__dict__ for m in (members or [])]
            self.chat_widget.set_group_members(owner_id, data)
        except Exception as exc:
            logger.error(f"设置群成员失败: {exc}")

    def _switch_page(self, index: int, btn: IconButton):
        self.content_stack.setCurrentIndex(index)
        for b in (self.btn_chat, self.btn_contacts, self.btn_groups, self.btn_favorites):
            b.set_active(b is btn)

    def _on_show_settings(self):
        self.content_stack.setCurrentWidget(self.settings_page)
        for b in (self.btn_chat, self.btn_contacts, self.btn_groups, self.btn_favorites):
            b.set_active(False)

    def _update_self_avatar(self):
        info = self.client_manager.user_info
        if not info:
            return
        name = info.nickName or info.userName or "我"
        try:
            from .conversation_item import AvatarLabel
            old = self.user_avatar
            self.user_avatar = AvatarLabel(name, info.headImageThumb or info.headImage or "", size=40)
            self.user_avatar.setCursor(Qt.CursorShape.PointingHandCursor)
            self.user_avatar.mousePressEvent = lambda e: self._on_show_settings() if e.button() == Qt.MouseButton.LeftButton else None
            sidebar = old.parent()
            sidebar_layout = sidebar.layout()
            sidebar_layout.replaceWidget(old, self.user_avatar)
            old.deleteLater()
        except Exception as exc:
            logger.debug(f"头像更新失败: {exc}")
            self.user_avatar.setText(name[:1])

    @_ui_callback
    def _on_profile_saved(self):
        self._update_self_avatar()

    def _on_send_message_with_meta(self, text: str, receipt: int, at_user_ids: list, quote_message: dict):
        if not self.chat_widget.chat_id:
            return
        chat_id = self.chat_widget.chat_id
        is_group = self.chat_widget.is_group
        local_msg = {
            "id": None,
            "type": MessageType.TEXT,
            "content": text,
            "send_id": self.client_manager.user_id,
            "send_nickname": "我",
            "send_time": int(datetime.now().timestamp() * 1000),
            "is_group": is_group,
            "at_user_ids": at_user_ids,
            "receipt": bool(receipt),
            "status": MessageStatus.SENDING,
            "quote_message": quote_message if quote_message else None,
        }
        self.chat_widget.add_message(local_msg, is_mine=True)
        run_async(
            self._do_send_text(chat_id, is_group, text, receipt, at_user_ids, quote_message),
            callback=lambda result: self._on_message_sent(result, local_msg),
            error_callback=lambda exc: self._on_message_send_failed(local_msg, exc),
        )

    async def _do_send_text(self, chat_id: int, is_group: bool, text: str,
                            receipt: int, at_user_ids: list, quote_message: dict):
        if is_group:
            return await self.client_manager.send_group_message(
                chat_id, text, MessageType.TEXT, receipt=receipt, at_user_ids=at_user_ids,
                quote_message=quote_message if quote_message else None
            )
        else:
            return await self.client_manager.send_private_message(
                chat_id, text, MessageType.TEXT, receipt=bool(receipt),
                quote_message=quote_message if quote_message else None
            )

    @_ui_callback
    def _on_message_sent(self, msg_id: Optional[int], local_msg: dict):
        if not msg_id:
            self._on_message_send_failed(local_msg, Exception("服务返回空 id"))
            return
        local_msg["status"] = MessageStatus.PENDING
        self._update_local_message(local_msg, msg_id)

    @_ui_callback
    def _on_message_send_failed(self, local_msg: dict, exc: Exception):
        logger.error(f"消息发送失败: {exc}")
        local_msg["status"] = MessageStatus.FAILED
        self._update_local_message(local_msg)
        err_text = str(exc)
        QMessageBox.warning(self, "发送失败", err_text)
        # 如果群聊已解散/已退出，从会话列表移除
        if local_msg.get("is_group") and ("已解散" in err_text or "已被移出群聊" in err_text):
            chat_id = self.chat_widget.chat_id or 0
            if chat_id:
                self._remove_conversation(f"g_{chat_id}")

    def _update_local_message(self, local_msg: dict, msg_id: Optional[int] = None):
        updated = None
        for i in range(self.chat_widget.messages_layout.count()):
            w = self.chat_widget.messages_layout.itemAt(i).widget()
            if isinstance(w, MessageBubble) and w.message.get("send_time") == local_msg.get("send_time") and not w.message.get("id"):
                if msg_id is not None:
                    w.message["id"] = msg_id
                w.message["status"] = local_msg.get("status")
                w.refresh_status()
                updated = w
                break
        # 如果 WebSocket 提前推送了同 id 消息，移除重复项
        if updated and msg_id is not None:
            for i in range(self.chat_widget.messages_layout.count() - 1, -1, -1):
                w = self.chat_widget.messages_layout.itemAt(i).widget()
                if isinstance(w, MessageBubble) and w is not updated and w.message.get("id") == msg_id:
                    self.chat_widget.messages_layout.removeWidget(w)
                    w.deleteLater()

    # ---------------- 文件/图片发送 ----------------
    def _on_send_image(self, file_path: str):
        self._send_media_file(file_path, force_image=True)

    def _on_send_file(self, file_path: str):
        self._send_media_file(file_path, force_image=False)

    def _send_media_file(self, file_path: str, force_image: bool = False):
        if not self.chat_widget.chat_id:
            return
        chat_id = self.chat_widget.chat_id
        is_group = self.chat_widget.is_group
        local_msg = {
            "id": None,
            "type": MessageType.IMAGE if force_image else MessageType.FILE,
            "content": json.dumps({"name": os.path.basename(file_path), "url": file_path, "size": os.path.getsize(file_path)}),
            "send_id": self.client_manager.user_id,
            "send_nickname": "我",
            "send_time": int(datetime.now().timestamp() * 1000),
            "is_group": is_group,
            "status": MessageStatus.SENDING,
        }
        self.chat_widget.add_message(local_msg, is_mine=True)
        run_async(
            self._do_send_media(chat_id, is_group, file_path, force_image),
            callback=lambda result: self._on_media_sent(result, local_msg, file_path),
            error_callback=lambda exc: self._on_message_send_failed(local_msg, exc),
        )

    async def _do_send_media(self, chat_id: int, is_group: bool, file_path: str, force_image: bool):
        url = await self.client_manager.upload_file(file_path)
        if not url:
            return None
        import mimetypes
        mime_type, _ = mimetypes.guess_type(file_path)
        if force_image or (mime_type and mime_type.startswith("image")):
            msg_type = MessageType.IMAGE
            content = json.dumps({"originUrl": url, "thumbUrl": url, "width": 200, "height": 200})
        else:
            msg_type = MessageType.FILE
            file_name = os.path.basename(file_path)
            file_size = os.path.getsize(file_path)
            content = json.dumps({"name": file_name, "size": file_size, "url": url})
        if is_group:
            msg_id = await self.client_manager.send_group_message(chat_id, content, msg_type)
        else:
            msg_id = await self.client_manager.send_private_message(chat_id, content, msg_type)
        return msg_id, msg_type, content

    @_ui_callback
    def _on_media_sent(self, result, local_msg: dict, file_path: str):
        if not result:
            self._on_message_send_failed(local_msg, Exception("上传失败"))
            return
        msg_id, msg_type, content = result
        local_msg["type"] = msg_type
        local_msg["content"] = content
        local_msg["status"] = MessageStatus.PENDING
        self._update_local_message(local_msg, msg_id)
        logger.info(f"文件发送成功: {os.path.basename(file_path)}")

    # ---------------- 语音消息发送 ----------------
    def _on_send_audio(self, file_path: str, duration_seconds: int):
        if not self.chat_widget.chat_id or not file_path or not os.path.exists(file_path):
            return
        chat_id = self.chat_widget.chat_id
        is_group = self.chat_widget.is_group
        local_msg = {
            "id": None,
            "type": MessageType.AUDIO,
            "content": json.dumps({"url": file_path, "duration": duration_seconds}),
            "send_id": self.client_manager.user_id,
            "send_nickname": "我",
            "send_time": int(datetime.now().timestamp() * 1000),
            "is_group": is_group,
            "status": MessageStatus.SENDING,
        }
        self.chat_widget.add_message(local_msg, is_mine=True)
        run_async(
            self._do_send_audio(chat_id, is_group, file_path, duration_seconds),
            callback=lambda result: self._on_media_sent(result, local_msg, file_path),
            error_callback=lambda exc: self._on_message_send_failed(local_msg, exc),
        )

    async def _do_send_audio(self, chat_id: int, is_group: bool, file_path: str, duration: int):
        url = await self.client_manager.upload_file(file_path)
        if not url:
            return None
        content = json.dumps({"url": url, "duration": duration})
        if is_group:
            msg_id = await self.client_manager.send_group_message(chat_id, content, MessageType.AUDIO)
        else:
            msg_id = await self.client_manager.send_private_message(chat_id, content, MessageType.AUDIO)
        return msg_id, MessageType.AUDIO, content

    # ---------------- 贴纸消息发送 ----------------
    def _on_send_sticker(self, sticker_id: int, image_url: str):
        if not self.chat_widget.chat_id or not sticker_id:
            return
        chat_id = self.chat_widget.chat_id
        is_group = self.chat_widget.is_group
        content = json.dumps({"id": sticker_id, "imageUrl": image_url, "thumbUrl": image_url})
        local_msg = {
            "id": None,
            "type": MessageType.STICKER,
            "content": content,
            "send_id": self.client_manager.user_id,
            "send_nickname": "我",
            "send_time": int(datetime.now().timestamp() * 1000),
            "is_group": is_group,
            "status": MessageStatus.SENDING,
        }
        self.chat_widget.add_message(local_msg, is_mine=True)
        run_async(
            self._do_send_sticker(chat_id, is_group, content),
            callback=lambda result: self._on_media_sent(result, local_msg, ""),
            error_callback=lambda exc: self._on_message_send_failed(local_msg, exc),
        )

    async def _do_send_sticker(self, chat_id: int, is_group: bool, content: str):
        if is_group:
            msg_id = await self.client_manager.send_group_message(chat_id, content, MessageType.STICKER)
        else:
            msg_id = await self.client_manager.send_private_message(chat_id, content, MessageType.STICKER)
        return msg_id, MessageType.STICKER, content

    # ---------------- 撤回 / 删除 ----------------
    def _on_recall_message(self, msg_id: int):
        run_async(
            self.client_manager.recall_message(self.chat_widget.is_group, msg_id),
            callback=lambda ok: self._on_recall_done(ok, msg_id),
            error_callback=lambda exc: logger.error(f"撤回失败: {exc}"),
        )

    @_ui_callback
    def _on_recall_done(self, ok: bool, msg_id: int):
        if ok:
            self.chat_widget.update_message(msg_id, {"recalled": True, "recallBy": "我"})
        else:
            QMessageBox.warning(self, "提示", "消息撤回失败，可能已超过可撤回时间")

    def _on_delete_message(self, msg_id: int):
        run_async(
            self.client_manager.delete_message(self.chat_widget.is_group, self.chat_widget.chat_id, [msg_id]),
            callback=lambda ok: self._on_delete_done(ok, msg_id),
            error_callback=lambda exc: logger.error(f"删除失败: {exc}"),
        )

    @_ui_callback
    def _on_delete_done(self, ok: bool, msg_id: int):
        if ok:
            self.chat_widget.remove_message(msg_id)

    def _on_favorite_message(self, msg_id: int):
        if not msg_id:
            return
        run_async(
            self.client_manager.add_favorite(msg_id),
            callback=lambda ok: self._on_favorite_done(ok),
            error_callback=lambda exc: logger.error(f"收藏消息异常: {exc}"),
        )

    @_ui_callback
    def _on_favorite_done(self, ok: bool):
        if ok:
            QMessageBox.information(self, "提示", "已收藏")
            self.favorites_page._load()
        else:
            QMessageBox.warning(self, "提示", "收藏失败")

    def _on_forward_message(self, message: Dict):
        """转发消息：弹出目标选择框并发送合并转发消息"""
        dlg = ForwardDialog(self.client_manager, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        target = dlg.get_target()
        if not target:
            return

        content = self._build_forward_content(message)
        if not content:
            QMessageBox.warning(self, "提示", "该消息暂不支持转发")
            return

        run_async(
            self._do_send_forward(target["id"], target["is_group"], content),
            callback=lambda ok: self._on_forward_done(ok, target["name"]),
            error_callback=lambda exc: logger.error(f"转发消息失败: {exc}"),
        )

    def _build_forward_content(self, message: Dict) -> Optional[str]:
        """构造 FORWARD 类型消息内容"""
        t = int(message.get("type", 0))
        sender = message.get("send_nickname") or "未知"
        # 原始文本摘要
        if t == MessageType.TEXT:
            text = str(message.get("content", ""))
        else:
            parsed = message.get("parsed_content") or {}
            if isinstance(parsed, dict):
                if t == MessageType.IMAGE:
                    text = "[图片]"
                elif t == MessageType.FILE:
                    text = f"[文件] {parsed.get('name', '')}"
                elif t == MessageType.AUDIO:
                    text = f"[语音] {parsed.get('duration', 0)}\""
                elif t == MessageType.VIDEO:
                    text = "[视频]"
                elif t == MessageType.LOCATION:
                    text = f"[位置] {parsed.get('name') or parsed.get('address', '')}"
                elif t == MessageType.USER_CARD:
                    text = f"[个人名片] {parsed.get('nickName') or parsed.get('userName', '')}"
                elif t == MessageType.GROUP_CARD:
                    text = f"[群名片] {parsed.get('name', '')}"
                elif t == MessageType.STICKER:
                    text = "[贴图]"
                elif t == MessageType.FORWARD:
                    text = "[聊天记录]"
                else:
                    text = message.get("content", "")[:50]
            else:
                text = str(message.get("content", ""))[:50]
        data = {
            "title": "转发的聊天记录",
            "records": [
                {
                    "sendNickName": sender,
                    "content": text,
                }
            ],
        }
        return json.dumps(data, ensure_ascii=False)

    async def _do_send_forward(self, target_id: int, is_group: bool, content: str) -> bool:
        if is_group:
            msg_id = await self.client_manager.send_group_message(
                target_id, content, MessageType.FORWARD
            )
        else:
            msg_id = await self.client_manager.send_private_message(
                target_id, content, MessageType.FORWARD
            )
        return msg_id is not None

    @_ui_callback
    def _on_forward_done(self, ok: bool, target_name: str):
        if ok:
            QMessageBox.information(self, "提示", f"已转发到 {target_name}")
        else:
            QMessageBox.warning(self, "提示", "转发失败")

    def _on_search_messages(self):
        messages = self.chat_widget.get_messages()
        dlg = MessageSearchDialog(messages, self)
        dlg.jump_to_message.connect(self.chat_widget.scroll_to_message)
        dlg.exec()

    # ===== WebSocket 消息回调 =====
    async def _on_ws_private_message(self, msg: Message):
        # 通过信号切回 UI 主线程处理（只传递可序列化的 raw_data）
        self._private_message_received.emit(msg.raw_data)

    async def _on_ws_group_message(self, msg: Message):
        self._group_message_received.emit(msg.raw_data)

    def _on_private_message_received(self, data: Dict):
        try:
            msg = Message(data, is_group=False)
            self._handle_incoming_message(msg, is_group=False)
        except Exception as exc:
            logger.error(f"构造私聊消息失败: {exc}, data={data}")

    def _on_group_message_received(self, data: Dict):
        try:
            msg = Message(data, is_group=True)
            self._handle_incoming_message(msg, is_group=True)
        except Exception as exc:
            logger.error(f"构造群聊消息失败: {exc}, data={data}")

    def _on_ws_system_message(self, data: Dict):
        logger.info(f"收到系统消息: {data}")

    def _on_ws_force_offline(self, data: Dict):
        logger.warning("被强制下线")
        QTimer.singleShot(0, self._show_force_offline)

    def _handle_incoming_message(self, msg: Message, is_group: bool):
        try:
            my_id = _as_int(self.client_manager.user_id, 0)
            is_mine = msg.send_id == my_id
            chat_id = msg.group_id if is_group else (msg.recv_id if is_mine else msg.send_id)
            key = f"{'g' if is_group else 'p'}_{chat_id}"
            is_current = key == self._current_chat_key
            logger.info(
                f"收到消息: type={msg.type}, id={msg.id}, send_id={msg.send_id}, "
                f"recv_id={msg.recv_id}, group_id={msg.group_id}, "
                f"is_mine={is_mine}, key={key}, current={self._current_chat_key}, is_current={is_current}"
            )
            if chat_id == 0:
                logger.warning(f"消息 chat_id 为 0，原始数据: {msg.raw_data}")

            t = int(msg.type)
            if t == MessageType.RECALL:
                if is_current:
                    self.chat_widget.update_message(int(msg.id or 0), {
                        "recalled": True,
                        "recallBy": msg.send_nickname or "对方",
                    })
                self._update_conv_last_message(msg, is_group, is_mine=is_mine)
                return
            if t == MessageType.RECEIPT:
                # 私聊回执：content {"id": messageId} 表示对方已读到该消息
                if is_current and not is_group:
                    try:
                        receipt_data = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                        message_id = int(receipt_data.get("id") or receipt_data.get("messageId") or 0)
                        if message_id:
                            self.chat_widget.update_message(message_id, {"status": MessageStatus.READED})
                    except Exception as exc:
                        logger.debug(f"解析回执消息失败: {exc}")
                # 群聊回执：更新已读人数
                if is_current and is_group:
                    self.chat_widget.update_message(int(msg.recv_id or 0), {
                        "readed_count": msg.readed_count,
                        "receipt_ok": msg.receipt_ok,
                    })
                return
            if t == MessageType.READED:
                # 对方已读：当前聊天中所有我发送的消息都视为已读
                if is_current and not is_group:
                    self.chat_widget.mark_mine_messages_readed()
                return
            if t == MessageType.FRIEND_ONLINE and not is_group:
                # 好友上下线状态变更
                try:
                    data = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                    online_user_id = _as_int(data.get("userId"), 0)
                    online = bool(data.get("online", False))
                    if online_user_id:
                        self._online_status[online_user_id] = online
                        if is_current:
                            self.chat_widget.set_online_status(online)
                except Exception as exc:
                    logger.debug(f"解析在线状态失败: {exc}")

            # WebRTC 单人通话信令
            if self._handle_rtc_message(msg, t, is_group, is_mine):
                return

            # 新增群聊：将会话加入列表
            if t == MessageType.GROUP_NEW and is_group:
                try:
                    group_data = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                    group = GroupInfo.from_dict(group_data) if isinstance(group_data, dict) else None
                    if group:
                        self._add_conversation(
                            chat_id=group.id,
                            chat_name=group.display_name,
                            is_group=True,
                            avatar_text=group.display_name,
                            avatar_url=group.headImageThumb or group.headImage or "",
                            last_message=msg.preview(),
                            last_time=str(msg.send_time or ""),
                        )
                        self._sort_conversations_by_time()
                        self._update_filter_tabs()
                        self._apply_filter()
                        self._update_empty_state()
                except Exception as exc:
                    logger.debug(f"解析新增群聊失败: {exc}")

            # 解散/退出群聊：从会话列表移除
            if t == MessageType.GROUP_DEL and is_group:
                self._remove_conversation(f"g_{chat_id}")

            # 普通消息：仅当属于当前聊天时才追加到消息区
            if is_current:
                msg_dict = {
                    "id": msg.id,
                    "type": msg.type,
                    "content": msg.content,
                    "send_id": msg.send_id,
                    "send_nickname": msg.send_nickname,
                    "send_time": msg.send_time,
                    "is_group": is_group,
                    "at_user_ids": getattr(msg, "at_user_ids", []),
                    "readed_count": getattr(msg, "readed_count", 0),
                    "receipt": getattr(msg, "receipt", False),
                    "receipt_ok": getattr(msg, "receipt_ok", None),
                    "status": getattr(msg, "status", 0),
                    "parsed_content": getattr(msg, "parsed_content", {}),
                }
                logger.info(f"追加消息到当前聊天: id={msg.id}, key={key}")
                self.chat_widget.add_message(msg_dict, is_mine=is_mine)
            # 状态类消息不污染会话列表最后消息预览
            if t not in (
                MessageType.FRIEND_NEW, MessageType.FRIEND_DEL,
                MessageType.FRIEND_ONLINE, MessageType.FRIEND_DND,
                MessageType.GROUP_NEW, MessageType.GROUP_DEL, MessageType.GROUP_DND,
            ):
                self._update_conv_last_message(msg, is_group, is_mine=is_mine)
        except Exception as exc:
            logger.error(f"处理入站消息失败: {exc}", exc_info=True)

    def _handle_rtc_message(self, msg: Message, t: int, is_group: bool, is_mine: bool) -> bool:
        """处理 WebRTC 通话信令，返回 True 表示已消费该消息"""
        if is_group:
            return self._handle_group_rtc_message(msg, t, is_mine)
        active = RTCPrivateDialog._active_dialog

        try:
            content = msg.content
            data = json.loads(content) if isinstance(content, str) and content else content
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}

        if t == MessageType.RTC_CALL_VOICE:
            if not is_mine:
                self._show_incoming_call(msg.send_id, msg.send_nickname or "未知", "audio", data)
            return True
        if t == MessageType.RTC_CALL_VIDEO:
            if not is_mine:
                self._show_incoming_call(msg.send_id, msg.send_nickname or "未知", "video", data)
            return True

        # 以下信令需要活动通话窗口才能处理
        if active is None or active.user_id != msg.send_id:
            # 信令来自非当前通话对象，忽略
            return t in (
                MessageType.RTC_ACCEPT, MessageType.RTC_REJECT,
                MessageType.RTC_CANCEL, MessageType.RTC_FAILED,
                MessageType.RTC_HANDUP, MessageType.RTC_CANDIDATE,
            )

        if t == MessageType.RTC_ACCEPT:
            active.receive_answer(data)
            return True
        if t == MessageType.RTC_CANDIDATE:
            active.receive_candidate(data)
            return True
        if t in (MessageType.RTC_REJECT, MessageType.RTC_CANCEL, MessageType.RTC_FAILED, MessageType.RTC_HANDUP):
            if t == MessageType.RTC_REJECT:
                text = "对方拒绝了通话请求"
            elif t == MessageType.RTC_CANCEL:
                text = "对方取消了呼叫"
            elif t == MessageType.RTC_FAILED:
                text = data.get("content") or data.get("reason") or "通话呼叫失败"
            else:
                text = "对方已挂断"
            QMessageBox.information(self, "通话结束", text)
            active.close()
            return True
        return False

    def _handle_group_rtc_message(self, msg: Message, t: int, is_mine: bool) -> bool:
        """处理群视频通话信令占位逻辑"""
        active = RTCGroupDialog._active_dialog
        sender = msg.send_nickname or "未知"

        try:
            content = msg.content
            data = json.loads(content) if isinstance(content, str) and content else content
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}

        status_map = {
            MessageType.RTC_GROUP_SETUP: f"{sender} 发起了群视频通话",
            MessageType.RTC_GROUP_ACCEPT: f"{sender} 加入了群视频通话",
            MessageType.RTC_GROUP_REJECT: f"{sender} 拒绝了群视频通话",
            MessageType.RTC_GROUP_FAILED: data.get("reason") or f"{sender} 的通话连接失败",
            MessageType.RTC_GROUP_CANCEL: f"{sender} 取消了群视频通话",
            MessageType.RTC_GROUP_QUIT: f"{sender} 离开了群视频通话",
            MessageType.RTC_GROUP_INVITE: f"{sender} 邀请你加入群视频通话",
            MessageType.RTC_GROUP_JOIN: f"{sender} 加入了群视频通话",
        }
        status_text = status_map.get(t)

        # 发起/邀请/加入时自动弹出接听/加入窗口
        if t in (MessageType.RTC_GROUP_SETUP, MessageType.RTC_GROUP_INVITE, MessageType.RTC_GROUP_JOIN) and not is_mine:
            if active is None or active.group_id != msg.group_id:
                QTimer.singleShot(0, lambda: self._show_incoming_group_call(msg.group_id, status_text or "群视频通话"))
            elif active is not None:
                active.set_status(status_text or "通话状态更新")
            return True

        if active is not None and active.group_id == msg.group_id and status_text:
            active.set_status(status_text)
            if t in (MessageType.RTC_GROUP_CANCEL, MessageType.RTC_GROUP_FAILED):
                QTimer.singleShot(0, active.close)
            return True

        return t in (
            MessageType.RTC_GROUP_SETUP, MessageType.RTC_GROUP_ACCEPT,
            MessageType.RTC_GROUP_REJECT, MessageType.RTC_GROUP_FAILED,
            MessageType.RTC_GROUP_CANCEL, MessageType.RTC_GROUP_QUIT,
            MessageType.RTC_GROUP_INVITE, MessageType.RTC_GROUP_JOIN,
            MessageType.RTC_GROUP_OFFER, MessageType.RTC_GROUP_ANSWER,
            MessageType.RTC_GROUP_CANDIDATE, MessageType.RTC_GROUP_DEVICE,
        )

    @_ui_callback
    def _show_incoming_call(self, user_id: int, user_name: str, mode: str, offer: dict):
        """弹出接听弹窗"""
        try:
            dlg = RTCPrivateDialog(
                self.client_manager, user_id, user_name,
                mode=mode, is_caller=False, offer=offer, parent=self,
            )
            dlg.exec()
        except Exception as exc:
            logger.error(f"弹出接听窗口失败: {exc}", exc_info=True)

    @_ui_callback
    def _show_incoming_group_call(self, group_id: int, status_text: str):
        """弹出群视频通话加入窗口"""
        try:
            item = self._conversations.get(f"g_{group_id}")
            group_name = item.chat_name if item else f"群{group_id}"
            dlg = RTCGroupDialog(
                self.client_manager, group_id, group_name,
                is_caller=False, parent=self,
            )
            dlg.set_status(status_text)
            dlg.exec()
        except Exception as exc:
            logger.error(f"弹出群通话窗口失败: {exc}", exc_info=True)

    def _update_conv_last_message(self, msg: Message, is_group: bool, is_mine: bool = False):
        preview = msg.preview()
        chat_id = msg.group_id if is_group else (msg.recv_id if is_mine else msg.send_id)
        key = f"{'g' if is_group else 'p'}_{chat_id}"
        # 记录会话最大 seqNo，用于后续打开聊天时定位最新消息
        if msg.seq_no:
            self._max_seq_nos[key] = max(self._max_seq_nos.get(key, 0), int(msg.seq_no))
        item = self._conversations.get(key)
        if item:
            item.set_last_message(preview, str(msg.send_time or ""))
            self._sort_conversations_by_time()
            is_active = key == self._current_chat_key
            if not is_active and not is_mine:
                self._unread_counts[key] = self._unread_counts.get(key, 0) + 1
                item.set_unread_count(self._unread_counts[key])
                # @我计数
                at_ids = getattr(msg, "at_user_ids", []) or []
                if self.client_manager.user_id in at_ids or -1 in at_ids:
                    self._at_counts[key] = self._at_counts.get(key, 0) + 1
                self._update_filter_tabs()
                self._apply_filter()
                # 非免打扰会话发送系统通知
                if not item._is_dnd:
                    self._notifier.notify_message(item.chat_name, preview, is_group)
            elif is_active and not is_mine:
                # 当前聊天收到新消息，立即上报已读
                self._mark_current_readed(int(msg.id or 0))

    def _show_force_offline(self):
        QMessageBox.warning(self, "提示", "您的账号在其他设备登录，您已被强制下线")
        self.logout_requested.emit()

    def _on_logout(self):
        reply = QMessageBox.question(
            self, "确认退出", "确定要退出登录吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            run_async(self._do_logout())

    async def _do_logout(self):
        try:
            await self.client_manager.disconnect_websocket()
        except Exception:
            pass

    def _on_show_favorites(self):
        self.content_stack.setCurrentWidget(self.favorites_page)
        self.favorites_page._load()
        for b in (self.btn_chat, self.btn_contacts, self.btn_groups, self.btn_favorites):
            b.set_active(b is self.btn_favorites)

    def _on_show_readed(self, message: Dict):
        from .group_readed_dialog import GroupReadedDialog
        dlg = GroupReadedDialog(self.client_manager, message, parent=self)
        dlg.exec()

    def _on_private_call_requested(self, user_id: int, user_name: str, mode: str):
        dlg = RTCPrivateDialog(self.client_manager, user_id, user_name, mode=mode, is_caller=True, parent=self)
        dlg.exec()

    def _on_group_call_requested(self, group_id: int, group_name: str):
        dlg = RTCGroupDialog(self.client_manager, group_id, group_name, is_caller=True, parent=self)
        dlg.exec()

    def _on_show_console(self):
        dlg = ConsoleDialog(self._log_handler, self)
        dlg.exec()

    def _on_show_group_info(self, group_id: int, group_name: str):
        dlg = GroupInfoDialog(self.client_manager, group_id, group_name, self)
        dlg.group_info_changed.connect(self._on_group_name_changed)
        dlg.group_quit_or_deleted.connect(self._on_group_quit_or_deleted)
        dlg.exec()

    @_ui_callback
    def _on_group_name_changed(self, group_id: int, new_name: str):
        key = f"g_{group_id}"
        item = self._conversations.get(key)
        if item:
            item.set_chat_name(new_name)
        if self._current_chat_key == key:
            self.chat_widget.title_label.setText(new_name)
            self.chat_widget.chat_name = new_name

    def _remove_conversation(self, key: str):
        item = self._conversations.pop(key, None)
        if item:
            self.conv_list_layout.removeWidget(item)
            item.deleteLater()
        self._unread_counts.pop(key, None)
        self._at_counts.pop(key, None)
        self._update_filter_tabs()
        self._apply_filter()
        self._update_empty_state()
        if self._current_chat_key == key:
            self._current_chat_key = None
            self.chat_widget.set_chat(0, "", False, self.client_manager.user_id or 0)
            self.chat_widget.title_label.setText("请选择聊天")

    def _on_group_quit_or_deleted(self, group_id: int):
        self._remove_conversation(f"g_{group_id}")

    def closeEvent(self, event):
        self.logout_requested.emit()
        super().closeEvent(event)


class FavoritesPage(QWidget):
    """收藏消息页面（嵌入主页面）"""

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        top = QWidget()
        top.setFixedHeight(64)
        top.setStyleSheet(f"background-color: {COLORS['bg_elevated']};")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(24, 0, 24, 0)
        title = QLabel("我的收藏")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 20px; font-weight: 600;")
        top_layout.addWidget(title)
        top_layout.addStretch()
        layout.addWidget(top)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        layout.addWidget(sep)

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(20, 16, 20, 16)
        self.list_layout.setSpacing(8)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none; background-color: transparent;")
        scroll.setWidget(self.list_widget)
        layout.addWidget(scroll, 1)

        self.empty_label = QLabel("暂无收藏")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px; padding: 32px 0;")
        self.list_layout.addWidget(self.empty_label)

    def _load(self):
        run_async(
            self.client_manager.get_favorites(),
            callback=self._on_loaded,
            error_callback=lambda exc: logger.error(f"加载收藏失败: {exc}"),
        )

    @_ui_callback
    def _on_loaded(self, favorites):
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        for fav in favorites or []:
            row = self._build_row(fav)
            self.list_layout.insertWidget(self.list_layout.count() - 1, row)

        self.empty_label.setVisible(not favorites)

    def _build_row(self, fav):
        from core.models import Message

        row = QFrame()
        row.setMinimumHeight(64)
        row.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border-radius: {RADIUS['sm']};
            }}
        """)
        layout = QVBoxLayout(row)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        top = QHBoxLayout()
        sender = QLabel(fav.sendNickName or "未知")
        sender.setStyleSheet(f"color: {COLORS['text']}; font-size: 13px; font-weight: 500;")
        top.addWidget(sender)
        top.addStretch()

        delete_btn = QPushButton("删除")
        delete_btn.setFixedHeight(24)
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['xs']};
                padding: 0 10px;
                font-size: 11px;
            }}
            QPushButton:hover {{ background-color: {COLORS['bg_hover']}; }}
        """)
        delete_btn.clicked.connect(lambda _, f=fav: self._delete(f))
        top.addWidget(delete_btn)
        layout.addLayout(top)

        preview = self._preview(fav)
        content_label = QLabel(preview)
        content_label.setWordWrap(True)
        content_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(content_label)

        return row

    def _preview(self, fav) -> str:
        try:
            msg = Message({"type": fav.type, "content": fav.content, "sendNickName": fav.sendNickName}, is_group=False)
            return msg.preview()
        except Exception:
            return fav.content or "[收藏]"

    def _delete(self, fav):
        run_async(
            self.client_manager.delete_favorite(fav.id),
            callback=lambda ok: self._on_action_done(ok, "删除"),
            error_callback=lambda exc: logger.error(f"删除收藏异常: {exc}"),
        )

    @_ui_callback
    def _on_action_done(self, ok: bool, action: str):
        if ok:
            QMessageBox.information(self, "提示", f"{action}成功")
            self._load()
        else:
            QMessageBox.warning(self, "提示", f"{action}失败")
