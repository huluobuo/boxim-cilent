#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 系统通知模块"""

import logging
import platform
from typing import Optional

logger = logging.getLogger(__name__)


class Notifier:
    """系统通知管理器"""

    def __init__(self):
        self.system = platform.system()
        self._notifier = None
        self._setup_notifier()

    def _setup_notifier(self):
        """设置通知器"""
        try:
            if self.system == "Windows":
                self._setup_windows()
            elif self.system == "Darwin":
                self._setup_macos()
            else:
                self._setup_linux()
        except Exception as exc:
            logger.error(f"设置通知器失败: {exc}")

    def _setup_windows(self):
        """设置Windows通知"""
        try:
            from win10toast import ToastNotifier
            self._notifier = ToastNotifier()
            logger.info("Windows通知器初始化成功")
        except ImportError:
            logger.warning("win10toast未安装，使用备用通知方案")
            self._notifier = None

    def _setup_macos(self):
        """设置macOS通知"""
        try:
            import pync
            self._notifier = pync
            logger.info("macOS通知器初始化成功")
        except ImportError:
            logger.warning("pync未安装，使用备用通知方案")
            self._notifier = None

    def _setup_linux(self):
        """设置Linux通知"""
        try:
            from plyer import notification
            self._notifier = notification
            logger.info("Linux通知器初始化成功")
        except ImportError:
            logger.warning("plyer未安装，使用备用通知方案")
            self._notifier = None

    def notify(self, title: str, message: str, icon: Optional[str] = None):
        """发送通知"""
        try:
            if self.system == "Windows":
                self._notify_windows(title, message, icon)
            elif self.system == "Darwin":
                self._notify_macos(title, message, icon)
            else:
                self._notify_linux(title, message, icon)
        except Exception as exc:
            logger.error(f"发送通知失败: {exc}")

    def _notify_windows(self, title: str, message: str, icon: Optional[str] = None):
        """Windows通知"""
        if self._notifier:
            self._notifier.show_toast(title, message, duration=5, threaded=True)
        else:
            logger.info(f"[通知] {title}: {message}")

    def _notify_macos(self, title: str, message: str, icon: Optional[str] = None):
        """macOS通知"""
        if self._notifier:
            self._notifier.notify(message, title=title)
        else:
            logger.info(f"[通知] {title}: {message}")

    def _notify_linux(self, title: str, message: str, icon: Optional[str] = None):
        """Linux通知"""
        if self._notifier:
            self._notifier.notify(title=title, message=message, app_name="盒子IM")
        else:
            logger.info(f"[通知] {title}: {message}")

    def notify_message(self, sender: str, content: str, is_group: bool = False):
        """通知新消息"""
        title = f"{'群聊' if is_group else '私聊'} - {sender}"
        # 截断过长的内容
        if len(content) > 100:
            content = content[:100] + "..."
        self.notify(title, content)

    def notify_system(self, message: str):
        """通知系统消息"""
        self.notify("系统消息", message)
