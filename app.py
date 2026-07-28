#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 桌面客户端入口"""

import sys
import asyncio
import logging
import os
from PySide6.QtWidgets import QApplication, QStackedWidget
from PySide6.QtCore import QTimer, QLoggingCategory
from PySide6.QtGui import QIcon

# 抑制 Qt HTTP/2 网络层刷屏日志
os.environ["QT_LOGGING_RULES"] = "qt.network.http2=false"
QLoggingCategory.setFilterRules("qt.network.http2=false")

from core.client import ClientManager
from ui.login_page import LoginPage
from ui.main_window import MainWindow
from ui.styles import GLOBAL_QSS
from ui.async_helper import AsyncHelper

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


class BoxIMApp:
    """BoxIM 应用主类"""

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setStyleSheet(GLOBAL_QSS)
        self.app.setApplicationName("盒子IM")
        self.app.setApplicationDisplayName("盒子IM")
        self._set_app_icon()

    def _set_app_icon(self):
        """设置应用图标，Windows 任务栏图标需要 AppUserModelID"""
        icon_path = os.path.join(os.path.dirname(__file__), "logo.ico")
        if os.path.exists(icon_path):
            self.app.setWindowIcon(QIcon(icon_path))
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BoxIM.Desktop.Client")
            except Exception:
                pass

        # 创建客户端管理器
        self.client_manager = ClientManager()

        # 创建主容器
        self.stack = QStackedWidget()
        self.stack.setMinimumSize(1000, 700)
        self.stack.resize(1200, 800)

        # 创建登录页面
        self.login_page = LoginPage(self.client_manager)
        self.login_page.login_success.connect(self._on_login_success)
        self.stack.addWidget(self.login_page)

        # 主窗口（延迟创建）
        self.main_window: MainWindow = None

        # 初始化异步任务运行器
        self._async_helper = AsyncHelper.instance()

    def _on_login_success(self):
        """登录成功回调"""
        logger.info("登录成功，切换到主窗口")

        # 创建主窗口
        self.main_window = MainWindow(self.client_manager)
        self.main_window.logout_requested.connect(self._on_logout)
        self.stack.addWidget(self.main_window)

        # 切换到主窗口
        self.stack.setCurrentWidget(self.main_window)
        self.main_window.show()

    def _on_logout(self):
        """退出登录回调"""
        logger.info("退出登录，返回登录页面")

        # 销毁主窗口
        if self.main_window:
            self.stack.removeWidget(self.main_window)
            self.main_window.deleteLater()
            self.main_window = None

        # 切换回登录页面
        self.stack.setCurrentWidget(self.login_page)
        self.login_page.show()

    def run(self):
        """运行应用"""
        self.stack.show()
        try:
            return self.app.exec()
        except Exception as exc:
            logger.error(f"应用运行异常: {exc}")
            return 1
        finally:
            AsyncHelper.instance().stop()


def main():
    """主函数"""
    app = BoxIMApp()
    sys.exit(app.run())


if __name__ == "__main__":
    main()
