#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 数据模型（参考 box-im-master 完整字段）"""

import json
import re
from dataclasses import dataclass, field
from typing import Dict, Optional, List, Any
from .enums import MessageType, ConversationType, MessageStatus


@dataclass
class UserInfo:
    """用户信息"""

    id: int
    userName: str = ""
    nickName: str = ""
    sex: int = 0
    signature: str = ""
    headImage: str = ""
    headImageThumb: str = ""
    phone: str = ""
    email: str = ""
    online: bool = False
    manualApprove: bool = False
    audioTip: bool = False

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            userName=data.get("userName", ""),
            nickName=data.get("nickName", ""),
            sex=data.get("sex", 0),
            signature=data.get("signature", ""),
            headImage=data.get("headImage", ""),
            headImageThumb=data.get("headImageThumb", ""),
            phone=data.get("phone", ""),
            email=data.get("email", ""),
            online=data.get("online", False),
            manualApprove=bool(data.get("manualApprove", False)),
            audioTip=bool(data.get("audioTip", False)),
        )


@dataclass
class FriendInfo:
    """好友信息"""

    id: int
    nickName: str
    userName: str = ""
    showNickName: str = ""
    remarkNickName: str = ""
    remark: str = ""
    headImage: str = ""
    headImageThumb: str = ""
    signature: str = ""
    isDnd: bool = False
    isTop: bool = False
    online: bool = False

    @property
    def display_name(self) -> str:
        return self.remark or self.showNickName or self.remarkNickName or self.nickName or self.userName or str(self.id)

    @classmethod
    def from_dict(cls, data: Dict):
        remark_nick = data.get("remarkNickName", "")
        show_nick = data.get("showNickName", "") or data.get("nickName", "")
        return cls(
            id=data.get("id", 0),
            nickName=data.get("nickName", ""),
            userName=data.get("userName", ""),
            showNickName=show_nick,
            remarkNickName=remark_nick,
            remark=remark_nick,
            headImage=data.get("headImage", ""),
            headImageThumb=data.get("headImageThumb", ""),
            signature=data.get("signature", ""),
            isDnd=data.get("isDnd", False),
            isTop=data.get("isTop", False),
            online=data.get("online", False),
        )


@dataclass
class GroupInfo:
    """群组信息"""

    id: int
    name: str
    ownerId: int = 0
    headImage: str = ""
    headImageThumb: str = ""
    description: str = ""
    notice: str = ""
    showNickName: str = ""
    showGroupName: str = ""
    remarkGroupName: str = ""
    isAllMuted: bool = False
    isDnd: bool = False
    isTop: bool = False
    memberCount: int = 0

    @property
    def display_name(self) -> str:
        return self.remarkGroupName or self.showGroupName or self.name or str(self.id)

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            name=data.get("name", ""),
            ownerId=data.get("ownerId", 0),
            headImage=data.get("headImage", ""),
            headImageThumb=data.get("headImageThumb", ""),
            description=data.get("description", ""),
            notice=data.get("notice", ""),
            showNickName=data.get("showNickName", ""),
            showGroupName=data.get("showGroupName", "") or data.get("name", ""),
            remarkGroupName=data.get("remarkGroupName", ""),
            isAllMuted=data.get("isAllMuted", False),
            isDnd=data.get("isDnd", False),
            isTop=data.get("isTop", False),
            memberCount=data.get("memberCount", 0),
        )


@dataclass
class GroupMember:
    """群组成员"""

    userId: int
    showNickName: str = ""
    remarkNickName: str = ""
    headImage: str = ""
    headImageThumb: str = ""
    isManager: bool = False
    isOwner: bool = False
    isMuted: bool = False
    quit: bool = False

    @property
    def display_name(self) -> str:
        return self.remarkNickName or self.showNickName or str(self.userId)

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            userId=data.get("userId", 0),
            showNickName=data.get("showNickName", ""),
            remarkNickName=data.get("remarkNickName", ""),
            headImage=data.get("headImage", ""),
            headImageThumb=data.get("headImageThumb", ""),
            isManager=data.get("isManager", False),
            isOwner=data.get("isOwner", False),
            isMuted=data.get("isMuted", False),
            quit=data.get("quit", False),
        )


def _as_int(value, default=None):
    """将值转为 int；无法转换时返回默认值"""
    if value is None:
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


