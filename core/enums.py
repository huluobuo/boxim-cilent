#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 枚举定义（参考 box-im-master 完整体系）"""

from enum import IntEnum


def is_normal(type_val) -> bool:
    """普通消息：0-9"""
    return 0 <= type_val < 10


def is_status(type_val) -> bool:
    """状态消息：10-19（撤回/已读/回执）"""
    return 10 <= type_val < 20


def is_tip(type_val) -> bool:
    """提示消息：20-29（系统提示/时间分隔）"""
    return 20 <= type_val < 30


def is_action(type_val) -> bool:
    """操作消息：40-49（音视频通话信令）"""
    return 40 <= type_val < 50


def is_rtc_private(type_val) -> bool:
    """私聊音视频：100-199"""
    return 100 <= type_val < 200


def is_rtc_group(type_val) -> bool:
    """群聊音视频：200-299"""
    return 200 <= type_val < 300


class MessageType(IntEnum):
    """消息类型（与 box-im-master MESSAGE_TYPE 对齐）"""

    # 普通消息 0-9
    TEXT = 0
    IMAGE = 1
    FILE = 2
    AUDIO = 3
    VIDEO = 4
    USER_CARD = 5
    GROUP_CARD = 6
    STICKER = 7
    LOCATION = 8
    FORWARD = 9

    # 状态消息 10-19
    RECALL = 10
    READED = 11
    RECEIPT = 12

    # 提示消息 20-29
    TIP_TIME = 20
    TIP_TEXT = 21
    SYSTEM = 22

    # 加载占位 30
    LOADING = 30

    # 操作类消息 40-49
    ACT_RT_VOICE = 40
    ACT_RT_VIDEO = 41

    # 用户/好友状态变更 50-99
    USER_BANNED = 50
    FRIEND_NEW = 80
    FRIEND_DEL = 81
    FRIEND_ONLINE = 82
    FRIEND_DND = 83

    # 群组变更 90-99
    GROUP_NEW = 90
    GROUP_DEL = 91
    GROUP_DND = 92

    # 私聊音视频信令 100-199
    RTC_CALL_VOICE = 100
    RTC_CALL_VIDEO = 101
    RTC_ACCEPT = 102
    RTC_REJECT = 103
    RTC_CANCEL = 104
    RTC_FAILED = 105
    RTC_HANDUP = 106
    RTC_CANDIDATE = 107

    # 群聊音视频信令 200-299
    RTC_GROUP_SETUP = 200
    RTC_GROUP_ACCEPT = 201
    RTC_GROUP_REJECT = 202
    RTC_GROUP_FAILED = 203
    RTC_GROUP_CANCEL = 204
    RTC_GROUP_QUIT = 205
    RTC_GROUP_INVITE = 206
    RTC_GROUP_JOIN = 207
    RTC_GROUP_OFFER = 208
    RTC_GROUP_ANSWER = 209
    RTC_GROUP_CANDIDATE = 210
    RTC_GROUP_DEVICE = 211


class MessageStatus(IntEnum):
    """消息状态"""

    FAILED = -2        # 发送失败
    SENDING = -1       # 发送中
    PENDING = 0        # 已到服务器，对方未收到
    DELIVERED = 1      # 已送达，未读
    RECALL = 2         # 已撤回
    READED = 3         # 已读


class ConversationType(IntEnum):
    """会话类型"""

    PRIVATE = 1
    GROUP = 2
    SYSTEM = 3


class Terminal(IntEnum):
    """终端类型"""

    PC = 0
    MOBILE = 1
    WEB = 2


class WSCommand(IntEnum):
    """WebSocket 命令类型"""

    AUTH = 0
    HEARTBEAT = 1
    FORCE_OFFLINE = 2
    PRIVATE_MESSAGE = 3
    GROUP_MESSAGE = 4
    SYSTEM_MESSAGE = 5


# 表情文本（与 master 一致；用于 [xx] 解析为图片）
EMO_TEXT_LIST = [
    '六六六', '微笑', '抱心', '捂脸', '点赞', '笑哭', '读书', '听歌', '期待', '飞吻',
    '吃瓜', '可怜', '惊讶', '生气', '困', '思考', '拜托', '怒火', '笑指', '疑惑',
    '书呆', '晕', '星眼', '伤心', '无语', '好的', '比耶', '呲牙', '奶茶', '放大',
    '大哭', '庆祝', '花痴', '闭嘴', '吐舌', '鼻涕', '爆头', '喊话', '吐彩', '嘘',
    '酷笑', '斜眼', '憨笑', '担心', '心动', '害羞', '祈祷', '土豪', '发财', '叹气',
    '紧张', '口罩', '鼓掌', '挥手', '耶', '比心', 'OK', '指上', '指右', '摇滚',
    '合十', '碰拳', '握拳', '赞', '倒赞', '六', '大便', '蛋糕', '红包', '礼花',
    '咖啡', '西瓜', '月亮'
]

EMOJI_REGEX = r'\[(?:OK|[\u4E00-\u9FA5]{1,3})\]'
