#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 聊天组件（参考 box-im-master ChatBox.vue / ChatMessageItem.vue）"""

import json
import logging
import os
import re
from datetime import datetime
from typing import Dict, List, Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QTextEdit, QMenu, QFileDialog, QDialog, QApplication,
    QSizePolicy, QStackedLayout
)
from PySide6.QtCore import Qt, Signal, QTimer, QSize, QPoint, QUrl
from PySide6.QtGui import (
    QPixmap, QPainter, QColor, QFont, QFontMetrics, QKeyEvent,
    QMouseEvent, QDesktopServices
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from core.enums import MessageType, MessageStatus
from .styles import COLORS, FONTS, RADIUS, SHADOW, avatar_color
from .conversation_item import AvatarLabel
from .emotion_panel import EmotionPanel
from .at_panel import AtPanel

logger = logging.getLogger(__name__)


def _format_time_str(t) -> str:
    """格式化消息时间戳（支持秒/毫秒 int 或 ISO 字符串）"""
    if not t:
        return ""
    try:
        if isinstance(t, (int, float)):
            ts = int(t)
            if ts > 1_000_000_000_000:
                ts = ts // 1000
        else:
            s = str(t).replace("Z", "+00:00")
            try:
                ts = int(datetime.fromisoformat(s).timestamp())
            except Exception:
                ts = int(t)
        dt = datetime.fromtimestamp(ts)
        return dt.strftime("%H:%M")
    except Exception:
        return str(t)[:5] if isinstance(t, str) else ""


def _human_file_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


class FullImageDialog(QDialog):
    """点击图片后全屏预览"""

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("图片预览")
        self.setStyleSheet(f"background-color: {COLORS['bg']};")
        self.resize(800, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel("加载中...")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet(f"color: {COLORS['text_secondary']};")
        layout.addWidget(self.label)
        self._load(url)

    def _load(self, url: str):
        if os.path.exists(url):
            px = QPixmap(url)
            self._show(px)
        elif url.startswith("http"):
            req = QNetworkRequest(QUrl(url))
            reply = AvatarLabel._nam_instance().get(req)
            reply.finished.connect(lambda: self._on_reply(reply))
        else:
            self.label.setText("无法加载图片")

    def _on_reply(self, reply):
        if reply.error() == reply.NetworkError.NoError:
            data = reply.readAll()
            px = QPixmap()
            px.loadFromData(data)
            self._show(px)
        else:
            self.label.setText("图片加载失败")
        reply.deleteLater()

    def _show(self, px: QPixmap):
        if px.isNull():
            self.label.setText("无效图片")
            return
        screen = QApplication.primaryScreen().availableGeometry()
        max_w, max_h = screen.width() * 0.9, screen.height() * 0.9
        if px.width() > max_w or px.height() > max_h:
            px = px.scaled(int(max_w), int(max_h), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.label.setPixmap(px)
        self.resize(px.width() + 40, px.height() + 40)


class SystemTip(QLabel):
    """系统提示/撤回提示"""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"""
            color: {COLORS['tip_text']};
            background-color: {COLORS['tip_bg']};
            border-radius: {RADIUS['sm']};
            padding: 4px 10px;
            font-size: {FONTS['tiny']};
        """)


class TimeTip(QLabel):
    """时间分隔提示"""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"""
            color: {COLORS['text_muted']};
            font-size: {FONTS['tiny']};
            padding: 10px 0;
        """)


class _AsyncImageLabel(QLabel):
    """异步加载网络图片并显示，点击可放大"""

    clicked = Signal()

    _nam: QNetworkAccessManager = None

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self._url = url
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background-color: transparent;")
        self.setText("[图片]")
        self.setMinimumSize(80, 80)
        self.setMaximumSize(360, 360)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
        self._load(url)

    @classmethod
    def _nam_instance(cls):
        if cls._nam is None:
            cls._nam = QNetworkAccessManager()
        return cls._nam

    def _load(self, url: str):
        if not url:
            return
        if os.path.exists(url):
            self._show(QPixmap(url))
        elif url.startswith("http"):
            req = QNetworkRequest(QUrl(url))
            reply = self._nam_instance().get(req)
            reply.finished.connect(lambda: self._on_reply(reply))
        else:
            self.setText("图片无效")

    def _on_reply(self, reply):
        if reply.error() == reply.NetworkError.NoError:
            data = reply.readAll()
            px = QPixmap()
            px.loadFromData(data)
            self._show(px)
        reply.deleteLater()

    def _show(self, px: QPixmap):
        if px.isNull():
            self.setText("图片加载失败")
            return
        px = px.scaled(360, 360, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.setPixmap(px)
        self.setFixedSize(px.size())
        self.setText("")

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class MessageBubble(QFrame):
    """消息气泡（文本/图片/文件/语音/操作）"""

    recalled = Signal(int)
    copy_text = Signal(str)
    quote_message = Signal(dict)
    forward_message = Signal(dict)
    resend = Signal(dict)
    delete_local = Signal(int)
    show_readed = Signal(dict)
    favorite = Signal(int)

    def __init__(self, message: Dict, is_mine: bool, my_user_id: int,
                 group_members_map: dict = None, chat_head_image: str = "",
                 parent=None):
        super().__init__(parent)
        self.message = message
        self.is_mine = is_mine
        self.my_user_id = my_user_id
        self.group_members_map = group_members_map or {}
        self.chat_head_image = chat_head_image or ""
        self._build()
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def _sender_name(self) -> str:
        if self.is_mine:
            return "我"
        uid = self.message.get("send_id")
        if uid in self.group_members_map:
            return self.group_members_map[uid].get("showNickName") or self.group_members_map[uid].get("remarkNickName") or ""
        name = self.message.get("send_nickname") or ""
        return name

    def _build(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 6, 16, 6)
        outer.setSpacing(10)

        avatar_name = self._sender_name()
        avatar_url = ""
        is_group = bool(self.message.get("is_group"))
        uid = self.message.get("send_id")
        member = self.group_members_map.get(uid) if uid else None
        if member:
            avatar_url = member.get("headImageThumb") or member.get("headImage") or ""
        elif not is_group and not self.is_mine:
            # 私聊对方使用会话头像
            avatar_url = self.chat_head_image
        avatar = AvatarLabel(avatar_name, avatar_url, size=38)

        col = QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 0, 0, 0)

        # 群聊对方显示昵称
        is_group = bool(self.message.get("is_group"))
        if is_group and not self.is_mine:
            nick = self._sender_name()
            name_lbl = QLabel(nick)
            name_lbl.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['tiny']}; padding-left: 4px;")
            col.addWidget(name_lbl)

        # 引用消息预览
        quote = self.message.get("quote_message")
        if quote:
            quote_lbl = self._create_quote_label(quote)
            col.addWidget(quote_lbl, alignment=Qt.AlignmentFlag.AlignRight if self.is_mine else Qt.AlignmentFlag.AlignLeft)

        # 气泡
        self.bubble_widget = self._create_bubble()
        align = Qt.AlignmentFlag.AlignRight if self.is_mine else Qt.AlignmentFlag.AlignLeft
        col.addWidget(self.bubble_widget, alignment=align)

        # 底部信息行：时间 + 已读/未读，统一放在气泡下方
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(6)
        if self.is_mine:
            bottom_row.addStretch(1)

        # 状态行：私聊显示“已读/未读”，群聊不显示
        if self.is_mine and not is_group:
            self.status_label = self._create_status_label()
            bottom_row.addWidget(self.status_label)
        else:
            self.status_label = None

        # 时间
        time_lbl = QLabel(_format_time_str(self.message.get("send_time")))
        time_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        bottom_row.addWidget(time_lbl)

        # 群聊已读回执（仅针对开启了回执的消息）
        if is_group and self.is_mine and self.message.get("receipt"):
            self.readed_label = self._create_readed_label()
            bottom_row.addWidget(self.readed_label)
        else:
            self.readed_label = None

        if not self.is_mine:
            bottom_row.addStretch(1)

        col.addLayout(bottom_row)

        if self.is_mine:
            outer.addLayout(col)
            outer.addWidget(avatar)
        else:
            outer.addWidget(avatar)
            outer.addLayout(col)

    def _create_bubble(self) -> QWidget:
        t = int(self.message.get("type", 0))
        if t == MessageType.TEXT:
            return self._create_text_bubble()
        if t == MessageType.IMAGE:
            return self._create_image_bubble()
        if t == MessageType.FILE:
            return self._create_file_bubble()
        if t == MessageType.AUDIO:
            return self._create_audio_bubble()
        if t == MessageType.USER_CARD:
            return self._create_user_card_bubble()
        if t == MessageType.GROUP_CARD:
            return self._create_group_card_bubble()
        if t == MessageType.STICKER:
            return self._create_sticker_bubble()
        if t == MessageType.LOCATION:
            return self._create_location_bubble()
        if t == MessageType.VIDEO:
            return self._create_video_bubble()
        if t == MessageType.FORWARD:
            return self._create_forward_bubble()
        if t in (MessageType.ACT_RT_VOICE, MessageType.RTC_CALL_VOICE):
            return self._create_action_bubble("语音通话")
        if t in (MessageType.ACT_RT_VIDEO, MessageType.RTC_CALL_VIDEO):
            return self._create_action_bubble("视频通话")
        return self._create_text_bubble()

    def _base_bubble_style(self) -> str:
        if self.is_mine:
            bg = COLORS['msg_self_bg']
            fg = COLORS['msg_self_text']
            border = "none"
        else:
            bg = COLORS['msg_other_bg']
            fg = COLORS['msg_other_text']
            border = f"1px solid {COLORS['border_strong']}"
        return f"""
            background-color: {bg};
            color: {fg};
            border: {border};
            border-radius: {RADIUS['bubble']};
        """

    def _create_quote_label(self, quote: Dict) -> QLabel:
        from core.models import Message
        qmsg = Message(quote) if isinstance(quote, dict) else None
        text = ""
        if qmsg:
            text = qmsg.preview()
        elif isinstance(quote, dict):
            text = quote.get("content", "") or "[引用消息]"
        text = text[:60] + "..." if len(text) > 60 else text
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setMaximumWidth(460)
        lbl.setStyleSheet(f"""
            color: {COLORS['text_muted']};
            background-color: {COLORS['bg_hover']};
            border-left: 3px solid {COLORS['primary']};
            padding: 4px 8px;
            font-size: {FONTS['small']};
            border-radius: 2px;
        """)
        return lbl

    def _create_text_bubble(self, text: str = None) -> QLabel:
        if text is None:
            text = self.message.get("content", "")
        text = self._render_emotion_text(text)
        w = QLabel(text)
        w.setWordWrap(True)
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        w.setMaximumWidth(480)
        w.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        w.setStyleSheet(self._base_bubble_style() + f"""
            padding: 9px 12px;
            font-size: {FONTS['body']};
            line-height: 1.5;
        """)
        return w

    def _render_emotion_text(self, text: str) -> str:
        if not text:
            return text
        # 与 core.enums.EMO_TEXT_LIST 保持一致
        mapping = {
            "[六六六]": "6️⃣", "[微笑]": "🙂", "[抱心]": "🫶", "[捂脸]": "🤦",
            "[点赞]": "👍", "[笑哭]": "😂", "[读书]": "📖", "[听歌]": "🎧",
            "[期待]": "🤩", "[飞吻]": "😘", "[吃瓜]": "🍉", "[可怜]": "🥺",
            "[惊讶]": "😲", "[生气]": "😠", "[困]": "😪", "[思考]": "🤔",
            "[拜托]": "🙏", "[怒火]": "🤬", "[笑指]": "😆", "[疑惑]": "😕",
            "[书呆]": "🤓", "[晕]": "😵", "[星眼]": "🤩", "[伤心]": "💔",
            "[无语]": "😑", "[好的]": "👌", "[比耶]": "✌️", "[呲牙]": "😁",
            "[奶茶]": "🧋", "[放大]": "🔍", "[大哭]": "😭", "[庆祝]": "🎉",
            "[花痴]": "😍", "[闭嘴]": "🤐", "[吐舌]": "😛", "[鼻涕]": "🤧",
            "[爆头]": "🤯", "[喊话]": "📢", "[吐彩]": "🤮", "[嘘]": "🤫",
            "[酷笑]": "😎", "[斜眼]": "😒", "[憨笑]": "😅", "[担心]": "😟",
            "[心动]": "💓", "[害羞]": "😳", "[祈祷]": "🙏", "[土豪]": "🤑",
            "[发财]": "🧧", "[叹气]": "😮‍💨", "[紧张]": "😰", "[口罩]": "😷",
            "[鼓掌]": "👏", "[挥手]": "👋", "[耶]": "✌️", "[比心]": "🫰",
            "[OK]": "👌", "[指上]": "☝️", "[指右]": "👉", "[摇滚]": "🤘",
            "[合十]": "🙏", "[碰拳]": "👊", "[握拳]": "✊", "[赞]": "👍",
            "[倒赞]": "👎", "[六]": "6️⃣", "[大便]": "💩", "[蛋糕]": "🎂",
            "[红包]": "🧧", "[礼花]": "🎉", "[咖啡]": "☕", "[西瓜]": "🍉",
            "[月亮]": "🌙",
        }
        for k, v in mapping.items():
            text = text.replace(k, v)
        return text

    def _create_image_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        url = data.get("originUrl") or data.get("url") or data.get("thumbUrl") or ""
        label = _AsyncImageLabel(url, self)
        label.clicked.connect(lambda: self._open_full_image(url))
        return label

    def _create_file_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        name = data.get("name", "未知文件")
        size = data.get("size", 0)
        url = data.get("url", "")
        container = QFrame()
        container.setCursor(Qt.CursorShape.PointingHandCursor)
        container.setStyleSheet(self._base_bubble_style() + f"""
            padding: 10px 12px;
        """)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        icon = QLabel("文件")
        icon.setStyleSheet(f"""
            color: {COLORS['primary']};
            font-size: 12px;
            font-weight: 600;
            border: 1px solid {COLORS['primary']};
            border-radius: {RADIUS['xs']};
            padding: 2px 5px;
        """)
        layout.addWidget(icon)

        info = QVBoxLayout()
        info.setSpacing(2)
        name_lbl = QLabel(name)
        name_lbl.setStyleSheet(f"color: {COLORS['msg_self_text'] if self.is_mine else COLORS['msg_other_text']}; font-size: {FONTS['body']};")
        name_lbl.setMaximumWidth(260)
        name_lbl.setWordWrap(True)
        size_lbl = QLabel(_human_file_size(size))
        size_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        info.addWidget(name_lbl)
        info.addWidget(size_lbl)
        layout.addLayout(info)

        container.mousePressEvent = lambda e: self._open_url(url) if e.button() == Qt.MouseButton.LeftButton else None
        return container

    def _create_audio_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        duration = data.get("duration", 0)
        url = data.get("url", "")
        btn = QPushButton(f'语音 {duration}"')
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(self._base_bubble_style() + f"""
            padding: 9px 12px;
            font-size: {FONTS['body']};
        """)
        btn.clicked.connect(lambda: self._open_url(url))
        return btn

    def _create_action_bubble(self, label: str) -> QLabel:
        w = QLabel(label)
        w.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            background-color: {COLORS['bg_hover']};
            border-radius: {RADIUS['sm']};
            padding: 5px 12px;
            font-size: {FONTS['caption']};
        """)
        return w

    def _create_user_card_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        name = data.get("nickName") or data.get("userName") or "用户名片"
        avatar = data.get("headImageThumb") or data.get("headImage") or ""
        signature = data.get("signature") or ""
        return self._create_card_bubble("个人名片", name, avatar, signature)

    def _create_group_card_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        name = data.get("name") or "群名片"
        avatar = data.get("headImageThumb") or data.get("headImage") or ""
        count = data.get("memberCount", 0)
        extra = f"{count} 人" if count else ""
        return self._create_card_bubble("群名片", name, avatar, extra)

    def _create_card_bubble(self, tag: str, name: str, avatar_url: str, extra: str) -> QWidget:
        container = QFrame()
        container.setStyleSheet(self._base_bubble_style() + f"""
            padding: 10px 12px;
        """)
        container.setFixedWidth(240)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        avatar = AvatarLabel(name, avatar_url, size=44)
        top.addWidget(avatar)

        info = QVBoxLayout()
        info.setSpacing(2)
        tag_lbl = QLabel(tag)
        tag_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        name_lbl = QLabel(name)
        name_lbl.setStyleSheet(f"color: {COLORS['msg_self_text'] if self.is_mine else COLORS['msg_other_text']}; font-size: {FONTS['body']}; font-weight: 600;")
        name_lbl.setWordWrap(True)
        info.addWidget(tag_lbl)
        info.addWidget(name_lbl)
        if extra:
            extra_lbl = QLabel(extra)
            extra_lbl.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
            info.addWidget(extra_lbl)
        top.addLayout(info, 1)
        layout.addLayout(top)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border_strong']};")
        layout.addWidget(sep)

        tip = QLabel("点击查看名片")
        tip.setStyleSheet(f"color: {COLORS['primary']}; font-size: {FONTS['small']};")
        layout.addWidget(tip)
        return container

    def _create_sticker_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        url = data.get("imageUrl") or data.get("url") or ""
        if not url:
            return self._create_text_bubble("[贴图]")
        lbl = _AsyncImageLabel(url)
        lbl.setMinimumSize(80, 80)
        lbl.setMaximumSize(160, 160)
        return lbl

    def _create_location_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        name = data.get("name") or data.get("address") or "位置"
        lat = data.get("latitude", "")
        lng = data.get("longitude", "")
        container = QFrame()
        container.setCursor(Qt.CursorShape.PointingHandCursor)
        container.setStyleSheet(self._base_bubble_style() + f"""
            padding: 10px 12px;
        """)
        container.setFixedWidth(220)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        title = QLabel("📍 " + name)
        title.setWordWrap(True)
        title.setStyleSheet(f"color: {COLORS['msg_self_text'] if self.is_mine else COLORS['msg_other_text']}; font-size: {FONTS['body']}; font-weight: 600;")
        layout.addWidget(title)

        coords = QLabel(f"{lat},{lng}" if lat and lng else "点击查看地图")
        coords.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['small']};")
        layout.addWidget(coords)

        if lat and lng:
            map_url = f"https://maps.google.com/maps?q={lat},{lng}"
            container.mousePressEvent = lambda e: self._open_url(map_url) if e.button() == Qt.MouseButton.LeftButton else None
        return container

    def _create_video_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        url = data.get("videoUrl") or data.get("url") or ""
        cover = data.get("coverUrl") or ""
        container = QFrame()
        container.setCursor(Qt.CursorShape.PointingHandCursor)
        container.setStyleSheet(self._base_bubble_style() + "padding: 0px;")
        container.setFixedSize(240, 180)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)

        thumb = _AsyncImageLabel(cover or url)
        thumb.setFixedSize(240, 160)
        layout.addWidget(thumb)

        btn = QLabel("▶ 播放视频")
        btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btn.setStyleSheet(f"color: {COLORS['primary']}; font-size: {FONTS['small']};")
        layout.addWidget(btn)

        if url:
            container.mousePressEvent = lambda e: self._open_url(url) if e.button() == Qt.MouseButton.LeftButton else None
        return container

    def _create_forward_bubble(self) -> QWidget:
        data = self.message.get("parsed_content") or {}
        if not data and isinstance(self.message.get("content"), str):
            try:
                data = json.loads(self.message.get("content"))
            except Exception:
                data = {}
        title = data.get("title") or "聊天记录"
        records = data.get("records") or data.get("messages") or []
        container = QFrame()
        container.setStyleSheet(self._base_bubble_style() + f"""
            padding: 10px 12px;
        """)
        container.setFixedWidth(260)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        head = QLabel(f"📃 {title}")
        head.setStyleSheet(f"color: {COLORS['msg_self_text'] if self.is_mine else COLORS['msg_other_text']}; font-size: {FONTS['body']}; font-weight: 600;")
        layout.addWidget(head)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border_strong']};")
        layout.addWidget(sep)

        for idx, rec in enumerate(records[:3]):
            nick = rec.get("sendNickName") or rec.get("name") or ""
            txt = rec.get("content") or ""
            line = QLabel(f"{nick}: {txt[:20]}{'...' if len(txt) > 20 else ''}")
            line.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
            layout.addWidget(line)
        if len(records) > 3:
            more = QLabel(f"还有 {len(records) - 3} 条...")
            more.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['small']};")
            layout.addWidget(more)
        return container

    def _create_status_label(self) -> QLabel:
        status = int(self.message.get("status", 0))
        if status == MessageStatus.FAILED:
            text = "发送失败 · 点击重发"
            color = COLORS['danger']
        elif status == MessageStatus.SENDING:
            text = "发送中..."
            color = COLORS['text_muted']
        elif status == MessageStatus.READED:
            text = "已读"
            color = COLORS['text_muted']
        else:
            text = "未读"
            color = COLORS['text_muted']
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {color}; font-size: {FONTS['tiny']};")
        lbl.setCursor(Qt.CursorShape.PointingHandCursor if status == MessageStatus.FAILED else Qt.CursorShape.ArrowCursor)
        if status == MessageStatus.FAILED:
            lbl.mousePressEvent = lambda e: self.resend.emit(self.message) if e.button() == Qt.MouseButton.LeftButton else None
        return lbl

    def _create_readed_label(self) -> QLabel:
        ok = self.message.get("receipt_ok")
        rc = self.message.get("readed_count", 0)
        if ok:
            text = "全体已读"
            color = COLORS['success']
        else:
            text = f"{rc} 人已读"
            color = COLORS['text_muted']
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {color}; font-size: {FONTS['tiny']};")
        lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        lbl.mousePressEvent = lambda e: self.show_readed.emit(self.message) if e.button() == Qt.MouseButton.LeftButton else None
        return lbl

    def refresh_status(self):
        if self.status_label:
            old = self.status_label
            self.status_label = self._create_status_label()
            layout = old.parentWidget().layout()
            idx = layout.indexOf(old)
            layout.removeWidget(old)
            old.deleteLater()
            layout.insertWidget(idx, self.status_label, alignment=Qt.AlignmentFlag.AlignRight)
        if self.readed_label:
            old = self.readed_label
            self.readed_label = self._create_readed_label()
            layout = old.parentWidget().layout()
            idx = layout.indexOf(old)
            layout.removeWidget(old)
            old.deleteLater()
            layout.insertWidget(idx, self.readed_label, alignment=Qt.AlignmentFlag.AlignRight)

    def _show_context_menu(self, pos: QPoint):
        menu = QMenu(self)
        t = int(self.message.get("type", 0))
        if t == MessageType.TEXT:
            copy = menu.addAction("复制")
            copy.triggered.connect(self._copy_content)
        quote = menu.addAction("引用")
        quote.triggered.connect(lambda: self.quote_message.emit(self.message))
        if 0 <= t <= 9:
            forward = menu.addAction("转发")
            forward.triggered.connect(lambda: self.forward_message.emit(self.message))
        if self.message.get("id"):
            favorite = menu.addAction("收藏")
            favorite.triggered.connect(lambda: self.favorite.emit(int(self.message.get("id") or 0)))
        delete = menu.addAction("删除")
        delete.triggered.connect(lambda: self.delete_local.emit(int(self.message.get("id") or 0)))
        if self.is_mine and self.message.get("id"):
            recall = menu.addAction("撤回")
            recall.triggered.connect(lambda: self.recalled.emit(int(self.message.get("id") or 0)))
        menu.exec(self.mapToGlobal(pos))

    def _copy_content(self):
        text = self.message.get("content", "")
        if text:
            QApplication.clipboard().setText(str(text))

    def _open_full_image(self, url: str):
        if not url:
            return
        dlg = FullImageDialog(url, self.window())
        dlg.exec()

    def _open_url(self, url: str):
        if not url:
            return
        if url.startswith("http"):
            QDesktopServices.openUrl(QUrl(url))
        elif os.path.exists(url):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(url)))


class ChatWidget(QWidget):
    """聊天区域：顶栏 + 消息流 + 底部工具栏/输入框/发送按钮"""

    send_message = Signal(str, int, list, dict)  # text, receipt, at_user_ids, quote_message
    send_image = Signal(str)
    send_file = Signal(str)
    send_audio = Signal(str, int)  # path, duration_seconds
    send_sticker = Signal(int, str)  # sticker_id, image_url
    recall_message = Signal(int)
    delete_message = Signal(int)
    favorite_message = Signal(int)
    forward_message = Signal(dict)  # message dict
    search_requested = Signal()
    group_info_requested = Signal(int, str)  # group_id, group_name
    load_more_requested = Signal()
    private_call_requested = Signal(int, str, str)  # user_id, user_name, mode(video/audio)
    group_call_requested = Signal(int, str)  # group_id, group_name
    show_favorites_requested = Signal()
    show_readed_requested = Signal(dict)  # message dict

    def __init__(self, client_manager=None, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.chat_id: Optional[int] = None
        self.chat_name: str = ""
        self.is_group: bool = False
        self.my_user_id: int = 0
        self.chat_head_image: str = ""
        self._group_members_map: Dict[int, Dict] = {}
        self._owner_id: int = 0
        self._is_receipt: bool = True
        self._quote_message: Optional[Dict] = None
        self._at_map: Dict[str, int] = {}  # name -> id
        self._at_panel: Optional[AtPanel] = None
        self._emotion_panel: Optional[EmotionPanel] = None
        self._sticker_panel: Optional["StickerPanel"] = None

        # 历史消息分页状态
        self._history_min_seq_no: int = 0
        self._history_max_seq_no: int = 0
        self._history_has_more: bool = False
        self._history_loading: bool = False
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ===== 顶栏 =====
        self.header = QWidget()
        self.header.setFixedHeight(56)
        self.header.setStyleSheet(f"background-color: {COLORS['bg']};")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(20, 0, 20, 0)
        header_layout.setSpacing(10)

        title_container = QWidget()
        title_container.setStyleSheet("background-color: transparent;")
        title_layout = QVBoxLayout(title_container)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(2)

        self.title_label = QLabel("请选择聊天")
        self.title_label.setStyleSheet(f"color: {COLORS['text']}; font-size: {FONTS['title']}; font-weight: 600;")
        title_layout.addWidget(self.title_label)

        self.online_status_label = QLabel("")
        self.online_status_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        title_layout.addWidget(self.online_status_label)
        header_layout.addWidget(title_container)

        self.header_right = QHBoxLayout()
        self.header_right.setSpacing(8)
        self.btn_search = QPushButton("🔍")
        self.btn_search.setFixedSize(32, 32)
        self.btn_search.setStyleSheet(self._icon_btn_style())
        self.btn_search.setToolTip("搜索聊天记录")
        self.btn_search.hide()
        self.btn_search.clicked.connect(self.search_requested.emit)
        self.header_right.addWidget(self.btn_search)

        self.btn_more = QPushButton("···")
        self.btn_more.setFixedSize(32, 32)
        self.btn_more.setStyleSheet(self._icon_btn_style())
        self.btn_more.setToolTip("群聊信息")
        self.btn_more.hide()
        self.btn_more.clicked.connect(self._on_more_clicked)
        self.header_right.addWidget(self.btn_more)
        header_layout.addLayout(self.header_right)

        layout.addWidget(self.header)

        # 顶部分割线
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {COLORS['border']};")
        layout.addWidget(sep)

        # ===== 消息流 =====
        self.messages_scroll = QScrollArea()
        self.messages_scroll.setWidgetResizable(True)
        self.messages_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.messages_scroll.setStyleSheet("""
            QScrollArea { border: none; background-color: transparent; }
            QScrollBar:vertical { background-color: transparent; width: 8px; margin: 0; }
            QScrollBar::handle:vertical { background-color: #202225; border-radius: 4px; min-height: 40px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)

        self.messages_container = QWidget()
        self.messages_container.setStyleSheet(f"background-color: {COLORS['bg']};")
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.setContentsMargins(0, 8, 0, 8)
        self.messages_layout.setSpacing(0)

        # 加载更多历史消息按钮（固定在消息列表顶部）
        self._load_more_btn = QPushButton("加载更多")
        self._load_more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._load_more_btn.setStyleSheet(f"""
            QPushButton {{
                color: {COLORS['primary']};
                background-color: transparent;
                border: none;
                padding: 8px;
                font-size: {FONTS['small']};
            }}
            QPushButton:hover {{ color: {COLORS['primary_hover']}; }}
        """)
        self._load_more_btn.clicked.connect(self._on_load_more_clicked)
        self._load_more_btn.hide()
        self.messages_layout.addWidget(self._load_more_btn)

        # 底部弹性空间，将消息从底部向上排列，最新消息在最下方
        self.messages_layout.addStretch(1)

        self.messages_scroll.setWidget(self.messages_container)
        layout.addWidget(self.messages_scroll, 1)
        self.messages_scroll.verticalScrollBar().valueChanged.connect(self._on_scroll_value_changed)

        # ===== 底部输入区（参考 ChatBox.vue / ChatInput.vue） =====
        self.footer = QWidget()
        self.footer.setFixedHeight(220)
        self.footer.setStyleSheet(f"background-color: {COLORS['bg']};")
        footer_layout = QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(0)

        # 引用条
        self.quote_bar = QWidget()
        self.quote_bar.setFixedHeight(34)
        self.quote_bar.hide()
        quote_layout = QHBoxLayout(self.quote_bar)
        quote_layout.setContentsMargins(16, 4, 16, 4)
        self.quote_label = QLabel("")
        self.quote_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        quote_layout.addWidget(self.quote_label, 1)
        btn_close_quote = QPushButton("×")
        btn_close_quote.setFixedSize(20, 20)
        btn_close_quote.setStyleSheet(f"""
            QPushButton {{ color: {COLORS['text_secondary']}; background: transparent; border: none; font-size: 16px; }}
            QPushButton:hover {{ color: {COLORS['text']}; }}
        """)
        btn_close_quote.clicked.connect(self._clear_quote)
        quote_layout.addWidget(btn_close_quote)
        footer_layout.addWidget(self.quote_bar)

        # 工具栏（图标按钮，与网页版一致）
        toolbar = QWidget()
        toolbar.setFixedHeight(44)
        toolbar.setStyleSheet(f"""
            background-color: {COLORS['bg']}; 
            border-top: 2px solid {COLORS['border']};
        """)
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(8, 6, 8, 6)
        toolbar_layout.setSpacing(12)
        toolbar_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.tool_buttons: Dict[str, QPushButton] = {}
        tool_defs = [
            ("emoji", "😊", "表情", self._on_emotion),
            ("sticker", "🙂", "表情包", self._on_sticker),
            ("fav", "☆", "收藏", self._on_fav),
            ("image", "🖼", "发送图片", self._on_image),
            ("file", "📎", "发送文件", self._on_file),
            ("receipt", "✓", "回执消息", self._on_receipt_toggle),
            ("voice", "🎤", "发送语音", self._on_voice),
            ("voice_call", "📞", "语音通话", self._on_voice_call),
            ("group_call", "👥", "多人通话", self._on_group_call),
            ("video_call", "📹", "视频通话", self._on_video_call),
            ("history", "🕐", "聊天记录", self._on_history),
        ]
        for key, icon, tip, slot in tool_defs:
            btn = QPushButton(icon)
            btn.setFixedSize(32, 32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.setProperty("tool_key", key)
            is_checkable = key == "receipt"
            if is_checkable:
                btn.setCheckable(True)
            btn.setStyleSheet(self._icon_btn_style(is_checkable))
            btn.clicked.connect(slot)
            self.tool_buttons[key] = btn
            toolbar_layout.addWidget(btn)

        # 默认隐藏回执/多人通话，按聊天类型动态显示
        self.tool_buttons["receipt"].setVisible(False)
        self.tool_buttons["group_call"].setVisible(False)
        self.tool_buttons["voice_call"].setVisible(False)
        self.tool_buttons["video_call"].setVisible(False)

        toolbar_layout.addStretch(1)
        footer_layout.addWidget(toolbar)

        # 发送内容区：输入区 + 发送按钮
        send_content_area = QWidget()
        send_content_area.setStyleSheet(f"background-color: {COLORS['bg']};")
        send_area_layout = QHBoxLayout(send_content_area)
        send_area_layout.setContentsMargins(10, 0, 10, 10)
        send_area_layout.setSpacing(10)

        # 输入区容器（带拖拽遮罩，参考 ChatInput.vue）
        self.input_container = QWidget()
        self.input_container.setStyleSheet(f"""
            QWidget {{
                background-color: {COLORS['bg_input']};
                border-radius: {RADIUS['md']};
            }}
        """)
        self.input_stack = QStackedLayout(self.input_container)
        self.input_stack.setContentsMargins(0, 0, 0, 0)
        self.input_stack.setSpacing(0)
        self.input_stack.setStackingMode(QStackedLayout.StackingMode.StackOne)

        self.input_edit = QTextEdit()
        self.input_edit.setPlaceholderText("请输入消息（按Ctrl+Enter键换行）")
        self.input_edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.input_edit.setStyleSheet(f"""
            QTextEdit {{
                background-color: transparent;
                border: none;
                color: {COLORS['text']};
                font-size: {FONTS['body']};
                padding: 8px;
            }}
        """)
        self.input_edit.keyPressEvent = self._on_input_key
        self.input_edit.textChanged.connect(self._on_input_text_changed)
        # 拖拽
        self.input_edit.dragEnterEvent = self._on_drag_enter
        self.input_edit.dragMoveEvent = self._on_drag_move
        self.input_edit.dragLeaveEvent = self._on_drag_leave
        self.input_edit.dropEvent = self._on_drop

        # 拖拽遮罩
        self.drag_mask = QLabel("松开鼠标以添加文件")
        self.drag_mask.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drag_mask.setStyleSheet(f"""
            background-color: {COLORS['primary_light']};
            color: {COLORS['primary']};
            border-radius: {RADIUS['md']};
            font-size: {FONTS['body']};
            font-weight: 600;
        """)
        self.input_stack.addWidget(self.input_edit)
        self.input_stack.addWidget(self.drag_mask)
        self.input_stack.setCurrentWidget(self.input_edit)

        send_area_layout.addWidget(self.input_container, 1)

        # 发送按钮（与网页版 el-button--primary 一致）
        self.send_btn = QPushButton("🚀 发送")
        self.send_btn.setFixedHeight(36)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['md']};
                font-size: {FONTS['body']};
                font-weight: 500;
                padding: 0 16px;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
            QPushButton:pressed {{ background-color: {COLORS['primary_active']}; }}
            QPushButton:disabled {{ background-color: {COLORS['bg_hover']}; color: {COLORS['text_muted']}; }}
        """)
        self.send_btn.clicked.connect(self._on_send_clicked)
        send_area_layout.addWidget(self.send_btn, alignment=Qt.AlignmentFlag.AlignBottom)

        footer_layout.addWidget(send_content_area, 1)
        layout.addWidget(self.footer)

        # 浮层面板
        self._emotion_panel = EmotionPanel(self)
        self._emotion_panel.emoji_selected.connect(self._insert_emoji)
        self._emotion_panel.hide()

        from .sticker_panel import StickerPanel
        self._sticker_panel = StickerPanel(self.client_manager, self)
        self._sticker_panel.sticker_selected.connect(self._insert_sticker)
        self._sticker_panel.hide()

        self._at_panel = AtPanel(self)
        self._at_panel.member_selected.connect(self._on_at_selected)
        self._at_panel.hide()

    def _icon_btn_style(self, checkable: bool = False) -> str:
        return f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: none;
                border-radius: {RADIUS['sm']};
                font-size: 16px;
                padding: 0;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['primary']};
            }}
            QPushButton:checked {{
                color: {COLORS['primary']};
                background-color: {COLORS['primary_dim']};
            }}
        """

    # ===== 公共接口 =====
    def _on_more_clicked(self):
        if self.is_group and self.chat_id:
            self.group_info_requested.emit(self.chat_id, self.chat_name)

    def set_chat(self, chat_id: int, chat_name: str, is_group: bool, my_user_id: int,
                 avatar_url: str = ""):
        self.chat_id = chat_id
        self.chat_name = chat_name
        self.is_group = is_group
        self.my_user_id = my_user_id
        self.chat_head_image = avatar_url or ""
        self.title_label.setText(chat_name)
        # 群聊不显示在线状态，私聊默认未知
        self.set_online_status(None)
        self.btn_search.setVisible(bool(chat_id))
        self.btn_more.setVisible(is_group)
        # 根据聊天类型显隐工具按钮（与 ChatBox.vue 一致）
        self.tool_buttons["receipt"].setVisible(is_group)
        self.tool_buttons["group_call"].setVisible(is_group)
        self.tool_buttons["voice_call"].setVisible(not is_group)
        self.tool_buttons["video_call"].setVisible(not is_group)
        # 复位回执状态
        self._is_receipt = False
        receipt_btn = self.tool_buttons.get("receipt")
        if receipt_btn:
            receipt_btn.setChecked(False)
            receipt_btn.setStyleSheet(self._icon_btn_style(checkable=True))
        self._quote_message = None
        self._at_map.clear()
        self._quote_bar()
        self.clear_chat()

    def set_online_status(self, online: Optional[bool]):
        if online is None:
            self.online_status_label.setText("")
        elif online:
            self.online_status_label.setText("在线")
            self.online_status_label.setStyleSheet(f"color: {COLORS['success']}; font-size: {FONTS['tiny']};")
        else:
            self.online_status_label.setText("离线")
            self.online_status_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")

    def set_group_members(self, owner_id: int, members: List[Dict]):
        self._owner_id = owner_id
        self._group_members_map = {}
        for m in members:
            uid = m.get("userId") or m.get("id")
            if uid:
                self._group_members_map[int(uid)] = m

    def set_messages(self, messages: List[Dict], my_user_id: int):
        self.my_user_id = my_user_id
        self._clear_messages()
        prev_time = None
        for msg in messages:
            cur_time = self._msg_time(msg.get("send_time"))
            if prev_time and cur_time and (cur_time - prev_time > 600):
                self._add_center_tip(TimeTip(_format_time_str(msg.get("send_time"))))
            self.add_message(msg, is_mine=(msg.get("send_id") == my_user_id), _is_history=True)
            prev_time = cur_time
        QTimer.singleShot(100, self._scroll_to_bottom)

    def add_message(self, message: Dict, is_mine: bool = False, _is_history: bool = False):
        # 根据消息 id 去重（WebSocket 可能推送已经本地插入的消息）
        msg_id = message.get("id")
        if msg_id and self._find_bubble(int(msg_id)):
            return
        t = int(message.get("type", 0))
        if t == MessageType.TIP_TIME:
            txt = message.get("content") or _format_time_str(message.get("send_time"))
            self._add_center_tip(TimeTip(txt))
            return
        if t in (MessageType.TIP_TEXT, MessageType.SYSTEM):
            self._add_center_tip(SystemTip(message.get("content", "")))
            return
        if t in (MessageType.READED, MessageType.RECEIPT):
            return
        # 好友/群组状态类消息显示为系统提示，而不是 raw JSON 气泡
        if t in (
            MessageType.FRIEND_NEW, MessageType.FRIEND_DEL,
            MessageType.FRIEND_ONLINE, MessageType.FRIEND_DND,
            MessageType.GROUP_NEW, MessageType.GROUP_DEL, MessageType.GROUP_DND,
        ):
            from core.models import Message
            preview = Message(message, is_group=message.get("is_group", False)).preview()
            self._add_center_tip(SystemTip(preview))
            # 在线状态变更时同步刷新顶部在线标识
            if t == MessageType.FRIEND_ONLINE and not is_mine:
                try:
                    data = json.loads(message.get("content", "{}")) if isinstance(message.get("content"), str) else message.get("content", {})
                    self.set_online_status(bool(data.get("online", False)))
                except Exception:
                    pass
            return

        bubble = MessageBubble(
            message, is_mine, self.my_user_id,
            self._group_members_map, self.chat_head_image
        )
        bubble.recalled.connect(self.recall_message.emit)
        bubble.delete_local.connect(self.delete_message.emit)
        bubble.favorite.connect(self.favorite_message.emit)
        bubble.quote_message.connect(self._set_quote)
        bubble.forward_message.connect(lambda msg: self.forward_message.emit(msg))
        bubble.resend.connect(lambda msg: self._on_resend(msg))
        bubble.show_readed.connect(lambda msg: self.show_readed_requested.emit(msg))
        # 插入到 stretch 之前
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, bubble)
        if not _is_history:
            self._scroll_to_bottom()

    def update_message(self, msg_id: int, updates: Dict):
        if not msg_id:
            return
        if updates.get("recalled"):
            # 替换为撤回提示
            self._replace_with_tip(msg_id, f"{updates.get('recallBy') or '对方'} 撤回了一条消息")
            return
        bubble = self._find_bubble(msg_id)
        if bubble:
            for k, v in updates.items():
                bubble.message[k] = v
            bubble.refresh_status()

    def mark_mine_messages_readed(self):
        """将当前聊天中所有我发送的消息标记为已读"""
        for i in range(self.messages_layout.count()):
            item = self.messages_layout.itemAt(i)
            if not item:
                continue
            w = item.widget()
            if isinstance(w, MessageBubble) and w.is_mine:
                w.message["status"] = MessageStatus.READED
                w.refresh_status()

    def remove_message(self, msg_id: int):
        bubble = self._find_bubble(msg_id)
        if bubble:
            self.messages_layout.removeWidget(bubble)
            bubble.deleteLater()

    def clear_chat(self):
        self._clear_messages()

    # ===== 内部方法 =====
    def _clear_messages(self):
        # 保留加载更多按钮（索引 0）和底部 stretch（最后一个）
        while self.messages_layout.count() > 2:
            item = self.messages_layout.takeAt(1)
            w = item.widget()
            if w is self._load_more_btn:
                # 若按钮被移位，重新放回顶部
                self.messages_layout.insertWidget(0, self._load_more_btn)
                continue
            if w:
                w.deleteLater()
        # 确保按钮在最顶部
        if self.messages_layout.indexOf(self._load_more_btn) != 0:
            self.messages_layout.removeWidget(self._load_more_btn)
            self.messages_layout.insertWidget(0, self._load_more_btn)
        self._history_min_seq_no = 0
        self._history_max_seq_no = 0
        self._history_has_more = False
        self._history_loading = False
        self._load_more_btn.hide()

    def _replace_with_tip(self, msg_id: int, text: str):
        bubble = self._find_bubble(msg_id)
        if not bubble:
            return
        idx = self.messages_layout.indexOf(bubble)
        self.messages_layout.removeWidget(bubble)
        bubble.deleteLater()
        self._add_center_tip(SystemTip(text), idx=idx)

    def _add_center_tip(self, widget: QWidget, idx: int = -1):
        row = QWidget()
        row.setStyleSheet("background-color: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 4, 0, 4)
        h.addStretch(1)
        h.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        h.addStretch(1)
        if idx < 0:
            self.messages_layout.insertWidget(self.messages_layout.count() - 1, row)
        else:
            self.messages_layout.insertWidget(idx, row)

    def _find_bubble(self, msg_id: int):
        for i in range(self.messages_layout.count()):
            w = self.messages_layout.itemAt(i).widget()
            if isinstance(w, MessageBubble) and w.message.get("id") == msg_id:
                return w
        return None

    def _msg_time(self, t) -> Optional[int]:
        try:
            ts = int(t)
            if ts > 1_000_000_000_000:
                ts = ts // 1000
            return ts
        except Exception:
            return None

    def _scroll_to_bottom(self):
        """滚动到最新消息，等待布局完成后再执行"""
        def _do_scroll():
            self.messages_container.adjustSize()
            vsb = self.messages_scroll.verticalScrollBar()
            vsb.setValue(vsb.maximum())
        QTimer.singleShot(0, _do_scroll)
        QTimer.singleShot(50, _do_scroll)
        QTimer.singleShot(100, _do_scroll)

    def _on_load_more_clicked(self):
        if not self._history_loading and self._history_has_more:
            self.load_more_requested.emit()

    def _on_scroll_value_changed(self, value: int):
        if value <= 30 and self._history_has_more and not self._history_loading:
            self.load_more_requested.emit()

    def set_history_state(self, min_seq: int, max_seq: int, has_more: bool):
        self._history_min_seq_no = min_seq
        self._history_max_seq_no = max_seq
        self._history_has_more = has_more
        self._history_loading = False
        self._load_more_btn.setVisible(has_more)

    def estimate_visible_capacity(self) -> int:
        """根据消息区可视高度估算一屏能容纳的消息条数"""
        scroll_height = self.messages_scroll.height()
        if scroll_height <= 0:
            scroll_height = 500
        # 普通文本消息平均高度约 80px（含时间/状态行）
        avg_height = 80
        return max(scroll_height // avg_height, 5)

    def set_history_has_more(self, has_more: bool):
        self._history_has_more = has_more
        self._history_loading = False
        self._load_more_btn.setVisible(has_more)

    def prepend_messages(self, messages: List[Dict]):
        """在顶部追加更旧的历史消息（messages 按时间升序）"""
        if not messages:
            return
        # 保存滚动位置，避免插入后跳到底部
        vsb = self.messages_scroll.verticalScrollBar()
        old_max = vsb.maximum()
        old_val = vsb.value()
        # 计算插入位置：load_more_btn(0) 之后
        insert_idx = 1
        # 要维持升序，逆序插入到固定位置
        for msg in reversed(messages):
            t = int(msg.get("type", 0))
            if t == MessageType.TIP_TIME:
                txt = msg.get("content") or _format_time_str(msg.get("send_time"))
                row = self._create_center_tip_row(TimeTip(txt))
                self.messages_layout.insertWidget(insert_idx, row)
            elif t in (MessageType.TIP_TEXT, MessageType.SYSTEM):
                row = self._create_center_tip_row(SystemTip(msg.get("content", "")))
                self.messages_layout.insertWidget(insert_idx, row)
            elif t in (MessageType.READED, MessageType.RECEIPT):
                continue
            else:
                bubble = MessageBubble(
                    msg, msg.get("send_id") == self.my_user_id, self.my_user_id,
                    self._group_members_map, self.chat_head_image
                )
                bubble.recalled.connect(self.recall_message.emit)
                bubble.delete_local.connect(self.delete_message.emit)
                bubble.favorite.connect(self.favorite_message.emit)
                bubble.quote_message.connect(self._set_quote)
                bubble.forward_message.connect(lambda msg: self.forward_message.emit(msg))
                bubble.resend.connect(lambda m: self._on_resend(m))
                bubble.show_readed.connect(lambda msg: self.show_readed_requested.emit(msg))
                self.messages_layout.insertWidget(insert_idx, bubble)

        # 恢复滚动位置，保持用户浏览位置不变
        def _restore_scroll():
            new_max = vsb.maximum()
            vsb.setValue(old_val + max(0, new_max - old_max))
        QTimer.singleShot(0, _restore_scroll)

    def _create_center_tip_row(self, widget: QWidget) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background-color: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 4, 0, 4)
        h.addStretch(1)
        h.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        h.addStretch(1)
        return row

    def _set_quote(self, message: Dict):
        self._quote_message = message
        text = message.get("content", "")[:40]
        self.quote_label.setText(f"引用: {text}")
        self.quote_bar.show()

    def _clear_quote(self):
        self._quote_message = None
        self.quote_bar.hide()

    def _quote_bar(self):
        if self._quote_message:
            text = self._quote_message.get("content", "")[:40]
            self.quote_label.setText(f"引用: {text}")
            self.quote_bar.show()
        else:
            self.quote_bar.hide()

    def _on_input_key(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                self.input_edit.insertPlainText("\n")
            else:
                self._on_send_clicked()
            return
        QTextEdit.keyPressEvent(self.input_edit, event)

    def _on_input_text_changed(self):
        text = self.input_edit.toPlainText()
        # 检测末尾的 @ 触发 @ 面板
        if text.endswith("@") and self.is_group and self._group_members_map:
            self._show_at_panel()
        # 更新 at_map：只保留当前文本中存在的 @name
        new_map = {}
        for name, uid in self._at_map.items():
            if f"@{name}" in text:
                new_map[name] = uid
        self._at_map = new_map

    def _show_at_panel(self):
        members = []
        members.append({"userId": -1, "showNickName": "全体成员"})
        for uid, m in self._group_members_map.items():
            if uid == self.my_user_id:
                continue
            members.append({
                "userId": uid,
                "showNickName": m.get("showNickName") or m.get("remarkNickName") or str(uid),
            })
        self._at_panel.set_members(members)
        pos = self.input_edit.mapToGlobal(QPoint(0, -min(240, 40 + len(members) * 40)))
        self._at_panel.move(pos)
        self._at_panel.show()
        self._at_panel.raise_()
        self._at_panel.setFocus()

    def _on_at_selected(self, member: Dict):
        self._at_panel.hide()
        name = member.get("showNickName") or member.get("remarkNickName") or ""
        uid = member.get("userId")
        if uid is not None and name:
            self._at_map[name] = uid
        cursor = self.input_edit.textCursor()
        # 插入带 @ 前缀的名称，确保发送时能识别 at_user_ids
        cursor.insertText(f"@{name} ")
        self.input_edit.setFocus()

    def _insert_emoji(self, code: str):
        self._emotion_panel.hide()
        cursor = self.input_edit.textCursor()
        cursor.insertText(code)
        self.input_edit.setFocus()

    def _on_receipt_toggle(self):
        receipt_btn = self.tool_buttons.get("receipt")
        if not receipt_btn:
            return
        self._is_receipt = receipt_btn.isChecked()
        receipt_btn.setToolTip("回执消息（已开启）" if self._is_receipt else "回执消息")
        receipt_btn.setStyleSheet(self._icon_btn_style(checkable=True))

    def _on_send_clicked(self):
        text = self.input_edit.toPlainText().strip()
        if not text or not self.chat_id:
            return
        at_ids = [uid for name, uid in self._at_map.items() if f"@{name}" in text]
        receipt = 1 if (self.is_group and self._is_receipt) else 0
        quote = self._quote_message
        self.send_message.emit(text, receipt, at_ids, quote or {})
        self.input_edit.clear()
        self._at_map.clear()
        self._clear_quote()

    def _on_resend(self, msg: Dict):
        # 删除旧气泡并重新发送
        msg_id = msg.get("id")
        if msg_id:
            self.remove_message(int(msg_id))
        text = msg.get("content", "")
        self.input_edit.setPlainText(text)
        self._on_send_clicked()

    def _on_emotion(self):
        btn = self.sender()
        if btn:
            pos = btn.mapToGlobal(QPoint(0, -280))
            self._emotion_panel.move(pos)
        self._emotion_panel.show()
        self._emotion_panel.raise_()

    def _on_sticker(self):
        btn = self.sender()
        if btn:
            pos = btn.mapToGlobal(QPoint(0, -330))
            self._sticker_panel.move(pos)
        self._sticker_panel.refresh()
        self._sticker_panel.show()
        self._sticker_panel.raise_()

    def _insert_sticker(self, sticker_id: int, image_url: str):
        if not self.chat_id or not sticker_id:
            return
        self.send_sticker.emit(sticker_id, image_url)

    def _on_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择图片", "", "图片 (*.png *.jpg *.jpeg *.gif *.webp)")
        if path:
            self.send_image.emit(path)

    def _on_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择文件")
        if path:
            self.send_file.emit(path)

    def _on_fav(self):
        """点击收藏按钮：打开收藏页面"""
        self.show_favorites_requested.emit()

    def _on_voice(self):
        """语音消息：打开录音弹窗录制并发送"""
        from .voice_recorder_dialog import VoiceRecorderDialog
        if not self.chat_id:
            return
        dlg = VoiceRecorderDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.audio_path:
            self.send_audio.emit(dlg.audio_path, getattr(dlg, "duration_ms", 0) // 1000)

    def _on_voice_call(self):
        if self.is_group or not self.chat_id:
            return
        self.private_call_requested.emit(self.chat_id, self.chat_name, "audio")

    def _on_video_call(self):
        if self.is_group or not self.chat_id:
            return
        self.private_call_requested.emit(self.chat_id, self.chat_name, "video")

    def _on_group_call(self):
        if not self.is_group or not self.chat_id:
            return
        self.group_call_requested.emit(self.chat_id, self.chat_name)

    def get_messages(self) -> List[Dict]:
        """获取当前显示的消息列表（用于本地搜索）"""
        result = []
        for i in range(self.messages_layout.count()):
            w = self.messages_layout.itemAt(i).widget()
            if isinstance(w, MessageBubble):
                result.append(w.message)
        return result

    def scroll_to_message(self, msg_id: int):
        """滚动并高亮指定消息"""
        target = None
        for i in range(self.messages_layout.count()):
            w = self.messages_layout.itemAt(i).widget()
            if isinstance(w, MessageBubble) and w.message.get("id") == msg_id:
                target = w
                break
        if not target:
            return
        self.messages_scroll.ensureWidgetVisible(target)
        target.setStyleSheet(f"""
            MessageBubble {{
                border: 2px solid {COLORS['primary']};
                border-radius: {RADIUS['sm']};
            }}
        """)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, lambda: target.setStyleSheet(""))

    def _on_history(self):
        self.search_requested.emit()

    def _on_drag_enter(self, event):
        if event.mimeData().hasUrls():
            self.input_stack.setCurrentWidget(self.drag_mask)
            event.acceptProposedAction()

    def _on_drag_move(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def _on_drag_leave(self, event):
        self.input_stack.setCurrentWidget(self.input_edit)

    def _on_drop(self, event):
        self.input_stack.setCurrentWidget(self.input_edit)
        urls = event.mimeData().urls()
        for url in urls:
            path = url.toLocalFile()
            if not path:
                continue
            ext = os.path.splitext(path)[1].lower()
            if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"):
                self.send_image.emit(path)
            else:
                self.send_file.emit(path)
        event.acceptProposedAction()