class Message:
    """消息对象（与 box-im-master 字段对齐）"""

    def __init__(self, data: Dict, is_group: bool = False):
        self.raw_data = data or {}
        self.is_group = is_group
        # 必填
        raw_id = data.get("id") or data.get("localId")
        self.id = _as_int(raw_id, raw_id)
        self.type = int(data.get("type", 0))
        self.content = data.get("content", "")
        self.send_time = data.get("sendTime")
        self.send_id = _as_int(data.get("sendId"), 0)
        self.send_nickname = data.get("sendNickName", "")
        self.status = int(data.get("status", 0))
        self.seq_no = int(data.get("seqNo") or data.get("seq_no") or 0)

        # 会话归属
        if is_group:
            self.group_id = _as_int(data.get("groupId"), 0)
            self.recv_id = None
        else:
            self.group_id = None
            self.recv_id = _as_int(data.get("recvId"), 0)
        # 兼容字段
        self.chat_id = self.group_id if is_group else self.recv_id

        # 群聊扩展
        self.at_user_ids: List[int] = list(data.get("atUserIds", []) or [])
        self.readed_count: int = int(data.get("readedCount", 0) or 0)
        self.receipt: bool = bool(data.get("receipt", False))
        self.receipt_ok: Optional[bool] = data.get("receiptOk")

        # 引用/转发
        self.quote_message: Optional[Dict] = data.get("quoteMessage")

        # 撤回扩展字段
        self.recall_time = data.get("recallTime")
        self.recall_by = data.get("recallBy")

        # 解析内容
        self.parsed_content = self._parse_content()

    def _parse_content(self) -> Dict:
        """根据类型解析 content 字段"""
        try:
            if self.type in (
                MessageType.IMAGE,
                MessageType.FILE,
                MessageType.AUDIO,
                MessageType.VIDEO,
                MessageType.LOCATION,
                MessageType.FORWARD,
            ):
                if not self.content:
                    return {}
                data = json.loads(self.content) if isinstance(self.content, str) else dict(self.content)
                # 清理 url 字段中可能混入的反引号/引号
                for field_name in [
                    "originUrl", "url", "imageUrl", "thumbUrl", "coverUrl",
                    "videoUrl", "audioUrl", "path",
                ]:
                    if field_name in data and isinstance(data[field_name], str):
                        data[field_name] = re.sub(r'[`\'"\s]', "", data[field_name])
                return data
            if self.type == MessageType.TEXT:
                return {"text": self.content}
            if self.type == MessageType.USER_CARD:
                return json.loads(self.content) if isinstance(self.content, str) else dict(self.content)
            if self.type == MessageType.GROUP_CARD:
                return json.loads(self.content) if isinstance(self.content, str) else dict(self.content)
            if self.type in (MessageType.RECALL, MessageType.TIP_TEXT, MessageType.SYSTEM):
                return {"text": self.content}
            return {"raw": self.content}
        except Exception:
            return {"raw": self.content if isinstance(self.content, str) else str(self.content)}

    def preview(self) -> str:
        """会话列表中显示的预览文字"""
        try:
            t = self.type
            if t == MessageType.TEXT:
                return self.content or ""
            if t == MessageType.IMAGE:
                return "[图片]"
            if t == MessageType.VIDEO:
                return "[视频]"
            if t == MessageType.AUDIO:
                dur = ""
                if isinstance(self.parsed_content, dict) and "duration" in self.parsed_content:
                    dur = f' {self.parsed_content["duration"]}"'
                return f"[语音{dur}]"
            if t == MessageType.FILE:
                name = ""
                if isinstance(self.parsed_content, dict):
                    name = self.parsed_content.get("name", "")
                return f"[文件] {name}"
            if t == MessageType.USER_CARD:
                return "[个人名片]"
            if t == MessageType.GROUP_CARD:
                return "[群名片]"
            if t == MessageType.STICKER:
                return "[贴图]"
            if t == MessageType.LOCATION:
                return "[位置]"
            if t == MessageType.FORWARD:
                return "[聊天记录]"
            if t in (MessageType.ACT_RT_VOICE, MessageType.RTC_CALL_VOICE):
                return "[语音通话]"
            if t in (MessageType.ACT_RT_VIDEO, MessageType.RTC_CALL_VIDEO):
                return "[视频通话]"
            if t == MessageType.RECALL:
                return f"{self.send_nickname or '对方'} 撤回了一条消息"
            if t in (MessageType.TIP_TEXT, MessageType.SYSTEM):
                return self.content or "[系统消息]"
            if t == MessageType.USER_CARD:
                return "[个人名片]"
            if t == MessageType.GROUP_CARD:
                return "[群名片]"
            if t == MessageType.FRIEND_NEW:
                return "[新好友]"
            if t == MessageType.FRIEND_DEL:
                return "[删除好友]"
            if t == MessageType.FRIEND_ONLINE:
                try:
                    data = json.loads(self.content) if isinstance(self.content, str) else self.content
                    online = data.get("online", False)
                    return "[对方已上线]" if online else "[对方已下线]"
                except Exception:
                    return self.content or "[在线状态]"
            if t == MessageType.FRIEND_DND:
                return "[免打扰状态变更]"
            if t == MessageType.GROUP_NEW:
                return self.content or "[加入群聊]"
            if t == MessageType.GROUP_DEL:
                return self.content or "[退出群聊]"
            if t == MessageType.GROUP_DND:
                return self.content or "[群免打扰变更]"
        except Exception:
            pass
        return "[暂不支持]"

    def to_dict(self) -> Dict:
        """转换为可序列化字典"""
        return {
            "id": self.id,
            "type": self.type,
            "content": self.content,
            "send_time": self.send_time,
            "send_id": self.send_id,
            "send_nickname": self.send_nickname,
            "status": self.status,
            "is_group": self.is_group,
            "group_id": self.group_id,
            "recv_id": self.recv_id,
            "chat_id": self.chat_id,
            "at_user_ids": self.at_user_ids,
            "readed_count": self.readed_count,
            "receipt": self.receipt,
            "receipt_ok": self.receipt_ok,
            "quote_message": self.quote_message,
            "recall_time": self.recall_time,
            "recall_by": self.recall_by,
        }


