#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
胡萝bot（Huluobot）- BoxIM 多功能机器人（独立版）
内置精简版 BoxIM SDK（登录、WebSocket 保活、消息收发、文件上传）。
音乐源仅使用酷我音乐，音频超过 15MB 自动压缩。
命令:
    /help                    - 显示本帮助
    /ai <消息>               - 调用本地 Ollama 聊天
    /push                    - 每日打卡，+100 胡萝卜
    /music search <音乐名>   - 搜索酷我音乐
    /music get <uid>         - 下载并发送歌曲
    /dice <面数> <次数>      - 投掷骰子（默认 6 面 1 次）
    /luck <次数>             - 抽奖，每次 10 胡萝卜
"""

import sys
import os
import re
import ssl
import json
import time
import uuid
import random
import mimetypes
import asyncio
import logging
import configparser
import tempfile
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from collections import defaultdict
from typing import List, Optional, Dict, Callable, Any, Union
from urllib.parse import quote

import aiohttp
import websockets


# ===================== BoxIM SDK 配置 =====================

class Config:
    """BoxIM 连接配置"""

    BASE_URL = "https://www.boxim.online"
    WS_URL = "wss://www.boxim.online/im"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
    RECONNECT_DELAY = 1
    MAX_RECONNECT_DELAY = 300
    HEARTBEAT_INTERVAL = 20
    TOKEN_REFRESH_THRESHOLD = 300  # 提前 5 分钟刷新 token
    REQUEST_TIMEOUT = 30
    UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1MB


# 禁用 SSL 校验，适配盒子 IM 自签名证书
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE


# ===================== 枚举 =====================

class MessageType(IntEnum):
    """消息类型"""

    TEXT = 0
    IMAGE = 1
    FILE = 2
    VOICE = 3
    VIDEO = 4
    USER_CARD = 5
    GROUP_CARD = 6
    STICKER = 7
    LOCATION = 8
    QUOTE = 9
    FORWARD = 100
    SYSTEM = 21
    RECALL = 22
    NOTICE = 23
    ONLINE_STATUS = 82
    MUTED = 96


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


# ===================== 异常 =====================

class BoxIMException(Exception):
    """BoxIM 基础异常"""

    pass


class AuthException(BoxIMException):
    """认证异常"""

    pass


class NetworkException(BoxIMException):
    """网络异常"""

    pass


class UploadException(BoxIMException):
    """上传异常"""

    pass


# ===================== 日志 =====================

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("Huluobot")


# ===================== 工具 =====================

class RateLimiter:
    """速率限制器"""

    def __init__(self, calls: int = 10, period: int = 1):
        self.calls = calls
        self.period = period
        self.timestamps = []

    async def acquire(self):
        now = time.time()
        self.timestamps = [t for t in self.timestamps if now - t < self.period]
        if len(self.timestamps) >= self.calls:
            sleep_time = self.period - (now - self.timestamps[0])
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
                await self.acquire()
        else:
            self.timestamps.append(now)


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
        )


class Message:
    """消息对象"""

    def __init__(self, data: Dict, is_group: bool = False):
        self.raw_data = data
        self.is_group = is_group
        self.id = data.get("id")
        self.type = data.get("type", 0)
        self.content = data.get("content", "")
        self.send_time = data.get("sendTime")
        self.send_id = data.get("sendId")
        self.send_nickname = data.get("sendNickName", "")
        self.status = data.get("status", 0)

        if is_group:
            self.group_id = data.get("groupId")
            self.at_user_ids = data.get("atUserIds", [])
            self.readed_count = data.get("readedCount", 0)
            self.receipt = data.get("receipt", False)
            self.receipt_ok = data.get("receiptOk")
        else:
            self.recv_id = data.get("recvId")

        self.quote_message = data.get("quoteMessage")
        self.parsed_content = self._parse_content()

    def _parse_content(self) -> Dict:
        if self.type == MessageType.TEXT:
            return {"text": self.content}
        try:
            data = json.loads(self.content)
            url_fields = [
                "originUrl",
                "url",
                "imageUrl",
                "thumbUrl",
                "coverUrl",
                "videoUrl",
                "path",
            ]
            for field in url_fields:
                if field in data and isinstance(data[field], str):
                    data[field] = re.sub(r'[`\'"\s]', "", data[field])
            return data
        except Exception:
            return {"raw": self.content}

    @property
    def chat_id(self) -> int:
        return self.group_id if self.is_group else self.recv_id


# ===================== API 客户端 =====================

class APIClient:
    """BoxIM HTTP API 客户端"""

    def __init__(self, boxim_instance):
        self.boxim = boxim_instance
        self.session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=ssl_context),
            timeout=aiohttp.ClientTimeout(total=Config.REQUEST_TIMEOUT),
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def request(self, method: str, path: str, **kwargs) -> Dict:
        if not self.session:
            async with aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(ssl=ssl_context),
                timeout=aiohttp.ClientTimeout(total=Config.REQUEST_TIMEOUT),
            ) as session:
                return await self._do_request(session, method, path, **kwargs)
        else:
            return await self._do_request(self.session, method, path, **kwargs)

    async def _do_request(
        self, session: aiohttp.ClientSession, method: str, path: str, **kwargs
    ) -> Dict:
        url = f"{Config.BASE_URL}{path}"
        if "headers" not in kwargs:
            kwargs["headers"] = self.boxim._get_headers()
        async with session.request(method, url, **kwargs) as response:
            data = await response.json()
            if data.get("code") != 200:
                raise BoxIMException(f"API错误: {data.get('message')}")
            return data


# ===================== 文件上传 =====================

class FileUploader:
    """文件上传器"""

    def __init__(self, boxim_instance):
        self.boxim = boxim_instance
        self.rate_limiter = RateLimiter(calls=5, period=1)

    async def upload_file(self, file_path: str, is_permanent: bool = False) -> Optional[str]:
        await self.rate_limiter.acquire()
        url = f"{Config.BASE_URL}/api/file/upload"
        if is_permanent:
            url += "?isPermanent=true"
        return await self._upload(file_path, url, "file")

    async def _upload(self, file_path: str, url: str, field_name: str) -> Optional[Any]:
        if not self.boxim.is_logged_in:
            raise AuthException("未登录")
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        file_size = os.path.getsize(file_path)
        if file_size > 100 * 1024 * 1024:
            raise UploadException("文件大小超过限制(100MB)")

        filename = os.path.basename(file_path)
        if len(filename) > 64 or len(filename.encode("utf-8")) > 128:
            raise UploadException(f"文件名长度超过限制(64字符/128字节): {filename}")
        content_type, _ = mimetypes.guess_type(filename)
        if not content_type:
            content_type = "application/octet-stream"

        headers = self.boxim._get_headers()
        headers.pop("Content-Type", None)

        timeout = aiohttp.ClientTimeout(total=max(60, file_size / (1024 * 1024) * 10))
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=ssl_context), timeout=timeout
        ) as session:
            with open(file_path, "rb") as f:
                data = aiohttp.FormData()
                data.add_field(field_name, f, filename=filename, content_type=content_type)
                async with session.post(url, headers=headers, data=data) as response:
                    result = await response.json()
                    if result.get("code") == 200:
                        return result.get("data")
                    raise UploadException(f"上传失败: {result.get('message')}")


# ===================== 功能模块 =====================

class UserModule:
    """用户模块"""

    def __init__(self, boxim_instance):
        self.boxim = boxim_instance
        self.api = APIClient(boxim_instance)

    async def get_self_info(self) -> Optional[UserInfo]:
        try:
            result = await self.api.request("GET", "/api/user/self")
            return UserInfo.from_dict(result["data"])
        except Exception as exc:
            logger.error(f"获取用户信息失败: {exc}")
            return None


class MessageModule:
    """消息模块"""

    def __init__(self, boxim_instance):
        self.boxim = boxim_instance
        self.api = APIClient(boxim_instance)

    async def send_private_message(
        self,
        user_id: int,
        content: str,
        msg_type: MessageType = MessageType.TEXT,
        max_retries: int = 2,
    ) -> Optional[int]:
        payload = {
            "tmpId": str(uuid.uuid4().int)[:16],
            "content": content,
            "type": msg_type.value,
            "recvId": user_id,
            "receipt": True,
        }
        for attempt in range(max_retries + 1):
            try:
                result = await self.api.request(
                    "POST", "/api/message/private/send", json=payload
                )
                return result["data"].get("id")
            except Exception as exc:
                if attempt == max_retries:
                    logger.error(f"发送私聊消息失败: {exc}")
                    return None
                await asyncio.sleep((attempt + 1) * 2)
        return None

    async def send_group_message(
        self,
        group_id: int,
        content: str,
        msg_type: MessageType = MessageType.TEXT,
        at_user_ids: List[int] = None,
        max_retries: int = 2,
    ) -> Optional[int]:
        payload = {
            "tmpId": str(uuid.uuid4().int)[:16],
            "content": content,
            "type": msg_type.value,
            "groupId": group_id,
            "atUserIds": at_user_ids or [],
            "receipt": True,
        }
        for attempt in range(max_retries + 1):
            try:
                result = await self.api.request(
                    "POST", "/api/message/group/send", json=payload
                )
                return result["data"].get("id")
            except Exception as exc:
                if attempt == max_retries:
                    logger.error(f"发送群聊消息失败: {exc}")
                    return None
                await asyncio.sleep((attempt + 1) * 2)
        return None


class ChatHelper:
    """聊天助手"""

    def __init__(self, boxim_instance):
        self.boxim = boxim_instance
        self.message = MessageModule(boxim_instance)
        self.uploader = FileUploader(boxim_instance)

    async def send_private_text(self, user_id: int, text: str) -> Optional[int]:
        return await self.message.send_private_message(user_id, text, MessageType.TEXT)

    async def send_private_file(self, user_id: int, file_path: str) -> Optional[int]:
        url = await self.uploader.upload_file(file_path)
        if not url:
            return None
        content = json.dumps(
            {"name": os.path.basename(file_path), "size": os.path.getsize(file_path), "url": url}
        )
        return await self.message.send_private_message(user_id, content, MessageType.FILE)

    async def send_group_text(
        self, group_id: int, text: str, at_user_ids: List[int] = None
    ) -> Optional[int]:
        return await self.message.send_group_message(
            group_id, text, MessageType.TEXT, at_user_ids=at_user_ids
        )

    async def send_group_file(
        self, group_id: int, file_path: str, at_user_ids: List[int] = None
    ) -> Optional[int]:
        url = await self.uploader.upload_file(file_path)
        if not url:
            return None
        content = json.dumps(
            {"name": os.path.basename(file_path), "size": os.path.getsize(file_path), "url": url}
        )
        return await self.message.send_group_message(
            group_id, content, MessageType.FILE, at_user_ids=at_user_ids
        )


# ===================== 命令速率限制器 =====================

class CommandRateLimiter:
    """消息频率限制与黑名单管理"""

    DATA_PATH = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "huluobot_rate_limit.json"
    )

    def __init__(
        self,
        max_per_minute: int = 64,
        max_per_hour: int = 600,
        repeat_window_seconds: int = 25,
        repeat_count_limit: int = 15,
        warn_threshold: int = 10,
        sync_blacklist: bool = True,
    ):
        self._lock = asyncio.Lock()
        self._records: Dict[str, Dict[str, Any]] = {}

        self.max_per_minute = max_per_minute
        self.max_per_hour = max_per_hour
        self.repeat_window_seconds = repeat_window_seconds
        self.repeat_count_limit = repeat_count_limit
        self.warn_threshold = warn_threshold
        self.sync_blacklist = sync_blacklist

        self._load()

    def _load(self):
        if os.path.exists(self.DATA_PATH):
            try:
                with open(self.DATA_PATH, "r", encoding="utf-8") as f:
                    self._records = json.load(f)
            except Exception as exc:
                logger.warning(f"速率限制数据加载失败: {exc}")
                self._records = {}
        else:
            self._records = {}

    def _save(self):
        try:
            with open(self.DATA_PATH, "w", encoding="utf-8") as f:
                json.dump(self._records, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            logger.error(f"速率限制数据保存失败: {exc}")

    def _key(self, user_id: int) -> str:
        return str(user_id)

    def _ensure_user(self, key: str):
        if key not in self._records:
            self._records[key] = {
                "timestamps": [],
                "hour_timestamps": [],
                "commands": [],
                "banned_until": 0.0,
                "ban_count": 0,
                "warn_count": 0,
            }
        # 兼容旧数据：补全可能缺失的字段
        self._records[key].setdefault("hour_timestamps", [])
        self._records[key].setdefault("commands", [])

    def _is_banned(self, record: Dict[str, Any]) -> bool:
        return time.time() < record.get("banned_until", 0)

    def _do_ban(self, record: Dict[str, Any], hours: int) -> None:
        record["ban_count"] = record.get("ban_count", 0) + 1
        ban_seconds = hours * 3600
        record["banned_until"] = time.time() + ban_seconds
        record["warn_count"] = 0
        record["timestamps"] = []
        record["hour_timestamps"] = []
        record["commands"] = []

    def _sync_remote(self, boxim_instance, user_id: int):
        if self.sync_blacklist and boxim_instance is not None:
            asyncio.create_task(self.sync_to_remote(boxim_instance, user_id))

    async def check(self, user_id: int, command: str = "", boxim_instance=None) -> tuple:
        async with self._lock:
            key = self._key(user_id)
            self._ensure_user(key)
            record = self._records[key]
            now = time.time()

            if self._is_banned(record):
                left = int(record["banned_until"] - now)
                return False, f"你已被封禁，剩余 {left} 秒。"

            # 清理过期记录
            record["timestamps"] = [t for t in record["timestamps"] if now - t < 60]
            record["hour_timestamps"] = [
                t for t in record["hour_timestamps"] if now - t < 3600
            ]
            record["timestamps"].append(now)
            record["hour_timestamps"].append(now)

            # 规则 1：每分钟限制
            # 规则 2：每小时限制
            # 规则 3：25 秒内重复同一指令
            # 三条规则统一累计警告次数，触发任意一条限制都按累加 ban_count 递增 1h/2h/3h...

            normalized_cmd = command.strip().lower() if command else ""
            repeated_count = 0
            if normalized_cmd:
                record["commands"] = [
                    (t, cmd)
                    for t, cmd in record["commands"]
                    if now - t < self.repeat_window_seconds
                ]
                record["commands"].append((now, normalized_cmd))
                repeated_count = sum(
                    1 for _, cmd in record["commands"] if cmd == normalized_cmd
                )

            minute_count = len(record["timestamps"])
            hour_count = len(record["hour_timestamps"])

            triggered = (
                minute_count > self.max_per_minute
                or hour_count > self.max_per_hour
                or repeated_count > self.repeat_count_limit
            )

            if triggered:
                next_hours = record.get("ban_count", 0) + 1
                self._do_ban(record, next_hours)
                self._save()
                self._sync_remote(boxim_instance, user_id)
                reason_parts = []
                if minute_count > self.max_per_minute:
                    reason_parts.append(f"1 分钟 {minute_count} 条")
                if hour_count > self.max_per_hour:
                    reason_parts.append(f"1 小时 {hour_count} 条")
                if repeated_count > self.repeat_count_limit:
                    reason_parts.append(f"25 秒内重复 {repeated_count} 次")
                reason_text = "、".join(reason_parts)
                return (
                    False,
                    f"触发限制：{reason_text}。第 {record['ban_count']} 次封禁，时长 {next_hours} 小时。",
                )

            # 统一警告：任一指标接近阈值都计数
            near_limit = (
                minute_count > self.max_per_minute - self.warn_threshold
                or hour_count > self.max_per_hour - self.warn_threshold
                or repeated_count > self.repeat_count_limit - self.warn_threshold
            )
            if near_limit:
                record["warn_count"] = record.get("warn_count", 0) + 1
                self._save()
                return True, "注意：你发送命令太快啦，慢点用！"

            self._save()
            return True, ""

    async def get_ban_info(self, user_id: int) -> str:
        async with self._lock:
            key = self._key(user_id)
            self._ensure_user(key)
            record = self._records[key]
            if self._is_banned(record):
                left = int(record["banned_until"] - time.time())
                return f"剩余封禁时间：{left} 秒（第 {record.get('ban_count', 0)} 次）"
            return "当前未被封禁。"

    async def sync_to_remote(self, boxim_instance, user_id: int) -> bool:
        """将本地封禁同步到服务器黑名单"""
        try:
            api = APIClient(boxim_instance)
            await api.request(
                "POST",
                f"/api/blacklist/add?userId={user_id}",
                json={},
            )
            return True
        except Exception as exc:
            logger.warning(f"同步黑名单到服务器失败 user_id={user_id}: {exc}")
            return False

    async def remove_from_remote(self, boxim_instance, user_id: int) -> bool:
        """从服务器黑名单移除用户"""
        try:
            api = APIClient(boxim_instance)
            await api.request(
                "POST",
                f"/api/blacklist/remove?userID={user_id}",
                json={},
            )
            return True
        except Exception as exc:
            logger.warning(f"从服务器黑名单移除失败 user_id={user_id}: {exc}")
            return False

    async def auto_unban_expired(self, boxim_instance) -> None:
        """自动解封已到期的用户，并同步到服务器"""
        async with self._lock:
            now = time.time()
            expired_keys = [
                key
                for key, record in self._records.items()
                if record.get("banned_until") and record["banned_until"] <= now
                and record.get("ban_count", 0) > 0
            ]
            for key in expired_keys:
                user_id = int(key)
                self._records[key]["banned_until"] = 0.0
                self._records[key]["timestamps"] = []
                self._records[key]["hour_timestamps"] = []
                self._records[key]["commands"] = []
                if self.sync_blacklist and boxim_instance is not None:
                    asyncio.create_task(self.remove_from_remote(boxim_instance, user_id))
            if expired_keys:
                self._save()


# ===================== 胡萝卜银行 =====================

class CarrotBank:
    """用户胡萝卜经济与打卡、抽奖数据管理"""

    DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "huluobot_data.json")

    def __init__(self):
        self._lock = asyncio.Lock()
        self._data: Dict[str, Dict[str, Any]] = {}
        self._load()
        self._migrate_legacy_data()

    def _load(self):
        if os.path.exists(self.DATA_PATH):
            try:
                with open(self.DATA_PATH, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception as exc:
                logger.warning(f"胡萝卜数据加载失败: {exc}")
                self._data = {}
        else:
            self._data = {}

    def _save(self):
        try:
            with open(self.DATA_PATH, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            logger.error(f"胡萝卜数据保存失败: {exc}")

    def _key(self, user_id: int, is_group: bool = False, target_id: int = 0) -> str:
        return str(user_id)

    def _migrate_legacy_data(self):
        """将旧版按聊天上下文存储的数据迁移为按用户 ID 全局存储"""
        migrated: Dict[str, Dict[str, Any]] = {}
        changed = False
        for old_key, value in list(self._data.items()):
            if isinstance(old_key, str) and ":" in old_key:
                parts = old_key.split(":")
                if len(parts) >= 2 and parts[-1].isdigit():
                    user_id = parts[-1]
                    merged = migrated.setdefault(
                        user_id,
                        {
                            "carrots": 0,
                            "last_push": "",
                            "total_push": 0,
                            "total_luck": 0,
                            "total_dice": 0,
                        },
                    )
                    merged["carrots"] += int(value.get("carrots", 0))
                    merged["total_push"] += int(value.get("total_push", 0))
                    merged["total_luck"] += int(value.get("total_luck", 0))
                    merged["total_dice"] += int(value.get("total_dice", 0))
                    old_last = value.get("last_push", "")
                    if old_last and old_last > merged["last_push"]:
                        merged["last_push"] = old_last
                    del self._data[old_key]
                    changed = True
        if changed:
            self._data.update(migrated)
            self._save()
            logger.info("胡萝卜数据已迁移为按用户 ID 全局存储")

    def _ensure_user(self, key: str):
        if key not in self._data:
            self._data[key] = {
                "carrots": 0,
                "last_push": "",
                "total_push": 0,
                "total_luck": 0,
                "total_dice": 0,
            }

    async def balance(self, user_id: int, is_group: bool = False, target_id: int = 0) -> int:
        async with self._lock:
            key = self._key(user_id, is_group, target_id)
            self._ensure_user(key)
            return int(self._data[key].get("carrots", 0))

    async def push(self, user_id: int, is_group: bool = False, target_id: int = 0) -> tuple:
        async with self._lock:
            key = self._key(user_id, is_group, target_id)
            self._ensure_user(key)
            today = datetime.now().strftime("%Y-%m-%d")
            if self._data[key].get("last_push") == today:
                return False, self._data[key].get("carrots", 0)
            self._data[key]["carrots"] = self._data[key].get("carrots", 0) + 100
            self._data[key]["last_push"] = today
            self._data[key]["total_push"] = self._data[key].get("total_push", 0) + 1
            self._save()
            return True, self._data[key]["carrots"]

    async def dice(self, user_id: int, is_group: bool = False, target_id: int = 0, sides: int = 6, count: int = 1) -> tuple:
        async with self._lock:
            key = self._key(user_id, is_group, target_id)
            self._ensure_user(key)
            results = [random.randint(1, sides) for _ in range(count)]
            self._data[key]["total_dice"] = self._data[key].get("total_dice", 0) + count
            self._save()
            return results

    async def luck(self, user_id: int, is_group: bool = False, target_id: int = 0, count: int = 1) -> tuple:
        async with self._lock:
            key = self._key(user_id, is_group, target_id)
            self._ensure_user(key)
            cost = count * 10
            balance = self._data[key].get("carrots", 0)
            if balance < cost:
                return False, balance, cost, []
            self._data[key]["carrots"] = balance - cost
            # 抽奖概率配置：10%概率获得大奖
            LUCKY_PROBABILITY = 0.1
            NORMAL_PRIZE_MAX = 25
            LUCKY_PRIZE_MAX = 100000  # 限制大奖上限，避免数值过大

            prizes = []
            for i in range(count):
                if random.random() < LUCKY_PROBABILITY:
                    prizes.append(random.randint(0, LUCKY_PRIZE_MAX))
                else:
                    prizes.append(random.randint(0, NORMAL_PRIZE_MAX))

            total_prize = sum(prizes)
            self._data[key]["carrots"] = self._data[key].get("carrots", 0) + total_prize
            self._data[key]["total_luck"] = self._data[key].get("total_luck", 0) + count
            self._save()
            return True, self._data[key]["carrots"], cost, prizes


# ===================== BoxIM 主类 =====================

class BoxIM:
    """精简版 BoxIM SDK"""

    def __init__(self, auto_refresh_token: bool = True, auto_reconnect: bool = True):
        self.auto_refresh_token = auto_refresh_token
        self.auto_reconnect = auto_reconnect

        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.access_token_expires: float = 0
        self.refresh_token_expires: float = 0
        self.user_id: Optional[int] = None
        self.terminal: Terminal = Terminal.PC

        self.ws_connection: Optional[websockets.WebSocketClientProtocol] = None
        self.ws_task: Optional[asyncio.Task] = None
        self.ws_reconnect_count: int = 0
        self.ws_running: bool = False
        self._shutdown_event: Optional[asyncio.Event] = None

        self.message_handlers: Dict[str, List[Callable]] = defaultdict(list)
        self.command_handlers: Dict[str, Callable] = {}
        self.middleware_handlers: List[Callable] = []

        self.user = UserModule(self)
        self.message = MessageModule(self)
        self.chat = ChatHelper(self)
        self.uploader = FileUploader(self)

        self._tasks: List[asyncio.Task] = []

    @property
    def is_logged_in(self) -> bool:
        return self.access_token is not None and time.time() < self.access_token_expires

    def _get_headers(self) -> Dict[str, str]:
        return {
            "Accept": "application/json, text/plain, */*",
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Connection": "keep-alive",
            "Content-Type": "application/json",
            "Host": "www.boxim.online",
            "Origin": Config.BASE_URL,
            "Referer": f"{Config.BASE_URL}/",
            "User-Agent": Config.USER_AGENT,
            "accessToken": self.access_token or "",
        }

    async def login(
        self, username: str, password: str, terminal: Terminal = Terminal.PC
    ) -> bool:
        self.terminal = terminal
        api = APIClient(self)
        try:
            result = await api.request(
                "POST",
                "/api/login",
                json={
                    "terminal": terminal.value,
                    "userName": username,
                    "password": password,
                },
            )
            data = result["data"]
            self.access_token = data["accessToken"]
            self.refresh_token = data["refreshToken"]
            self.access_token_expires = time.time() + data["accessTokenExpiresIn"]
            self.refresh_token_expires = time.time() + data["refreshTokenExpiresIn"]

            user_info = await self.user.get_self_info()
            if user_info:
                self.user_id = user_info.id
                logger.info(f"登录成功: 用户ID={self.user_id}")
                if self.auto_refresh_token:
                    self._start_token_refresh_task()
                return True
            logger.error("登录后无法获取用户信息")
            return False
        except Exception as exc:
            logger.error(f"登录失败: {exc}")
            return False

    async def refresh_access_token(self) -> bool:
        if not self.refresh_token or time.time() > self.refresh_token_expires:
            logger.error("无法刷新 token: refresh_token 无效或已过期")
            return False
        api = APIClient(self)
        headers = self._get_headers()
        headers["refreshToken"] = self.refresh_token
        try:
            result = await api.request("PUT", "/api/refreshToken", headers=headers, json={})
            data = result["data"]
            self.access_token = data["accessToken"]
            self.refresh_token = data["refreshToken"]
            self.access_token_expires = time.time() + data["accessTokenExpiresIn"]
            self.refresh_token_expires = time.time() + data["refreshTokenExpiresIn"]
            logger.info("Token 刷新成功")
            return True
        except Exception as exc:
            logger.error(f"Token 刷新失败: {exc}")
            return False

    def _start_token_refresh_task(self):
        async def refresh_task():
            while self.is_logged_in:
                try:
                    wait_time = max(
                        0,
                        self.access_token_expires
                        - time.time()
                        - Config.TOKEN_REFRESH_THRESHOLD,
                    )
                    await asyncio.sleep(wait_time)
                    if self.is_logged_in:
                        await self.refresh_access_token()
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.error(f"Token 刷新任务异常: {exc}")
                    await asyncio.sleep(60)

        task = asyncio.create_task(refresh_task())
        self._tasks.append(task)

    def _is_ws_closed(self) -> bool:
        if not self.ws_connection:
            return True
        try:
            if hasattr(self.ws_connection, "closed"):
                return self.ws_connection.closed
            if hasattr(self.ws_connection, "close_code"):
                return self.ws_connection.close_code is not None
            return True
        except Exception:
            return True

    async def connect(self) -> bool:
        if not self.is_logged_in:
            logger.error("未登录，无法连接 WebSocket")
            return False
        if self.ws_running:
            logger.warning("WebSocket 已在运行")
            return True
        self.ws_running = True
        self.ws_task = asyncio.create_task(self._ws_loop())
        self._tasks.append(self.ws_task)
        for _ in range(10):
            if self.ws_connection and not self._is_ws_closed():
                return True
            await asyncio.sleep(0.5)
        return False

    async def disconnect(self):
        self.ws_running = False
        if self.ws_connection:
            await self.ws_connection.close()
            self.ws_connection = None
        if self.ws_task:
            self.ws_task.cancel()
            try:
                await self.ws_task
            except asyncio.CancelledError:
                pass

    async def _ws_loop(self):
        while self.ws_running:
            try:
                await self._ws_connect()
            except Exception as exc:
                logger.error(f"WebSocket 异常: {exc}")
            if self.ws_running and self.auto_reconnect:
                self.ws_reconnect_count += 1
                delay = min(
                    Config.RECONNECT_DELAY * (2 ** self.ws_reconnect_count),
                    Config.MAX_RECONNECT_DELAY,
                )
                logger.info(f"将在 {delay} 秒后重连...")
                await asyncio.sleep(delay)
            else:
                break

    async def _ws_connect(self):
        logger.info(f"正在连接 WebSocket... (第 {self.ws_reconnect_count + 1} 次)")
        async with websockets.connect(Config.WS_URL, ssl=ssl_context) as websocket:
            self.ws_connection = websocket
            self.ws_reconnect_count = 0
            await self._ws_auth()
            heartbeat_task = asyncio.create_task(self._ws_heartbeat())
            try:
                await self._ws_receive()
            finally:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

    async def _ws_auth(self):
        auth_msg = json.dumps(
            {"cmd": WSCommand.AUTH.value, "data": {"accessToken": self.access_token}}
        )
        await self.ws_connection.send(auth_msg)
        logger.info("WebSocket 认证已发送")

    async def _ws_heartbeat(self):
        while True:
            try:
                heartbeat_msg = json.dumps(
                    {"cmd": WSCommand.HEARTBEAT.value, "data": {}}
                )
                await self.ws_connection.send(heartbeat_msg)
                await asyncio.sleep(Config.HEARTBEAT_INTERVAL)
            except Exception as exc:
                logger.error(f"心跳发送失败: {exc}")
                break

    async def _ws_receive(self):
        async for message in self.ws_connection:
            try:
                data = json.loads(message)
                await self._handle_ws_message(data)
            except Exception as exc:
                logger.error(f"处理 WebSocket 消息失败: {exc}")

    async def _handle_ws_message(self, data: Dict):
        cmd = data.get("cmd")
        msg_data = data.get("data", {})
        if cmd == WSCommand.PRIVATE_MESSAGE:
            msg = Message(msg_data, is_group=False)
            await self._dispatch_message(msg, "private")
        elif cmd == WSCommand.GROUP_MESSAGE:
            msg = Message(msg_data, is_group=True)
            await self._dispatch_message(msg, "group")
        elif cmd == WSCommand.FORCE_OFFLINE:
            logger.warning("收到强制下线通知")
            self.ws_running = False

    async def _dispatch_message(self, message: Union[Message, Dict], msg_type: str):
        if isinstance(message, Message):
            if message.type == MessageType.TEXT:
                text = message.parsed_content.get("text", "")
                if not str(text).strip():
                    return
            else:
                parsed = message.parsed_content
                if isinstance(parsed, dict) and parsed.get("raw", "") == "":
                    return

        for handler in self.middleware_handlers:
            try:
                result = await handler(message, msg_type)
                if result is False:
                    return
            except Exception as exc:
                logger.error(f"中间件处理异常: {exc}")

        for handler in self.message_handlers.get(msg_type, []):
            try:
                await handler(message)
            except Exception as exc:
                logger.error(f"消息处理异常: {exc}")

    def on_private_message(self, func: Callable = None):
        def decorator(f):
            self.message_handlers["private"].append(f)
            return f
        return decorator(func) if func else decorator

    def on_group_message(self, func: Callable = None):
        def decorator(f):
            self.message_handlers["group"].append(f)
            return f
        return decorator(func) if func else decorator

    async def run(self):
        if not self.is_logged_in:
            raise AuthException("请先登录")
        await self.connect()
        self._shutdown_event = asyncio.Event()
        try:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        except KeyboardInterrupt:
            logger.info("收到中断信号")
        finally:
            await self.stop()

    async def stop(self):
        logger.info("正在停止 BoxIM...")
        if self._shutdown_event:
            self._shutdown_event.set()
        try:
            await self.disconnect()
        except Exception as exc:
            logger.error(f"断开 WebSocket 时出错: {exc}")
        for task in list(self._tasks):
            if not task.done():
                try:
                    task.cancel()
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception as exc:
                    logger.error(f"取消任务时出错: {exc}")


# ===================== 音乐服务配置 =====================

DOWNLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music_downloads")
FFMPEG_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "ffmpeg-2026-07-23-git-80eb9e99b9-full_build",
    "bin",
)
MAX_RESULTS = 10
API_TIMEOUT = aiohttp.ClientTimeout(total=20)
DOWNLOAD_TIMEOUT = aiohttp.ClientTimeout(total=120)

MUSIC_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


# ===================== 音乐数据模型 =====================

@dataclass
class Track:
    uid: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""
    source: str = "kuwo"
    audio_url: str = ""
    cover_url: str = ""
    lrc: str = ""
    duration: float = 0.0
    quality_label: str = ""
    songid: str = ""
    extra: Dict = field(default_factory=dict)
    details_loaded: bool = False

    def display_name(self) -> str:
        return f"{self.title or 'Unknown'} - {self.artist or '未知歌手'}"


# ===================== 音乐服务（仅酷我） =====================

class MusicService:
    """异步音乐搜索与下载服务，仅使用酷我音乐源"""

    def __init__(self):
        self.session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(headers=MUSIC_HEADERS, timeout=API_TIMEOUT)
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
            self.session = None

    async def search_kuwo(self, keyword: str, limit: int = MAX_RESULTS) -> List[Track]:
        if not self.session:
            raise RuntimeError("MusicService 未进入 async context")
        url = f"https://kw-api.cenguigui.cn/?name={quote(keyword)}&page=1&limit={limit}"
        data = await self._get_json(url)
        if not data or data.get("code") != 200 or not isinstance(data.get("data"), list):
            return []
        tracks = []
        for it in data["data"]:
            rid = it.get("rid")
            if not rid:
                continue
            tracks.append(
                Track(
                    uid=f"kuwo-{rid}",
                    source="kuwo",
                    title=it.get("name", ""),
                    artist=it.get("artist", ""),
                    album=it.get("album", ""),
                    cover_url=it.get("pic") or "",
                    songid=str(rid),
                )
            )
        return tracks

    async def get_track_by_uid(self, uid: str) -> Optional[Track]:
        if not uid.startswith("kuwo-"):
            return None
        rid = uid.split("-", 1)[1]
        if not rid:
            return None
        track = Track(uid=uid, source="kuwo", songid=rid)
        await self._fetch_kuwo_details(track)
        return track if track.audio_url else None

    async def ensure_details(self, track: Track) -> None:
        if track.details_loaded and track.audio_url:
            return
        await self._fetch_kuwo_details(track)

    async def get_audio_url(self, track: Track) -> Optional[str]:
        """获取歌曲音频直链（不下载文件）"""
        await self.ensure_details(track)
        return track.audio_url or None

    async def download_audio(self, track: Track, save_dir: str) -> Optional[str]:
        await self.ensure_details(track)
        if not track.audio_url:
            return None
        os.makedirs(save_dir, exist_ok=True)
        ext = self._guess_ext(track.audio_url)
        filename = MusicService._safe_filename(track.display_name(), ext)
        save_path = os.path.join(save_dir, filename)
        if await self._download_to_path(track.audio_url, save_path, min_size=1024):
            real_ext = self._detect_audio_ext(save_path)
            if real_ext and not save_path.lower().endswith(real_ext):
                base_name = os.path.splitext(os.path.basename(save_path))[0]
                new_name = MusicService._safe_filename(base_name, real_ext)
                new_path = os.path.join(save_dir, new_name)
                os.rename(save_path, new_path)
                save_path = new_path
            return save_path
        return None

    async def download_cover(self, track: Track, save_dir: str) -> Optional[str]:
        if not track.cover_url:
            await self.ensure_details(track)
        if not track.cover_url:
            return None
        os.makedirs(save_dir, exist_ok=True)
        ext = self._guess_image_ext(track.cover_url)
        filename = MusicService._safe_filename(track.display_name(), ext, suffix="_cover")
        save_path = os.path.join(save_dir, filename)
        if await self._download_to_path(track.cover_url, save_path, min_size=100):
            return save_path
        return None

    async def download_lrc(self, track: Track, save_dir: str) -> Optional[str]:
        if not track.lrc:
            await self.ensure_details(track)
        if not track.lrc:
            return None
        os.makedirs(save_dir, exist_ok=True)
        filename = MusicService._safe_filename(track.display_name(), ".lrc")
        save_path = os.path.join(save_dir, filename)
        try:
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(track.lrc)
            return save_path
        except Exception as exc:
            logger.error(f"保存歌词失败: {exc}")
            return None

    async def compress_audio(
        self, file_path: str, max_size_mb: float = 15.0
    ) -> Optional[str]:
        if not file_path or not os.path.exists(file_path):
            return None
        max_size = max_size_mb * 1024 * 1024
        original_size = os.path.getsize(file_path)
        if original_size <= max_size:
            return file_path

        ffmpeg = self._find_ffmpeg()
        if not ffmpeg:
            logger.warning("ffmpeg 未安装，无法压缩音频，将使用原文件发送")
            return file_path

        base, ext = os.path.splitext(file_path)
        ext = ext.lower()
        save_dir = os.path.dirname(file_path)
        base_name = os.path.splitext(os.path.basename(file_path))[0]
        output_name = MusicService._safe_filename(base_name, ".mp3", suffix="_compressed")
        output_path = os.path.join(save_dir, output_name)
        bitrates = ["192k", "128k", "96k", "64k"]
        best_path = file_path
        best_size = original_size

        for bitrate in bitrates:
            try:
                await asyncio.to_thread(
                    self._run_ffmpeg_compress, ffmpeg, file_path, output_path, bitrate
                )
            except Exception as exc:
                logger.warning(f"ffmpeg 压缩失败 [{bitrate}]: {exc}")
                continue
            if not os.path.exists(output_path):
                continue
            size = os.path.getsize(output_path)
            if size <= max_size:
                return output_path
            if size < best_size:
                best_size = size
                best_path = output_path

        if best_path != file_path and os.path.exists(best_path):
            return best_path
        return file_path

    def _run_ffmpeg_compress(
        self, ffmpeg: str, input_path: str, output_path: str, bitrate: str
    ) -> None:
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except Exception:
                pass
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            input_path,
            "-c:a",
            "libmp3lame",
            "-b:a",
            bitrate,
            "-map_metadata",
            "0",
            "-id3v2_version",
            "3",
            output_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg error: {result.stderr}")

    async def _fetch_kuwo_details(self, track: Track) -> None:
        if not track.songid:
            return
        url = (
            f"https://kw-api.cenguigui.cn/"
            f"?id={quote(str(track.songid))}&type=song&level=zp&format=json"
        )
        data = await self._get_json(url)
        if not data or data.get("code") != 200 or not isinstance(data.get("data"), dict):
            return
        d = data["data"]
        track.title = d.get("name") or track.title
        track.artist = d.get("artist") or track.artist
        track.album = d.get("album") or track.album
        track.cover_url = d.get("pic") or track.cover_url
        track.audio_url = d.get("url") or track.audio_url
        track.lrc = d.get("lyric") or track.lrc
        track.duration = self._parse_duration(d.get("duration"))
        track.quality_label = self._infer_quality_label(track.audio_url)
        track.details_loaded = True

    async def _download_to_path(
        self, url: str, save_path: str, min_size: int = 0
    ) -> bool:
        try:
            async with self.session.get(url, timeout=DOWNLOAD_TIMEOUT) as resp:
                resp.raise_for_status()
                content = await resp.read()
                if min_size and len(content) < min_size:
                    raise ValueError(f"文件过小 ({len(content)} bytes)")
                with open(save_path, "wb") as f:
                    f.write(content)
            return True
        except Exception as exc:
            logger.error(f"下载失败 [{url}]: {exc}")
            if os.path.exists(save_path):
                try:
                    os.remove(save_path)
                except Exception:
                    pass
            return False

    async def _get_json(self, url: str) -> Optional[dict]:
        try:
            async with self.session.get(url, timeout=API_TIMEOUT) as resp:
                resp.raise_for_status()
                return await resp.json()
        except Exception as exc:
            logger.debug(f"请求失败 {url}: {exc}")
            return None

    @staticmethod
    def _safe_filename(name: str, ext: str, suffix: str = "") -> str:
        base = re.sub(r'[\\/:*?"<>|]', "_", name)
        max_chars = 64 - len(suffix) - len(ext)
        if max_chars < 1:
            max_chars = 1
        if len(base) > max_chars:
            base = base[:max_chars]
        max_bytes = 128 - len(suffix.encode("utf-8")) - len(ext.encode("utf-8"))
        while len(base.encode("utf-8")) > max_bytes and base:
            base = base[:-1]
        return f"{base}{suffix}{ext}"

    @staticmethod
    def _parse_duration(v) -> float:
        try:
            return float(v)
        except Exception:
            return 0.0

    @staticmethod
    def _infer_quality_label(url: str) -> str:
        if not url:
            return ""
        base = url.split("?")[0].lower()
        if re.search(r"\.(flac|wav|ape|alac|aiff)(?:\?|$)", base):
            return "无损"
        if re.search(r"320", base):
            return "320K"
        if re.search(r"128", base):
            return "128K"
        return ""

    @staticmethod
    def _guess_ext(url: str) -> str:
        base = url.split("?")[0]
        ext = os.path.splitext(base)[1].lower()
        if ext in {".mp3", ".flac", ".wav", ".m4a", ".ogg"}:
            return ext
        return ".mp3"

    @staticmethod
    def _guess_image_ext(url: str) -> str:
        base = url.split("?")[0]
        ext = os.path.splitext(base)[1].lower()
        if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            return ext
        return ".jpg"

    @staticmethod
    def _detect_audio_ext(path: str) -> Optional[str]:
        try:
            with open(path, "rb") as f:
                header = f.read(12)
        except Exception:
            return None
        if header[:4] == b"fLaC":
            return ".flac"
        if header[:4] in (b"RIFF", b"RIFX"):
            return ".wav"
        if header[:4] == b"OggS":
            return ".ogg"
        if header[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
            return ".mp3"
        if header[4:8] == b"ftyp":
            return ".m4a"
        return None

    @staticmethod
    def _find_ffmpeg() -> Optional[str]:
        candidates = []
        if os.path.isdir(FFMPEG_DIR):
            candidates.append(os.path.join(FFMPEG_DIR, "ffmpeg.exe"))
        for name in ("ffmpeg", "ffmpeg.exe"):
            system_path = shutil.which(name)
            if system_path:
                candidates.append(system_path)
        for path in candidates:
            if os.path.isfile(path):
                return path
        return None


# ===================== 机器人 =====================

class Huluobot:
    """胡萝bot - BoxIM 多功能机器人"""

    def __init__(
        self,
        username: str,
        password: str,
        activity_interval: float = 60.0,
        activity_timeout_minutes: float = 30.0,
        activity_max_retries: int = 3,
        auto_talk: bool = True,
        auto_unban_expired: bool = True,
        rate_limit_config: Optional[Dict[str, Any]] = None,
    ):
        self.username = username
        self.password = password
        self.bot = BoxIM(auto_refresh_token=True, auto_reconnect=True)
        self.music = MusicService()
        self.bank = CarrotBank()
        self._results: Dict[str, List[Track]] = {}

        self._group_last_message: Dict[int, float] = {}
        self._group_last_auto: Dict[int, float] = {}
        self._auto_chat_messages = [
            "饿啊！",
            "有人吗",
            "好闲啊",
            "好安静...",
            "都在忙什么呢？",
            "冒个泡",
            "在吗在吗",
            "今天好冷清",
        ]
        self._activity_task: Optional[asyncio.Task] = None
        self._activity_interval = activity_interval
        self._activity_idle_threshold = activity_timeout_minutes * 60
        self._activity_max_retries = max(0, activity_max_retries)

        self._auto_talk = auto_talk
        self._auto_unban_expired = auto_unban_expired

        rate_limit_config = rate_limit_config or {}
        self._rate_limiter = CommandRateLimiter(
            max_per_minute=rate_limit_config.get("max_per_minute", 64),
            max_per_hour=rate_limit_config.get("max_per_hour", 600),
            repeat_window_seconds=rate_limit_config.get("repeat_window_seconds", 25),
            repeat_count_limit=rate_limit_config.get("repeat_count_limit", 15),
            warn_threshold=rate_limit_config.get("warn_threshold", 10),
            sync_blacklist=rate_limit_config.get("sync_blacklist", True),
        )

        self._setup_handlers()

    def _setup_handlers(self):
        @self.bot.on_private_message
        async def on_private(message: Message):
            asyncio.create_task(self._handle_message(message, is_group=False))

        @self.bot.on_group_message
        async def on_group(message: Message):
            asyncio.create_task(self._handle_message(message, is_group=True))

    async def _handle_message(self, message: Message, is_group: bool):
        if message.type != MessageType.TEXT:
            return
        text = message.parsed_content.get("text", "").strip()
        if not text:
            return

        sender_id = message.send_id
        target_id = message.group_id if is_group else sender_id

        if is_group:
            self._group_last_message[target_id] = time.time()
            at_users = getattr(message, "at_user_ids", []) or []
            is_at_me = self.bot.user_id and self.bot.user_id in at_users
            is_cmd = text.startswith("/")
            if not is_at_me and not is_cmd:
                return
            text = re.sub(r"@[^\s@]+", "", text).strip()
            if not text:
                return

        logger.info(f"收到{'群聊' if is_group else '私聊'}消息 [{sender_id}]: {text}")

        try:
            ok, reason = await self._rate_limiter.check(
                sender_id, command=text, boxim_instance=self.bot
            )
            if not ok:
                await self._send_text(target_id, reason, is_group)
                return
            # 只是警告时仍允许执行，但先发送提示
            if reason:
                await self._send_text(target_id, reason, is_group)
        except Exception as exc:
            logger.exception(f"速率检查异常: {exc}")

        try:
            reply = await self._process_command(text, sender_id, target_id, is_group)
            if reply:
                await self._send_text(target_id, reply, is_group)
        except Exception as exc:
            logger.exception(f"处理消息异常: {exc}")
            await self._send_text(target_id, f"处理出错了: {exc}", is_group)

    async def _process_command(
        self, text: str, sender_id: int, target_id: int, is_group: bool
    ) -> Optional[str]:
        key = f"{'group' if is_group else 'private'}:{target_id}"
        parts = text.split(maxsplit=1)
        root = parts[0].lower() if parts else ""
        arg = parts[1] if len(parts) > 1 else ""

        if root == "/help":
            return self._help_text()

        if root == "/push":
            return await self._handle_push(sender_id, is_group, target_id)

        if root == "/dice":
            return await self._handle_dice(arg, sender_id, is_group, target_id)

        if root == "/luck":
            return await self._handle_luck(arg, sender_id, is_group, target_id)

        if root == "/music":
            return await self._handle_music(arg, target_id, is_group, key)

        # 彩蛋命令，不在帮助中显示
        if root == "/fuck":
            return "我草泥马"

        return None

    def _help_text(self) -> str:
        return (
            "胡萝bot 命令列表\n"
            "/help                    - 显示本帮助\n"
            "/push                    - 每日打卡，+100 胡萝卜\n"
            "/music search <音乐名>   - 搜索酷我音乐\n"
            "/music get <uid>         - 获取歌曲音频链接\n"
            "/dice <面数> <次数>      - 投掷骰子（默认 6 面 1 次）\n"
            "/luck <次数>             - 抽奖，每次 10 胡萝卜"
        )

    async def _handle_push(self, sender_id: int, is_group: bool, target_id: int) -> str:
        ok, balance = await self.bank.push(sender_id, is_group, target_id)
        if ok:
            return f"打卡成功！获得 100 根胡萝卜\n当前余额：{balance} 根胡萝卜"
        return f"今天已经打过卡啦，明天再来吧~\n当前余额：{balance} 根胡萝卜"

    async def _handle_dice(
        self, arg: str, sender_id: int, is_group: bool, target_id: int
    ) -> str:
        tokens = arg.split()
        try:
            sides = int(tokens[0]) if len(tokens) > 0 else 6
            count = int(tokens[1]) if len(tokens) > 1 else 1
        except ValueError:
            return "参数格式错误，例如：/dice 6 3"
        if sides < 2 or sides > 1000:
            return "面数请在 2-1000 之间"
        if count < 1 or count > 20:
            return "次数请在 1-20 之间"
        results = await self.bank.dice(sender_id, is_group, target_id, sides, count)
        total = sum(results)
        result_str = ", ".join(str(r) for r in results)
        return f"🎲 投掷 {count} 个 {sides} 面骰子：{result_str}\n总和：{total}"

    async def _handle_luck(
        self, arg: str, sender_id: int, is_group: bool, target_id: int
    ) -> str:
        try:
            count = int(arg.strip()) if arg.strip() else 1
        except ValueError:
            return "参数格式错误，例如：/luck 3"
        if count < 1 or count > 20:
            return "次数请在 1-20 之间"
        ok, balance, cost, prizes = await self.bank.luck(
            sender_id, is_group, target_id, count
        )
        if not ok:
            return f"胡萝卜不足，需要 {cost} 根，当前只有 {balance} 根"
        total = sum(prizes)
        prize_str = ", ".join(f"{p}" for p in prizes)
        net = total - cost
        emoji = "🎉" if net >= 0 else "😢"
        return (
            f"{emoji} 抽奖 {count} 次，每次 10 胡萝卜\n"
            f"花费：{cost}，中奖：{prize_str}（合计 {total}）\n"
            f"净盈亏：{net:+d}\n"
            f"当前余额：{balance} 根胡萝卜"
        )

    async def _handle_music(
        self, arg: str, target_id: int, is_group: bool, key: str
    ) -> Optional[str]:
        parts = arg.split(maxsplit=1)
        cmd = parts[0].lower() if len(parts) > 0 else ""
        sub_arg = parts[1] if len(parts) > 1 else ""

        if not cmd:
            return (
                "🎵 音乐命令\n"
                "/music search <音乐名>  - 搜索音乐，返回 uid\n"
                "/music get <uid>        - 下载并发送封面、歌词、音频"
            )

        if cmd in ("search", "搜索", "s"):
            if not sub_arg:
                return "请输入音乐名，例如：/music search 周杰伦"
            await self._send_text(target_id, f"正在搜索「{sub_arg}」…", is_group)
            results = await self.music.search_kuwo(sub_arg)
            if not results:
                return f"没找到「{sub_arg}」，换个关键词试试吧。"
            self._results[key] = results
            lines = [f"找到 {len(results)} 首关于「{sub_arg}」的歌曲："]
            for idx, track in enumerate(results, 1):
                quality = f" [{track.quality_label}]" if track.quality_label else ""
                if track.duration > 0:
                    duration = (
                        f"{int(track.duration // 60)}:{int(track.duration % 60):02d}"
                    )
                else:
                    duration = "--:--"
                lines.append(
                    f"{idx}. {track.display_name()}\n"
                    f"   uid: {track.uid} | 时长: {duration}{quality}"
                )
            lines.append("")
            lines.append("回复 /music get <uid> 即可获取对应歌曲音频链接")
            return "\n".join(lines)

        if cmd in ("get", "下载", "g"):
            if not sub_arg:
                return "请输入 uid，例如：/music get kuwo-12345"
            return await self._handle_get(sub_arg, target_id, is_group, key)

        return "未知 /music 命令，发送 /music search 查看帮助。"

    async def _send_url(self, target_id: int, text: str, is_group: bool) -> bool:
        """将 URL 作为普通文本消息发送"""
        return await self._send_text(target_id, text, is_group)

    async def _handle_get(
        self, uid: str, target_id: int, is_group: bool, key: str
    ) -> Optional[str]:
        track = None
        for t in self._results.get(key, []):
            if t.uid == uid:
                track = t
                break
        if not track:
            await self._send_text(target_id, f"正在查询 uid {uid}…", is_group)
            track = await self.music.get_track_by_uid(uid)
        if not track:
            return f"未找到 uid 为 {uid} 的歌曲，或该歌曲暂无音源。"

        await self._send_text(
            target_id, f"正在准备「{track.display_name()}」…", is_group
        )

        audio_url = await self.music.get_audio_url(track)
        if not audio_url:
            return "该歌曲暂无可播放音源。"

        await self._send_text(
            target_id,
            f"🎵 {track.display_name()}\n{audio_url}",
            is_group,
        )
        return f"「{track.display_name()}」音频链接已发送。"

    async def _send_text(self, target_id: int, text: str, is_group: bool):
        try:
            if is_group:
                await self.bot.chat.send_group_text(target_id, text)
            else:
                await self.bot.chat.send_private_text(target_id, text)
        except Exception as exc:
            logger.error(f"发送文本失败: {exc}")

    async def _send_file(self, target_id: int, file_path: str, is_group: bool) -> bool:
        try:
            if is_group:
                msg_id = await self.bot.chat.send_group_file(target_id, file_path)
            else:
                msg_id = await self.bot.chat.send_private_file(target_id, file_path)
            return msg_id is not None
        except Exception as exc:
            logger.error(f"发送文件失败: {exc}")
            return False

    def _rename_for_send(self, kind: str, file_path: str, save_dir: str) -> Optional[str]:
        """将发送的文件重命名为 music.<ext> 系列，避免上传出现随机文件名。"""
        try:
            ext = os.path.splitext(file_path)[1].lower() or ""
            if kind == "cover":
                new_name = MusicService._safe_filename("music", ext, suffix="_cover")
            elif kind == "lrc":
                new_name = "music.lrc"
            else:
                new_name = f"music{ext}" if ext else "music"
            new_path = os.path.join(save_dir, new_name)
            if os.path.abspath(new_path) == os.path.abspath(file_path):
                return file_path
            if os.path.exists(new_path):
                try:
                    os.remove(new_path)
                except Exception:
                    pass
            os.rename(file_path, new_path)
            return new_path
        except Exception as exc:
            logger.warning(f"重命名发送文件失败，使用原文件: {exc}")
            return file_path

    def _start_activity_task(self):
        async def activity_loop():
            while self.bot.is_logged_in:
                try:
                    if self._auto_talk:
                        await self._check_group_activity()
                    if self._auto_unban_expired:
                        await self._rate_limiter.auto_unban_expired(self.bot)
                    await asyncio.sleep(self._activity_interval)
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.error(f"群聊活跃检查异常: {exc}")
                    await asyncio.sleep(self._activity_interval)

        self._activity_task = asyncio.create_task(activity_loop())
        self.bot._tasks.append(self._activity_task)
        logger.info("群聊自动活跃任务已启动")

    async def _check_group_activity(self):
        now = time.time()
        threshold = self._activity_idle_threshold
        for group_id, last_msg_time in list(self._group_last_message.items()):
            if now - last_msg_time < threshold:
                continue
            last_auto = self._group_last_auto.get(group_id, 0)
            # 只有在上次自动发言之后群里又有新消息时，才再次触发
            if last_auto >= last_msg_time:
                continue
            message = random.choice(self._auto_chat_messages)
            for attempt in range(self._activity_max_retries + 1):
                try:
                    await self._send_text(group_id, message, is_group=True)
                    self._group_last_auto[group_id] = now
                    logger.info(f"群 {group_id} 超过 {threshold // 60} 分钟无消息，自动发言: {message}")
                    break
                except Exception as exc:
                    logger.error(f"自动群聊发言失败 (尝试 {attempt + 1}/{self._activity_max_retries + 1}): {exc}")
                    if attempt < self._activity_max_retries:
                        await asyncio.sleep(2)

    async def run(self):
        async with self.music:
            logger.info(f"正在登录 BoxIM: {self.username}")
            if not await self.bot.login(self.username, self.password, Terminal.PC):
                logger.error("BoxIM 登录失败，请检查用户名密码")
                return
            logger.info("登录成功，启动胡萝bot…")
            self._start_activity_task()
            try:
                await self.bot.run()
            finally:
                if self._activity_task and not self._activity_task.done():
                    self._activity_task.cancel()
                    try:
                        await self._activity_task
                    except asyncio.CancelledError:
                        pass


# ===================== 入口 =====================

CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "bot.ini"
)


def _parse_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"true", "1", "yes", "on", "enabled"}


def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        raise FileNotFoundError(
            f"配置文件不存在: {CONFIG_PATH}\n"
            "请创建该文件并写入:\n"
            "[BoxIM]\n"
            "username = 你的账号\n"
            "password = 你的密码\n\n"
            "[RateLimit]\n"
            "activity_interval = 60.0\n"
            "activity_timeout = 30.0\n"
            "activity_max_retries = 3\n"
            "max_per_minute = 64\n"
            "max_per_hour = 600\n"
            "repeat_window_seconds = 25\n"
            "repeat_count_limit = 15\n"
            "warn_threshold = 10\n"
            "sync_blacklist = false\n\n"
            "[shout]\n"
            "auto_talk = true\n\n"
            "[ban]\n"
            "auto_unban_expired = true"
        )
    cfg = configparser.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")

    def get(section: str, option: str, fallback: Any = None):
        if not cfg.has_option(section, option):
            return fallback
        return cfg.get(section, option)

    def getfloat(section: str, option: str, fallback: float = 0.0):
        if not cfg.has_option(section, option):
            return fallback
        try:
            return cfg.getfloat(section, option)
        except ValueError:
            logger.warning(f"配置项 [{section}]{option} 不是有效数字，使用默认值 {fallback}")
            return fallback

    def getint(section: str, option: str, fallback: int = 0):
        if not cfg.has_option(section, option):
            return fallback
        try:
            return cfg.getint(section, option)
        except ValueError:
            logger.warning(f"配置项 [{section}]{option} 不是有效整数，使用默认值 {fallback}")
            return fallback

    config = {
        "username": cfg.get("BoxIM", "username"),
        "password": cfg.get("BoxIM", "password"),
        "activity_interval": getfloat("RateLimit", "activity_interval", 60.0),
        "activity_timeout": getfloat("RateLimit", "activity_timeout", 30.0),
        "activity_max_retries": getint("RateLimit", "activity_max_retries", 3),
        "auto_talk": _parse_bool(get("shout", "auto_talk"), True),
        "auto_unban_expired": _parse_bool(get("ban", "auto_unban_expired"), True),
        "rate_limit_config": {
            "max_per_minute": getint("RateLimit", "max_per_minute", 64),
            "max_per_hour": getint("RateLimit", "max_per_hour", 600),
            "repeat_window_seconds": getint("RateLimit", "repeat_window_seconds", 25),
            "repeat_count_limit": getint("RateLimit", "repeat_count_limit", 15),
            "warn_threshold": getint("RateLimit", "warn_threshold", 10),
            "sync_blacklist": _parse_bool(get("RateLimit", "sync_blacklist"), True),
        },
    }
    return config


async def main():
    try:
        config = load_config()
    except Exception as exc:
        logger.error(f"读取配置失败: {exc}")
        sys.exit(1)

    bot = Huluobot(
        username=config["username"],
        password=config["password"],
        activity_interval=config["activity_interval"],
        activity_timeout_minutes=config["activity_timeout"],
        activity_max_retries=config["activity_max_retries"],
        auto_talk=config["auto_talk"],
        auto_unban_expired=config["auto_unban_expired"],
        rate_limit_config=config.get("rate_limit_config"),
    )
    try:
        await bot.run()
    except KeyboardInterrupt:
        logger.info("收到中断信号，正在退出…")
    except Exception as exc:
        logger.exception(f"机器人异常退出: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
