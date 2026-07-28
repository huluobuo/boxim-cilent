#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM WebSocket 客户端"""

import asyncio
import json
import logging
import time
from typing import Dict, Optional, Callable, List
from collections import defaultdict

import websockets

from .config import Config, ssl_context
from .enums import WSCommand, MessageType
from .models import Message

logger = logging.getLogger(__name__)


class WebSocketClient:
    """WebSocket 客户端"""

    def __init__(self, access_token: str):
        self.access_token = access_token
        self.ws_connection: Optional[websockets.WebSocketClientProtocol] = None
        self.ws_task: Optional[asyncio.Task] = None
        self.ws_reconnect_count: int = 0
        self.ws_running: bool = False
        self.auto_reconnect = True

        self.message_handlers: Dict[str, List[Callable]] = defaultdict(list)

    @property
    def is_connected(self) -> bool:
        return self.ws_connection is not None and not self._is_ws_closed()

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

    async def send_heartbeat(self):
        """外部触发的心跳（UI 定时器调用）"""
        if not self.is_connected:
            return
        try:
            heartbeat_msg = json.dumps(
                {"cmd": WSCommand.HEARTBEAT.value, "data": {}}
            )
            await self.ws_connection.send(heartbeat_msg)
        except Exception as exc:
            logger.warning(f"外部心跳发送失败: {exc}")

    async def connect(self) -> bool:
        if self.ws_running:
            logger.warning("WebSocket 已在运行")
            return True
        self.ws_running = True
        self.ws_task = asyncio.create_task(self._ws_loop())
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

    async def _dispatch_message(self, message: Message, msg_type: str):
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