@dataclass
class FriendRequest:
    """好友申请"""

    id: int
    friendId: int
    friendNickName: str = ""
    friendHeadImage: str = ""
    userId: int = 0
    userNickName: str = ""
    userHeadImage: str = ""
    status: int = 0  # 0-待处理 1-已同意 2-已拒绝
    applyReason: str = ""
    createdAt: str = ""

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            friendId=data.get("friendId", 0),
            friendNickName=data.get("friendNickName", ""),
            friendHeadImage=data.get("friendHeadImage", ""),
            userId=data.get("userId", 0),
            userNickName=data.get("userNickName", ""),
            userHeadImage=data.get("userHeadImage", ""),
            status=data.get("status", 0),
            applyReason=data.get("applyReason", ""),
            createdAt=data.get("createdAt", ""),
        )


@dataclass
class BlacklistItem:
    """黑名单项"""

    id: int
    userId: int
    nickName: str = ""
    userName: str = ""
    headImage: str = ""
    headImageThumb: str = ""

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            userId=data.get("userId", 0),
            nickName=data.get("nickName", ""),
            userName=data.get("userName", ""),
            headImage=data.get("headImage", ""),
            headImageThumb=data.get("headImageThumb", ""),
        )


@dataclass
class Favorite:
    """收藏消息"""

    id: int
    type: int
    content: str = ""
    sendNickName: str = ""
    createTime: str = ""

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            type=data.get("type", 0),
            content=data.get("content", ""),
            sendNickName=data.get("sendNickName", ""),
            createTime=data.get("createTime", ""),
        )


@dataclass
class Sticker:
    """表情包"""

    id: int
    albumId: int = 0
    name: str = ""
    imageUrl: str = ""
    thumbUrl: str = ""
    width: int = 0
    height: int = 0

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            albumId=data.get("albumId", 0),
            name=data.get("name", ""),
            imageUrl=data.get("imageUrl", ""),
            thumbUrl=data.get("thumbUrl", ""),
            width=data.get("width", 0),
            height=data.get("height", 0),
        )


@dataclass
class StickerAlbum:
    """表情包专辑"""

    id: int
    name: str = ""
    logoUrl: str = ""

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            name=data.get("name", ""),
            logoUrl=data.get("logoUrl", ""),
        )


