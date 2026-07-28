#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 客户端管理器"""

import asyncio
import json
import logging
import os
import time
import uuid
import mimetypes
from typing import Optional, List, Dict, Any, Callable

import aiohttp

from .api_client import APIClient
from .websocket_client import WebSocketClient
from .models import (
    UserInfo, FriendInfo, GroupInfo, GroupMember, Message,
    FriendRequest, BlacklistItem, Favorite, Sticker, StickerAlbum, StickerCustom,
)
from .enums import MessageType, Terminal
from .exceptions import AuthException, UploadException
from storage.offline_cache import OfflineCache

logger = logging.getLogger(__name__)


class ClientManager:
    """BoxIM 客户端管理器"""

    def __init__(self):
        self.api = APIClient()
        self.ws: Optional[WebSocketClient] = None
        self.user_id: Optional[int] = None
        self.user_info: Optional[UserInfo] = None
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.access_token_expires: float = 0
        self.refresh_token_expires: float = 0
        self.offline_cache: Optional[OfflineCache] = None
        self._private_message_handler: Optional[Callable] = None
        self._group_message_handler: Optional[Callable] = None

    @property
    def is_logged_in(self) -> bool:
        return self.access_token is not None and time.time() < self.access_token_expires

    async def login(self, username: str, password: str, terminal: Terminal = Terminal.PC) -> bool:
        try:
            result = await self.api.request(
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

            self.api.set_access_token(self.access_token)
            user_info = await self.get_self_info()
            if user_info:
                self.user_id = user_info.id
                self.user_info = user_info
                self.offline_cache = OfflineCache(user_id=self.user_id)
                logger.info(f"登录成功: 用户ID={self.user_id}")
                return True
            logger.error("登录后无法获取用户信息")
            return False
        except Exception as exc:
            logger.error(f"登录失败: {exc}")
            return False

    async def register(self, username: str, password: str, nick_name: str) -> bool:
        try:
            result = await self.api.request(
                "POST",
                "/api/register",
                json={
                    "userName": username,
                    "password": password,
                    "nickName": nick_name,
                },
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"注册失败: {exc}")
            return False

    async def get_self_info(self) -> Optional[UserInfo]:
        try:
            result = await self.api.request("GET", "/api/user/self")
            return UserInfo.from_dict(result["data"])
        except Exception as exc:
            logger.error(f"获取用户信息失败: {exc}")
            return None

    async def get_friend_list(self) -> List[FriendInfo]:
        try:
            result = await self.api.request("GET", "/api/friend/list")
            return [FriendInfo.from_dict(f) for f in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取好友列表失败: {exc}")
            return []

    async def get_group_list(self) -> List[GroupInfo]:
        try:
            result = await self.api.request("GET", "/api/group/list")
            return [GroupInfo.from_dict(g) for g in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取群组列表失败: {exc}")
            return []

    def _quote_message_to_vo(self, quote_message: Optional[Dict]) -> Optional[Dict]:
        """将本地/服务端返回的引用消息 dict 转换为接口要求的 QuoteMessageVO"""
        if not quote_message:
            return None
        try:
            return {
                "id": int(quote_message.get("id") or quote_message.get("messageId") or 0),
                "sendId": int(quote_message.get("send_id") or quote_message.get("sendId") or 0),
                "content": quote_message.get("content", ""),
                "type": int(quote_message.get("type", 0)),
                "status": int(quote_message.get("status", 0)),
                "sendTime": quote_message.get("send_time") or quote_message.get("sendTime") or "",
            }
        except Exception:
            return None

    async def send_private_message(
        self,
        user_id: int,
        content: str,
        msg_type: MessageType = MessageType.TEXT,
        receipt: bool = True,
        quote_message: Optional[Dict] = None,
    ) -> Optional[int]:
        payload = {
            "tmpId": str(uuid.uuid4().int)[:16],
            "content": content,
            "type": msg_type.value,
            "recvId": user_id,
            "receipt": bool(receipt),
        }
        quote_vo = self._quote_message_to_vo(quote_message)
        if quote_vo:
            payload["quoteMessage"] = quote_vo
        try:
            result = await self.api.request(
                "POST", "/api/message/private/send", json=payload
            )
            return result["data"].get("id")
        except Exception as exc:
            logger.error(f"发送私聊消息失败: {exc}")
            return None

    async def send_group_message(
        self,
        group_id: int,
        content: str,
        msg_type: MessageType = MessageType.TEXT,
        at_user_ids: List[int] = None,
        receipt: bool = True,
        quote_message: Optional[Dict] = None,
    ) -> Optional[int]:
        payload = {
            "tmpId": str(uuid.uuid4().int)[:16],
            "content": content,
            "type": msg_type.value,
            "groupId": group_id,
            "atUserIds": at_user_ids or [],
            "receipt": bool(receipt),
        }
        quote_vo = self._quote_message_to_vo(quote_message)
        if quote_vo:
            payload["quoteMessage"] = quote_vo
        try:
            result = await self.api.request(
                "POST", "/api/message/group/send", json=payload
            )
            return result["data"].get("id")
        except Exception as exc:
            logger.error(f"发送群聊消息失败: {exc}")
            return None

    async def recall_message(self, is_group: bool, msg_id: int) -> bool:
        """撤回消息

        API:
          DELETE /api/message/private/recall/{id}
          DELETE /api/message/group/recall/{id}
        """
        try:
            if is_group:
                result = await self.api.request(
                    "DELETE", f"/api/message/group/recall/{msg_id}"
                )
            else:
                result = await self.api.request(
                    "DELETE", f"/api/message/private/recall/{msg_id}"
                )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"撤回消息失败: {exc}")
            return False

    async def delete_message(
        self, is_group: bool, chat_id: int, msg_ids: List[int]
    ) -> bool:
        """删除消息（仅本地 + 服务端撤回类似接口）

        API:
          DELETE /api/message/private/deleteMessage   {chatId, messageIds}
          DELETE /api/message/group/deleteMessage     {chatId, messageIds}
        """
        try:
            payload = {"chatId": chat_id, "messageIds": msg_ids}
            if is_group:
                result = await self.api.request(
                    "DELETE", "/api/message/group/deleteMessage", json=payload
                )
            else:
                result = await self.api.request(
                    "DELETE", "/api/message/private/deleteMessage", json=payload
                )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"删除消息失败: {exc}")
            return False

    async def get_group_members(
        self, group_id: int, version: int = 0
    ) -> List[GroupMember]:
        """获取群成员

        API:
          GET /api/group/members/{groupId}?version=0
        """
        try:
            result = await self.api.request(
                "GET", f"/api/group/members/{group_id}", params={"version": version}
            )
            data = result.get("data") or {}
            items = data if isinstance(data, list) else data.get("list", [])
            return [GroupMember.from_dict(m) for m in items]
        except Exception as exc:
            logger.error(f"获取群成员失败: {exc}")
            return []

    async def mark_private_readed(
        self, friend_id: int, message_id: Optional[int] = None
    ) -> bool:
        """上报私聊已读"""
        try:
            params = {"friendId": friend_id}
            if message_id is not None:
                params["messageId"] = message_id
            result = await self.api.request("PUT", "/api/message/private/readed", params=params)
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"上报私聊已读失败: {exc}")
            return False

    async def mark_group_readed(
        self, group_id: int, message_id: Optional[int] = None
    ) -> bool:
        """上报群聊已读"""
        try:
            params = {"groupId": group_id}
            if message_id is not None:
                params["messageId"] = message_id
            result = await self.api.request("PUT", "/api/message/group/readed", params=params)
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"上报群聊已读失败: {exc}")
            return False

    async def get_group_readed_users(
        self, group_id: int, message_id: int
    ) -> List[int]:
        """获取群消息已读用户列表"""
        try:
            result = await self.api.request(
                "GET",
                "/api/message/group/findReadedUsers",
                params={"groupId": group_id, "messageId": message_id},
            )
            data = result.get("data") or []
            if isinstance(data, list):
                return data
            return []
        except Exception as exc:
            logger.error(f"获取群已读用户失败: {exc}")
            return []

    async def get_max_private_readed_id(self, friend_id: int) -> int:
        """获取私聊最大已读 id"""
        try:
            result = await self.api.request(
                "GET",
                "/api/message/private/maxReadedId",
                params={"friendId": friend_id},
            )
            return int(result.get("data") or 0)
        except Exception as exc:
            logger.error(f"获取私聊已读 id 失败: {exc}")
            return 0

    async def upload_file(self, file_path: str) -> Optional[str]:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        file_size = os.path.getsize(file_path)
        if file_size > 100 * 1024 * 1024:
            raise UploadException("文件大小超过限制(100MB)")

        filename = os.path.basename(file_path)
        content_type, _ = mimetypes.guess_type(filename)
        if not content_type:
            content_type = "application/octet-stream"

        headers = self.api._get_headers()
        headers.pop("Content-Type", None)

        timeout = aiohttp.ClientTimeout(total=max(60, file_size / (1024 * 1024) * 10))
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=False), timeout=timeout
        ) as session:
            with open(file_path, "rb") as f:
                data = aiohttp.FormData()
                data.add_field("file", f, filename=filename, content_type=content_type)
                async with session.post(
                    f"https://www.boxim.online/api/file/upload", headers=headers, data=data
                ) as response:
                    result = await response.json()
                    if result.get("code") == 200:
                        return result.get("data")
                    raise UploadException(f"上传失败: {result.get('message')}")

    async def send_private_file(self, user_id: int, file_path: str) -> Optional[int]:
        url = await self.upload_file(file_path)
        if not url:
            return None
        content = json.dumps(
            {"name": os.path.basename(file_path), "size": os.path.getsize(file_path), "url": url}
        )
        return await self.send_private_message(user_id, content, MessageType.FILE)

    async def send_group_file(self, group_id: int, file_path: str) -> Optional[int]:
        url = await self.upload_file(file_path)
        if not url:
            return None
        content = json.dumps(
            {"name": os.path.basename(file_path), "size": os.path.getsize(file_path), "url": url}
        )
        return await self.send_group_message(group_id, content, MessageType.FILE)

    async def connect_websocket(self) -> bool:
        if not self.is_logged_in:
            logger.error("未登录，无法连接 WebSocket")
            return False
        self.ws = WebSocketClient(self.access_token)
        # 重连后恢复之前注册的消息处理器
        if self._private_message_handler:
            self.ws.on_private_message(self._private_message_handler)
        if self._group_message_handler:
            self.ws.on_group_message(self._group_message_handler)
        return await self.ws.connect()

    async def disconnect_websocket(self):
        if self.ws:
            await self.ws.disconnect()

    def on_private_message(self, func):
        self._private_message_handler = func
        if self.ws:
            self.ws.on_private_message(func)

    def on_group_message(self, func):
        self._group_message_handler = func
        if self.ws:
            self.ws.on_group_message(func)

    async def delete_friend(self, friend_id: int) -> bool:
        """删除好友"""
        try:
            result = await self.api.request("DELETE", f"/api/friend/{friend_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"删除好友失败: {exc}")
            return False

    async def update_friend_remark(self, friend_id: int, remark: str) -> bool:
        """修改好友备注"""
        try:
            result = await self.api.request(
                "PUT", "/api/friend/update/remark",
                json={"friendId": friend_id, "remark": remark}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"修改好友备注失败: {exc}")
            return False

    async def set_friend_top(self, friend_id: int, is_top: bool) -> bool:
        """设置好友会话置顶"""
        try:
            result = await self.api.request(
                "PUT", "/api/friend/top", json={"friendId": friend_id, "isTop": is_top}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置好友置顶失败: {exc}")
            return False

    async def set_friend_dnd(self, friend_id: int, is_dnd: bool) -> bool:
        """设置好友消息免打扰"""
        try:
            result = await self.api.request(
                "PUT", "/api/friend/dnd", json={"friendId": friend_id, "isDnd": is_dnd}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置好友免打扰失败: {exc}")
            return False

    async def set_group_top(self, group_id: int, is_top: bool) -> bool:
        """设置群聊会话置顶"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/top", json={"groupId": group_id, "isTop": is_top}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置群聊置顶失败: {exc}")
            return False

    async def set_group_dnd(self, group_id: int, is_dnd: bool) -> bool:
        """设置群聊消息免打扰"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/dnd", json={"groupId": group_id, "isDnd": is_dnd}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置群聊免打扰失败: {exc}")
            return False

    async def create_group(self, name: str, description: str = "") -> bool:
        """创建群组"""
        try:
            result = await self.api.request(
                "POST",
                "/api/group/create",
                json={"name": name, "description": description},
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"创建群组失败: {exc}")
            return False

    async def get_private_history_messages(
        self, friend_id: int, max_seq_no: int = 0, min_seq_no: int = 0
    ) -> List[Message]:
        """获取私聊历史消息（带重试退避）

        API 要求 POST + JSON body：{"friendId", "maxSeqNo", "minSeqNo"}
        maxSeqNo=0 或负值表示不限制上限（拉最近的消息）
        """
        body: Dict[str, Any] = {"friendId": friend_id, "maxSeqNo": max_seq_no}
        if min_seq_no and min_seq_no > 0:
            body["minSeqNo"] = min_seq_no
        return await self._fetch_history_with_retry(
            "/api/message/private/history", body, is_group=False
        )

    async def get_group_history_messages(
        self, group_id: int, max_seq_no: int = 0, min_seq_no: int = 0
    ) -> List[Message]:
        """获取群聊历史消息（带重试退避）"""
        body: Dict[str, Any] = {"groupId": group_id, "maxSeqNo": max_seq_no}
        if min_seq_no and min_seq_no > 0:
            body["minSeqNo"] = min_seq_no
        return await self._fetch_history_with_retry(
            "/api/message/group/history", body, is_group=True
        )

    async def _fetch_history_with_retry(
        self, path: str, body: Dict, is_group: bool, max_retries: int = 2
    ) -> List[Message]:
        """带指数退避的重试封装（POST + JSON body）"""
        for attempt in range(max_retries + 1):
            try:
                result = await self.api.request("POST", path, json=body)
                return [Message(m, is_group=is_group) for m in result.get("data", [])]
            except Exception as exc:
                err_text = str(exc)
                if "系统繁忙" in err_text or "请稍后再试" in err_text:
                    delay = (attempt + 1) * 2
                else:
                    delay = (attempt + 1) * 1
                if attempt < max_retries:
                    logger.warning(f"获取历史消息失败，{delay}秒后重试: {err_text}")
                    await asyncio.sleep(delay)
                else:
                    logger.error(f"获取历史消息失败: {err_text}")
        return []

    # ==================== 用户相关 ====================

    async def update_user_info(self, user_info: Dict) -> bool:
        """修改用户信息"""
        try:
            result = await self.api.request("PUT", "/api/user/update", json=user_info)
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"修改用户信息失败: {exc}")
            return False

    async def set_locale(self, locale: str) -> bool:
        """设置国际化语言"""
        try:
            result = await self.api.request("PUT", "/api/user/setLocale", params={"locale": locale})
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置语言失败: {exc}")
            return False

    async def set_manual_approve(self, manual_approve: bool) -> bool:
        """开启/关闭好友验证"""
        try:
            result = await self.api.request(
                "PUT", "/api/user/manualApprove", params={"manualApprove": bool(manual_approve)}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置好友验证失败: {exc}")
            return False

    async def bind_phone(self, phone: str, code: str) -> bool:
        """绑定手机"""
        try:
            result = await self.api.request(
                "PUT", "/api/user/bindPhone", json={"phone": phone, "code": code}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"绑定手机失败: {exc}")
            return False

    async def bind_email(self, email: str, code: str) -> bool:
        """绑定邮箱"""
        try:
            result = await self.api.request(
                "PUT", "/api/user/bindEmail", json={"email": email, "code": code}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"绑定邮箱失败: {exc}")
            return False

    async def set_audio_tip(self, audio_tip: bool) -> bool:
        """开启/关闭新消息语音提醒"""
        try:
            result = await self.api.request(
                "PUT", "/api/user/audioTip", params={"audioTip": bool(audio_tip)}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置语音提醒失败: {exc}")
            return False

    async def report_cid(self, cid: str) -> bool:
        """上报用户 cid"""
        try:
            result = await self.api.request("POST", "/api/user/reportCid", json={"cid": cid})
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"上报 cid 失败: {exc}")
            return False

    async def remove_cid(self) -> bool:
        """清理用户 cid"""
        try:
            result = await self.api.request("DELETE", "/api/user/removeCid")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"清理 cid 失败: {exc}")
            return False

    async def search_user(self, keyword: str) -> List[UserInfo]:
        """查找用户"""
        try:
            result = await self.api.request("GET", "/api/user/search", params={"keyword": keyword})
            return [UserInfo.from_dict(u) for u in result.get("data", [])]
        except Exception as exc:
            logger.error(f"搜索用户失败: {exc}")
            return []

    async def find_user(self, user_id: int) -> Optional[UserInfo]:
        """根据 ID 查找用户"""
        try:
            result = await self.api.request("GET", f"/api/user/find/{user_id}")
            return UserInfo.from_dict(result.get("data", {}))
        except Exception as exc:
            logger.error(f"查找用户失败: {exc}")
            return None

    # ==================== 密码/token ====================

    async def reset_password(self, user_name: str, password: str, code: str) -> bool:
        """重置密码"""
        try:
            result = await self.api.request(
                "PUT", "/api/resetPwd",
                json={"userName": user_name, "password": password, "code": code}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"重置密码失败: {exc}")
            return False

    async def modify_password(self, old_password: str, new_password: str) -> bool:
        """修改密码"""
        try:
            result = await self.api.request(
                "PUT", "/api/modifyPwd",
                json={"oldPassword": old_password, "newPassword": new_password}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"修改密码失败: {exc}")
            return False

    async def refresh_token(self) -> bool:
        """用 refreshToken 换取新的 token"""
        try:
            if not self.refresh_token:
                return False
            # 接口要求 refreshToken 放在 header
            result = await self.api.request(
                "PUT", "/api/refreshToken",
                headers={"refreshToken": self.refresh_token}
            )
            data = result.get("data", {})
            self.access_token = data.get("accessToken")
            self.refresh_token = data.get("refreshToken")
            self.access_token_expires = time.time() + data.get("accessTokenExpiresIn", 0)
            self.refresh_token_expires = time.time() + data.get("refreshTokenExpiresIn", 0)
            self.api.set_access_token(self.access_token)
            return True
        except Exception as exc:
            logger.error(f"刷新 token 失败: {exc}")
            return False

    async def unregister(self) -> bool:
        """注销用户"""
        try:
            result = await self.api.request("DELETE", "/api/unregister")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"注销用户失败: {exc}")
            return False

    # ==================== 好友审核 ====================

    async def apply_friend(self, friend_id: int, apply_reason: str = "") -> bool:
        """添加好友申请"""
        try:
            result = await self.api.request(
                "POST", "/api/friend/request/apply",
                json={"friendId": friend_id, "applyReason": apply_reason}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"申请好友失败: {exc}")
            return False

    async def approve_friend_request(self, request_id: int) -> bool:
        """同意好友申请"""
        try:
            result = await self.api.request(
                "POST", "/api/friend/request/approve", json={"id": request_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"同意好友申请失败: {exc}")
            return False

    async def reject_friend_request(self, request_id: int) -> bool:
        """拒绝好友申请"""
        try:
            result = await self.api.request(
                "POST", "/api/friend/request/reject", json={"id": request_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"拒绝好友申请失败: {exc}")
            return False

    async def recall_friend_request(self, request_id: int) -> bool:
        """撤回好友申请"""
        try:
            result = await self.api.request(
                "POST", "/api/friend/request/recall", json={"id": request_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"撤回好友申请失败: {exc}")
            return False

    async def get_friend_requests(self) -> List[FriendRequest]:
        """获取好友申请列表"""
        try:
            result = await self.api.request("GET", "/api/friend/request/list")
            return [FriendRequest.from_dict(r) for r in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取好友申请列表失败: {exc}")
            return []

    # ==================== 好友 ====================

    async def find_friend(self, friend_id: int) -> Optional[FriendInfo]:
        """查找好友信息"""
        try:
            result = await self.api.request("GET", f"/api/friend/find/{friend_id}")
            return FriendInfo.from_dict(result.get("data", {}))
        except Exception as exc:
            logger.error(f"查找好友失败: {exc}")
            return None

    async def get_friend_online_status(self, friend_id: int) -> Optional[bool]:
        """判断好友在线情况"""
        try:
            result = await self.api.request("GET", "/api/friend/online", params={"friendId": friend_id})
            return bool(result.get("data"))
        except Exception as exc:
            logger.error(f"获取好友在线状态失败: {exc}")
            return None

    # ==================== 黑名单 ====================

    async def add_blacklist(self, user_id: int) -> bool:
        """加入黑名单"""
        try:
            result = await self.api.request("POST", "/api/blacklist/add", json={"userId": user_id})
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"加入黑名单失败: {exc}")
            return False

    async def remove_blacklist(self, user_id: int) -> bool:
        """移除黑名单"""
        try:
            result = await self.api.request(
                "DELETE", "/api/blacklist/remove", params={"userId": user_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"移除黑名单失败: {exc}")
            return False

    async def get_blacklist(self, page: int = 1, size: int = 20) -> List[BlacklistItem]:
        """分页查询黑名单列表"""
        try:
            result = await self.api.request(
                "GET", "/api/blacklist/page", params={"page": page, "size": size}
            )
            data = result.get("data", {})
            items = data if isinstance(data, list) else data.get("records", [])
            return [BlacklistItem.from_dict(r) for r in items]
        except Exception as exc:
            logger.error(f"获取黑名单失败: {exc}")
            return []

    # ==================== 系统消息 ====================

    async def get_system_messages(self, page: int = 1, size: int = 20) -> List[Message]:
        """获取系统消息内容列表"""
        try:
            result = await self.api.request(
                "GET", "/api/message/system/content", params={"page": page, "size": size}
            )
            return [Message(m, is_group=False) for m in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取系统消息失败: {exc}")
            return []

    async def mark_system_message_readed(self, msg_id: Optional[int] = None) -> bool:
        """将系统消息状态置为已读"""
        try:
            params = {}
            if msg_id is not None:
                params["messageId"] = msg_id
            result = await self.api.request("PUT", "/api/message/system/readed", params=params)
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"标记系统消息已读失败: {exc}")
            return False

    async def load_offline_system_messages(self) -> List[Message]:
        """拉取离线系统消息"""
        try:
            result = await self.api.request("GET", "/api/message/system/loadOfflineMessage")
            return [Message(m, is_group=False) for m in result.get("data", [])]
        except Exception as exc:
            logger.error(f"拉取离线系统消息失败: {exc}")
            return []

    async def delete_system_chat(self) -> bool:
        """删除系统消息会话"""
        try:
            result = await self.api.request("DELETE", "/api/message/system/deleteChat")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"删除系统消息会话失败: {exc}")
            return False

    # ==================== 离线消息 ====================

    async def load_offline_private_messages(self, min_id: int = 0) -> List[Message]:
        """拉取私聊离线消息（全局，按最小消息ID）"""
        try:
            result = await self.api.request(
                "GET", "/api/message/private/loadOfflineMessage",
                params={"minId": min_id}
            )
            return [Message(m, is_group=False) for m in result.get("data", [])]
        except Exception as exc:
            logger.error(f"拉取私聊离线消息失败: {exc}")
            return []

    async def load_offline_group_messages(self, min_id: int = 0) -> List[Message]:
        """拉取群聊离线消息（全局，按最小消息ID）"""
        try:
            result = await self.api.request(
                "GET", "/api/message/group/loadOfflineMessage",
                params={"minId": min_id}
            )
            return [Message(m, is_group=True) for m in result.get("data", [])]
        except Exception as exc:
            logger.error(f"拉取群聊离线消息失败: {exc}")
            return []

    # ==================== 私聊/群聊会话删除 ====================

    async def delete_private_chat(self, friend_id: int) -> bool:
        """删除私聊会话"""
        try:
            result = await self.api.request(
                "DELETE", "/api/message/private/deleteChat",
                params={"friendId": friend_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"删除私聊会话失败: {exc}")
            return False

    async def delete_group_chat(self, group_id: int) -> bool:
        """删除群聊会话"""
        try:
            result = await self.api.request(
                "DELETE", "/api/message/group/deleteChat",
                params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"删除群聊会话失败: {exc}")
            return False

    # ==================== 群管理 ====================

    async def find_group(self, group_id: int) -> Optional[GroupInfo]:
        """查询群聊信息"""
        try:
            result = await self.api.request("GET", f"/api/group/find/{group_id}")
            return GroupInfo.from_dict(result.get("data", {}))
        except Exception as exc:
            logger.error(f"查找群聊失败: {exc}")
            return None

    async def modify_group_info(self, group_id: int, updates: Dict) -> bool:
        """修改群聊信息"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/modify",
                json={"id": group_id, **updates}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"修改群聊信息失败: {exc}")
            return False

    async def set_group_muted(self, group_id: int, is_all_muted: bool) -> bool:
        """开启/关闭全员禁言"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/muted",
                json={"id": group_id, "isMuted": is_all_muted}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置群禁言失败: {exc}")
            return False

    async def set_member_muted(self, group_id: int, user_id: int, is_muted: bool) -> bool:
        """对群成员开启/关闭禁言"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/members/muted",
                json={"groupId": group_id, "userIds": [user_id], "isMuted": is_muted}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置成员禁言失败: {exc}")
            return False

    async def set_group_allow_share_card(self, group_id: int, allow: bool) -> bool:
        """设置是否允许普通成员分享名片"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/allowShareCard",
                json={"groupId": group_id, "isAllowShareCard": allow}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置群名片分享失败: {exc}")
            return False

    async def set_group_allow_invite(self, group_id: int, allow: bool) -> bool:
        """设置是否允许普通成员邀请好友"""
        try:
            result = await self.api.request(
                "PUT", "/api/group/allowInvite",
                json={"groupId": group_id, "isAllowInvite": allow}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置群邀请权限失败: {exc}")
            return False

    async def create_group_with_members(self, name: str, member_ids: List[int], description: str = "") -> Optional[int]:
        """选择好友创建群聊"""
        try:
            result = await self.api.request(
                "POST", "/api/group/new",
                json={"userIds": member_ids}
            )
            data = result.get("data", {})
            return data.get("id") if isinstance(data, dict) else data
        except Exception as exc:
            logger.error(f"创建群聊失败: {exc}")
            return None

    async def add_group_manager(self, group_id: int, user_id: int) -> bool:
        """新增管理员"""
        try:
            result = await self.api.request(
                "POST", "/api/group/manager/add",
                json={"groupId": group_id, "userIds": [user_id]}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"添加管理员失败: {exc}")
            return False

    async def remove_group_manager(self, group_id: int, user_id: int) -> bool:
        """移除管理员"""
        try:
            result = await self.api.request(
                "DELETE", "/api/group/manager/remove",
                json={"groupId": group_id, "userIds": [user_id]}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"移除管理员失败: {exc}")
            return False

    async def join_group(self, token: str) -> bool:
        """主动申请进入群聊（通过 token）"""
        try:
            result = await self.api.request("POST", "/api/group/join", json={"token": token})
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"申请进群失败: {exc}")
            return False

    async def invite_to_group(self, group_id: int, user_ids: List[int]) -> bool:
        """邀请好友进群"""
        try:
            result = await self.api.request(
                "POST", "/api/group/invite",
                json={"groupId": group_id, "friendIds": user_ids}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"邀请进群失败: {exc}")
            return False

    async def remove_group_member(self, group_id: int, user_id: int) -> bool:
        """将成员移出群聊"""
        try:
            result = await self.api.request(
                "DELETE", "/api/group/members/remove",
                json={"groupId": group_id, "userIds": [user_id]}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"移除群成员失败: {exc}")
            return False

    async def quit_group(self, group_id: int) -> bool:
        """退出群聊"""
        try:
            result = await self.api.request("DELETE", f"/api/group/quit/{group_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"退出群聊失败: {exc}")
            return False

    async def delete_group(self, group_id: int) -> bool:
        """解散群聊"""
        try:
            result = await self.api.request("DELETE", f"/api/group/delete/{group_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"解散群聊失败: {exc}")
            return False

    async def get_group_qrcode_token(self, group_id: int) -> Optional[str]:
        """生成二维码 token"""
        try:
            result = await self.api.request("GET", f"/api/group/qrcode/token/{group_id}")
            return result.get("data")
        except Exception as exc:
            logger.error(f"获取群二维码 token 失败: {exc}")
            return None

    async def get_group_card_token(self, group_id: int) -> Optional[str]:
        """生成名片分享 token"""
        try:
            result = await self.api.request("GET", f"/api/group/card/token/{group_id}")
            return result.get("data")
        except Exception as exc:
            logger.error(f"获取群名片 token 失败: {exc}")
            return None

    async def get_group_online_members(self, group_id: int) -> List[int]:
        """查询在线群聊成员 id"""
        try:
            result = await self.api.request("GET", f"/api/group/members/online/{group_id}")
            data = result.get("data", [])
            return [int(m) for m in data] if isinstance(data, list) else []
        except Exception as exc:
            logger.error(f"获取在线群成员失败: {exc}")
            return []

    async def set_group_top_message(self, group_id: int, content: str, msg_type: int = 0) -> bool:
        """新增群置顶消息"""
        try:
            result = await self.api.request(
                "POST", f"/api/group/setTopMessage/{group_id}",
                json={"content": content, "type": msg_type}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"设置群置顶消息失败: {exc}")
            return False

    async def remove_group_top_message(self, group_id: int) -> bool:
        """移除群置顶消息"""
        try:
            result = await self.api.request("DELETE", f"/api/group/removeTopMessage/{group_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"移除群置顶消息失败: {exc}")
            return False

    async def hide_group_top_message(self, group_id: int) -> bool:
        """隐藏群置顶消息"""
        try:
            result = await self.api.request("DELETE", f"/api/group/hideTopMessage/{group_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"隐藏群置顶消息失败: {exc}")
            return False

    # ==================== 收藏 ====================

    async def add_favorite(self, message_id: int) -> bool:
        """收藏一条消息"""
        try:
            result = await self.api.request(
                "POST", "/api/favorite/add", json={"messageId": message_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"收藏消息失败: {exc}")
            return False

    async def get_favorites(self, page: int = 1, size: int = 20) -> List[Favorite]:
        """查询收藏列表"""
        try:
            result = await self.api.request(
                "GET", "/api/favorite/list", params={"page": page, "size": size}
            )
            data = result.get("data", {})
            items = data if isinstance(data, list) else data.get("records", [])
            return [Favorite.from_dict(r) for r in items]
        except Exception as exc:
            logger.error(f"获取收藏列表失败: {exc}")
            return []

    async def delete_favorite(self, favorite_id: int) -> bool:
        """取消收藏"""
        try:
            result = await self.api.request("DELETE", f"/api/favorite/delete/{favorite_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"取消收藏失败: {exc}")
            return False

    # ==================== 投诉 ====================

    async def initiate_complaint(self, target_id: int, target_type: int, reason: str) -> bool:
        """发起投诉"""
        try:
            result = await self.api.request(
                "POST", "/api/complaint/initiate",
                json={"targetId": target_id, "targetType": target_type, "reason": reason}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"发起投诉失败: {exc}")
            return False

    async def get_complaints(self, page: int = 1, size: int = 20) -> List[Dict]:
        """分页查询投诉列表"""
        try:
            result = await self.api.request(
                "GET", "/api/complaint/page", params={"page": page, "size": size}
            )
            data = result.get("data", {})
            return data if isinstance(data, list) else data.get("records", [])
        except Exception as exc:
            logger.error(f"获取投诉列表失败: {exc}")
            return []

    async def get_complaint_info(self, complaint_id: int) -> Optional[Dict]:
        """查询投诉详细信息"""
        try:
            result = await self.api.request(
                "GET", "/api/complaint/info", params={"id": complaint_id}
            )
            return result.get("data")
        except Exception as exc:
            logger.error(f"获取投诉详情失败: {exc}")
            return None

    # ==================== 文件上传细分 ====================

    async def upload_image(self, file_path: str) -> Optional[Dict]:
        """上传图片，返回原图和缩略图 url"""
        return await self._upload_file_with_field(file_path, "https://www.boxim.online/api/image/upload")

    async def upload_video(self, file_path: str) -> Optional[Dict]:
        """上传视频，返回视频和封面 url"""
        return await self._upload_file_with_field(file_path, "https://www.boxim.online/api/video/upload")

    async def _upload_file_with_field(self, file_path: str, url: str, field_name: str = "file") -> Optional[Any]:
        """通用文件上传"""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        file_size = os.path.getsize(file_path)
        filename = os.path.basename(file_path)
        content_type, _ = mimetypes.guess_type(filename)
        if not content_type:
            content_type = "application/octet-stream"

        headers = self.api._get_headers()
        headers.pop("Content-Type", None)

        timeout = aiohttp.ClientTimeout(total=max(60, file_size / (1024 * 1024) * 10))
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=False), timeout=timeout
        ) as session:
            with open(file_path, "rb") as f:
                data = aiohttp.FormData()
                data.add_field(field_name, f, filename=filename, content_type=content_type)
                async with session.post(url, headers=headers, data=data) as response:
                    result = await response.json()
                    if result.get("code") == 200:
                        return result.get("data")
                    raise UploadException(f"上传失败: {result.get('message')}")

    # ==================== 扫码登录 ====================

    async def generate_qr_code(self) -> Optional[str]:
        """生成扫码登录二维码"""
        try:
            result = await self.api.request("POST", "/api/qrLogin/generate")
            return result.get("data")
        except Exception as exc:
            logger.error(f"生成二维码失败: {exc}")
            return None

    async def get_qr_login_status(self, qr_code: str) -> Optional[Dict]:
        """查询扫码登录状态"""
        try:
            result = await self.api.request("GET", f"/api/qrLogin/status/{qr_code}")
            return result.get("data", {})
        except Exception as exc:
            logger.error(f"查询二维码状态失败: {exc}")
            return None

    async def scan_qr_code(self, qr_code: str) -> bool:
        """移动端扫描二维码（PC 端调用确认）"""
        try:
            result = await self.api.request("POST", "/api/qrLogin/scan", json={"qrCode": qr_code})
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"扫码失败: {exc}")
            return False

    async def confirm_qr_login(self, qr_code: str) -> bool:
        """确认扫码登录"""
        try:
            result = await self.api.request("POST", "/api/qrLogin/confirm", json={"qrCode": qr_code})
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"确认扫码登录失败: {exc}")
            return False

    async def cancel_qr_login(self, qr_code: str) -> bool:
        """取消扫码登录"""
        try:
            result = await self.api.request("DELETE", f"/api/qrLogin/cancel/{qr_code}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"取消扫码登录失败: {exc}")
            return False

    # ==================== 系统配置 ====================

    async def get_system_config(self) -> Optional[Dict]:
        """加载系统配置"""
        try:
            result = await self.api.request("GET", "/api/system/config")
            return result.get("data", {})
        except Exception as exc:
            logger.error(f"获取系统配置失败: {exc}")
            return None

    async def check_version(self, version: str, terminal: Terminal = Terminal.PC) -> Optional[Dict]:
        """检查应用版本"""
        try:
            result = await self.api.request(
                "GET", "/api/system/checkVersion",
                params={"version": version, "terminal": terminal.value}
            )
            return result.get("data", {})
        except Exception as exc:
            logger.error(f"检查版本失败: {exc}")
            return None

    # ==================== 表情包 ====================

    async def get_sticker_albums(self) -> List[StickerAlbum]:
        """获取所有表情包专辑"""
        try:
            result = await self.api.request("GET", "/api/sticker/albums")
            return [StickerAlbum.from_dict(a) for a in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取表情包专辑失败: {exc}")
            return []

    async def get_stickers_by_album(self, album_id: int) -> List[Sticker]:
        """查询单个专辑下的所有表情包"""
        try:
            result = await self.api.request("GET", f"/api/sticker/stickers/{album_id}")
            return [Sticker.from_dict(s) for s in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取专辑表情失败: {exc}")
            return []

    async def search_stickers(self, keyword: str) -> List[Sticker]:
        """搜索表情包"""
        try:
            result = await self.api.request(
                "GET", "/api/sticker/stickers/search", params={"keyword": keyword}
            )
            return [Sticker.from_dict(s) for s in result.get("data", [])]
        except Exception as exc:
            logger.error(f"搜索表情失败: {exc}")
            return []

    async def get_custom_stickers(self) -> List[StickerCustom]:
        """查询用户自定义表情列表"""
        try:
            result = await self.api.request("GET", "/api/sticker/custom/list")
            return [StickerCustom.from_dict(s) for s in result.get("data", [])]
        except Exception as exc:
            logger.error(f"获取自定义表情失败: {exc}")
            return []

    async def add_custom_sticker(self, sticker: Sticker) -> bool:
        """添加用户自定义表情"""
        try:
            result = await self.api.request(
                "POST", "/api/sticker/custom/add",
                json={
                    "id": sticker.id,
                    "albumId": sticker.albumId,
                    "name": sticker.name,
                    "imageUrl": sticker.imageUrl,
                    "thumbUrl": sticker.thumbUrl,
                    "width": sticker.width,
                    "height": sticker.height,
                }
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"添加自定义表情失败: {exc}")
            return False

    async def top_custom_sticker(self, sticker_id: int) -> bool:
        """置顶用户自定义表情"""
        try:
            result = await self.api.request("PUT", f"/api/sticker/custom/top/{sticker_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"置顶自定义表情失败: {exc}")
            return False

    async def delete_custom_sticker(self, sticker_id: int) -> bool:
        """删除用户自定义表情"""
        try:
            result = await self.api.request("DELETE", f"/api/sticker/custom/delete/{sticker_id}")
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"删除自定义表情失败: {exc}")
            return False

    # ==================== 验证码 ====================

    async def send_sms_code(self, phone: str, captcha_verification: str) -> bool:
        """发送短信验证码"""
        try:
            result = await self.api.request(
                "POST", "/api/captcha/sms/code",
                json={"phone": phone, "captchaVerification": captcha_verification}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"发送短信验证码失败: {exc}")
            return False

    async def send_mail_code(self, email: str, captcha_verification: str) -> bool:
        """发送邮箱验证码"""
        try:
            result = await self.api.request(
                "POST", "/api/captcha/mail/code",
                json={"email": email, "captchaVerification": captcha_verification}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"发送邮箱验证码失败: {exc}")
            return False

    async def get_slider_captcha(self, captcha_id: str = "", project_code: str = "") -> Optional[Dict]:
        """获取滑块验证码"""
        try:
            body = {}
            if captcha_id:
                body["captchaId"] = captcha_id
            if project_code:
                body["projectCode"] = project_code
            result = await self.api.request("POST", "/api/captcha/slider/get", json=body)
            data = result.get("data", {})
            return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.error(f"获取滑块验证码失败: {exc}")
            return None

    async def check_slider_captcha(self, captcha_vo: Dict) -> Optional[Dict]:
        """校验滑块验证码"""
        try:
            result = await self.api.request("POST", "/api/captcha/slider/check", json=captcha_vo)
            data = result.get("data", {})
            return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.error(f"校验滑块验证码失败: {exc}")
            return None

    # ==================== 实名认证 ====================

    async def submit_realname_auth(self, real_name: str, id_card_number: str,
                                   id_card_front: str, id_card_back: str) -> bool:
        """发起实名认证"""
        try:
            result = await self.api.request(
                "POST", "/api/realname/auth/submit",
                json={
                    "realName": real_name,
                    "idCardNumber": id_card_number,
                    "idCardFront": id_card_front,
                    "idCardBack": id_card_back,
                }
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"提交实名认证失败: {exc}")
            return False

    async def get_realname_auth_info(self) -> Optional[Dict]:
        """查询认证信息"""
        try:
            result = await self.api.request("GET", "/api/realname/auth/info")
            return result.get("data")
        except Exception as exc:
            logger.error(f"获取实名认证信息失败: {exc}")
            return None

    # ==================== WebRTC 单人通话 ====================

    async def webrtc_private_setup(self, uid: int, mode: str = "video", offer: str = "") -> bool:
        """发起单人通话（语音/视频），可选携带 offer SDP"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/setup",
                params={"uid": uid, "mode": mode},
                json=offer if offer else None,
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"发起单人通话失败: {exc}")
            return False

    async def webrtc_private_accept(self, uid: int, answer: str = "") -> bool:
        """接受单人通话，可选携带 answer SDP"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/accept",
                params={"uid": uid},
                json=answer if answer else None,
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"接受单人通话失败: {exc}")
            return False

    async def webrtc_private_reject(self, uid: int) -> bool:
        """拒绝单人通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/reject", params={"uid": uid}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"拒绝单人通话失败: {exc}")
            return False

    async def webrtc_private_cancel(self, uid: int) -> bool:
        """取消单人通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/cancel", params={"uid": uid}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"取消单人通话失败: {exc}")
            return False

    async def webrtc_private_handup(self, uid: int) -> bool:
        """挂断单人通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/handup", params={"uid": uid}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"挂断单人通话失败: {exc}")
            return False

    async def webrtc_private_failed(self, uid: int, reason: str) -> bool:
        """单人通话呼叫失败"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/failed",
                params={"uid": uid, "reason": reason}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"上报单人通话失败失败: {exc}")
            return False

    async def webrtc_private_heartbeat(self, uid: int) -> bool:
        """单人通话心跳"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/heartbeat", params={"uid": uid}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"单人通话心跳失败: {exc}")
            return False

    async def webrtc_private_offer(self, uid: int, offer: str) -> bool:
        """推送单人通话 offer"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/offer",
                params={"uid": uid}, json=offer
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"推送 offer 失败: {exc}")
            return False

    async def webrtc_private_answer(self, uid: int, answer: str) -> bool:
        """推送单人通话 answer"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/answer",
                params={"uid": uid}, json=answer
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"推送 answer 失败: {exc}")
            return False

    async def webrtc_private_candidate(self, uid: int, candidate: str) -> bool:
        """同步单人通话 candidate"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/candidate",
                params={"uid": uid}, json=candidate
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"推送 candidate 失败: {exc}")
            return False

    async def webrtc_private_device(self, uid: int, is_camera: bool,
                                    is_microphone: bool, is_share_screen: bool = False) -> bool:
        """单人通话设备状态同步"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/private/device",
                json={
                    "uid": uid,
                    "isCamera": is_camera,
                    "isMicroPhone": is_microphone,
                    "isShareScreen": is_share_screen,
                }
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"同步设备状态失败: {exc}")
            return False

    async def get_webrtc_private_info(self, uid: int) -> Optional[Dict]:
        """获取单人通话信息"""
        try:
            result = await self.api.request(
                "GET", "/api/webrtc/private/info", params={"uid": uid}
            )
            return result.get("data")
        except Exception as exc:
            logger.error(f"获取单人通话信息失败: {exc}")
            return None

    # ==================== WebRTC 多人通话 ====================

    async def webrtc_group_setup(self, group_id: int, user_infos: List[Dict]) -> bool:
        """发起群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/setup",
                json={"groupId": group_id, "userInfos": user_infos}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"发起群通话失败: {exc}")
            return False

    async def webrtc_group_invite(self, group_id: int, user_infos: List[Dict]) -> bool:
        """邀请用户进入群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/invite",
                json={"groupId": group_id, "userInfos": user_infos}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"邀请群通话失败: {exc}")
            return False

    async def webrtc_group_join(self, group_id: int) -> bool:
        """进入群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/join", params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"进入群通话失败: {exc}")
            return False

    async def webrtc_group_quit(self, group_id: int) -> bool:
        """离开群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/quit", params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"离开群通话失败: {exc}")
            return False

    async def webrtc_group_accept(self, group_id: int) -> bool:
        """接受群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/accept", params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"接受群通话失败: {exc}")
            return False

    async def webrtc_group_reject(self, group_id: int) -> bool:
        """拒绝群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/reject", params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"拒绝群通话失败: {exc}")
            return False

    async def webrtc_group_cancel(self, group_id: int) -> bool:
        """取消群视频通话"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/cancel", params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"取消群通话失败: {exc}")
            return False

    async def webrtc_group_failed(self, group_id: int, reason: str = "") -> bool:
        """群通话失败"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/failed",
                params={"groupId": group_id, "reason": reason}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"上报群通话失败失败: {exc}")
            return False

    async def webrtc_group_heartbeat(self, group_id: int) -> bool:
        """群通话心跳"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/heartbeat", params={"groupId": group_id}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"群通话心跳失败: {exc}")
            return False

    async def webrtc_group_offer(self, group_id: int, user_id: int, offer: str) -> bool:
        """回复群通话用户连接请求（offer）"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/offer",
                json={"groupId": group_id, "userId": user_id, "offer": offer}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"推送群 offer 失败: {exc}")
            return False

    async def webrtc_group_answer(self, group_id: int, user_id: int, answer: str) -> bool:
        """回复群通话用户连接请求（answer）"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/answer",
                json={"groupId": group_id, "userId": user_id, "answer": answer}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"推送群 answer 失败: {exc}")
            return False

    async def webrtc_group_candidate(self, group_id: int, user_id: int, candidate: str) -> bool:
        """同步群通话 candidate"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/candidate",
                json={"groupId": group_id, "userId": user_id, "candidate": candidate}
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"推送群 candidate 失败: {exc}")
            return False

    async def webrtc_group_device(self, group_id: int, is_camera: bool,
                                  is_microphone: bool, is_share_screen: bool = False) -> bool:
        """群通话设备状态同步"""
        try:
            result = await self.api.request(
                "POST", "/api/webrtc/group/device",
                json={
                    "groupId": group_id,
                    "isCamera": is_camera,
                    "isMicroPhone": is_microphone,
                    "isShareScreen": is_share_screen,
                }
            )
            return result.get("code") == 200
        except Exception as exc:
            logger.error(f"同步群设备状态失败: {exc}")
            return False

    async def get_webrtc_group_info(self, group_id: int) -> Optional[Dict]:
        """获取群通话信息"""
        try:
            result = await self.api.request(
                "GET", "/api/webrtc/group/info", params={"groupId": group_id}
            )
            return result.get("data")
        except Exception as exc:
            logger.error(f"获取群通话信息失败: {exc}")
            return None