@dataclass
class StickerCustom:
    """用户自定义表情"""

    id: int
    albumId: int = 0
    stickerId: int = 0
    name: str = ""
    imageUrl: str = ""
    thumbUrl: str = ""
    width: int = 0
    height: int = 0

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            id=data.get("id", 0),
            albumId=data.get("albumId", 0),
            stickerId=data.get("stickerId", 0),
            name=data.get("name", ""),
            imageUrl=data.get("imageUrl", ""),
            thumbUrl=data.get("thumbUrl", ""),
            width=data.get("width", 0),
            height=data.get("height", 0),
        )


@dataclass
class Conversation:
    """会话对象（对应 box-im-master 的 conversations 表）"""

    key: str                       # 唯一 key: "{type}-{targetId}"
    type: int                       # ConversationType
    targetId: int                   # 好友 ID 或 群 ID
    showName: str = ""
    headImage: str = ""
    isDnd: bool = False             # 免打扰
    isTop: bool = False             # 置顶
    lastContent: str = ""
    lastSendTime: int = 0
    optTime: int = 0
    unreadCount: int = 0
    atMe: bool = False              # 是否有 @me
    atAll: bool = False             # 是否有 @all
    lastAtMessageId: int = -1
    lastTimeTip: int = 0
    maxMessageId: int = 0
    minSeqNo: int = 0
    maxSeqNo: int = 0
    maxReadedId: int = 0
    draftText: str = ""             # 草稿

    @staticmethod
    def build_key(conv_type: int, target_id: int) -> str:
        return f"{conv_type}-{target_id}"

    @classmethod
    def from_friend(cls, friend: FriendInfo):
        return cls(
            key=cls.build_key(ConversationType.PRIVATE, friend.id),
            type=ConversationType.PRIVATE,
            targetId=friend.id,
            showName=friend.display_name,
            headImage=friend.headImageThumb or friend.headImage,
            isDnd=friend.isDnd,
            isTop=friend.isTop,
        )

    @classmethod
    def from_group(cls, group: GroupInfo):
        return cls(
            key=cls.build_key(ConversationType.GROUP, group.id),
            type=ConversationType.GROUP,
            targetId=group.id,
            showName=group.display_name,
            headImage=group.headImageThumb or group.headImage,
            isDnd=group.isDnd,
            isTop=group.isTop,
        )

    def to_dict(self) -> Dict:
        return {
            "key": self.key,
            "type": self.type,
            "targetId": self.targetId,
            "showName": self.showName,
            "headImage": self.headImage,
            "isDnd": self.isDnd,
            "isTop": self.isTop,
            "lastContent": self.lastContent,
            "lastSendTime": self.lastSendTime,
            "optTime": self.optTime,
            "unreadCount": self.unreadCount,
            "atMe": self.atMe,
            "atAll": self.atAll,
            "lastAtMessageId": self.lastAtMessageId,
            "lastTimeTip": self.lastTimeTip,
            "maxMessageId": self.maxMessageId,
            "minSeqNo": self.minSeqNo,
            "maxSeqNo": self.maxSeqNo,
            "maxReadedId": self.maxReadedId,
            "draftText": self.draftText,
        }

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(
            key=data.get("key", ""),
            type=int(data.get("type", 1)),
            targetId=int(data.get("targetId", 0)),
            showName=data.get("showName", ""),
            headImage=data.get("headImage", ""),
            isDnd=bool(data.get("isDnd", False)),
            isTop=bool(data.get("isTop", False)),
            lastContent=data.get("lastContent", ""),
            lastSendTime=int(data.get("lastSendTime", 0) or 0),
            optTime=int(data.get("optTime", 0) or 0),
            unreadCount=int(data.get("unreadCount", 0) or 0),
            atMe=bool(data.get("atMe", False)),
            atAll=bool(data.get("atAll", False)),
            lastAtMessageId=int(data.get("lastAtMessageId", -1) or -1),
            lastTimeTip=int(data.get("lastTimeTip", 0) or 0),
            maxMessageId=int(data.get("maxMessageId", 0) or 0),
            minSeqNo=int(data.get("minSeqNo", 0) or 0),
            maxSeqNo=int(data.get("maxSeqNo", 0) or 0),
            maxReadedId=int(data.get("maxReadedId", 0) or 0),
            draftText=data.get("draftText", ""),
        )
