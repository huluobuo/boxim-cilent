#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""音视频通话弹窗（私聊使用内嵌 WebRTC 页面，群聊为信令占位 UI）"""

import json
import logging
import os
import base64
from urllib.parse import parse_qs, urlparse
from typing import Optional, Dict

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
)
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from shiboken6 import isValid
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import (
    QWebEngineUrlSchemeHandler,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEnginePermission,
)

from .styles import COLORS, FONTS, RADIUS
from .async_helper import run_async

logger = logging.getLogger(__name__)


# ==================== WebRTC 页面桥接 ====================

def _register_pybridge_scheme():
    """注册自定义 URL Scheme，用于 HTML 页面向 Python 发送信令事件"""
    scheme = QWebEngineUrlScheme(b"pybridge")
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.HostAndPort)
    scheme.setDefaultPort(0)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme)
    QWebEngineUrlScheme.registerScheme(scheme)


class _PyBridgeHandler(QWebEngineUrlSchemeHandler):
    """拦截 pybridge://call?action=xxx&payload=xxx 请求并解析"""

    message_received = Signal(str, dict)

    def requestStarted(self, job: QWebEngineUrlRequestJob):
        url = job.requestUrl().toString()
        try:
            parsed = urlparse(url)
            qs = parse_qs(parsed.query)
            action = qs.get("action", [""])[0]
            payload_b64 = qs.get("payload", [""])[0]
            payload: Dict = {}
            if payload_b64:
                decoded = base64.b64decode(payload_b64).decode("utf-8")
                payload = json.loads(decoded) if decoded else {}
            self.message_received.emit(action, payload)
        except Exception as exc:
            logger.error(f"解析 pybridge 消息失败: {exc}, url={url}")
        finally:
            job.reply(b"text/plain", b"")


# ==================== 私聊通话弹窗 ====================

class RTCPrivateDialog(QDialog):
    """私聊语音/视频通话弹窗（内嵌 WebRTC 页面）"""

    finished_call = Signal()

    _scheme_registered = False
    _bridge_handler: Optional[_PyBridgeHandler] = None
    _active_dialog: Optional["RTCPrivateDialog"] = None

    def __init__(
        self,
        client_manager,
        user_id: int,
        user_name: str,
        mode: str = "video",
        is_caller: bool = True,
        offer: Optional[Dict] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.client_manager = client_manager
        self.user_id = int(user_id)
        self.user_name = user_name or f"用户{self.user_id}"
        self.mode = mode if mode in ("video", "audio") else "video"
        self.is_caller = is_caller
        self.remote_offer = offer or {}
        self._page_ready = False
        self._pending_js: list[str] = []
        self._closed = False

        self.setWindowTitle(f"{'视频' if self.mode == 'video' else '语音'}通话 - {self.user_name}")
        self.setFixedSize(360 if self.mode == "audio" else 720, 540)
        self.setStyleSheet(f"background-color: {COLORS['bg_elevated']};")

        # 同时只保留一个活动通话弹窗
        if RTCPrivateDialog._active_dialog is not None:
            try:
                RTCPrivateDialog._active_dialog.close()
            except Exception:
                pass
        RTCPrivateDialog._active_dialog = self
        self.finished.connect(lambda: self._clear_active())

        self._register_scheme_once()
        self._setup_ui()
        self._start_heartbeat()

    @classmethod
    def _register_scheme_once(cls):
        if cls._scheme_registered:
            return
        try:
            _register_pybridge_scheme()
            cls._scheme_registered = True
        except Exception as exc:
            logger.error(f"注册 pybridge scheme 失败: {exc}")

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        profile = QWebEngineProfile.defaultProfile()
        if RTCPrivateDialog._bridge_handler is None:
            RTCPrivateDialog._bridge_handler = _PyBridgeHandler(self)
            profile.installUrlSchemeHandler(b"pybridge", RTCPrivateDialog._bridge_handler)
            RTCPrivateDialog._bridge_handler.message_received.connect(self._on_bridge_message)
            RTCPrivateDialog._bridge_slot = self._on_bridge_message
        else:
            # 切换信号连接到当前弹窗
            old_slot = getattr(RTCPrivateDialog, "_bridge_slot", None)
            if old_slot is not None:
                try:
                    RTCPrivateDialog._bridge_handler.message_received.disconnect(old_slot)
                except Exception:
                    pass
            RTCPrivateDialog._bridge_handler.message_received.connect(self._on_bridge_message)
            RTCPrivateDialog._bridge_slot = self._on_bridge_message

        page = self.view.page()
        page.featurePermissionRequested.connect(self._on_permission_requested)
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

        html_path = os.path.join(os.path.dirname(__file__), "rtc_private_call.html")
        self.view.load(QUrl.fromLocalFile(html_path))
        layout.addWidget(self.view)

    def _on_permission_requested(self, security_origin, feature):
        """自动授予摄像头/麦克风权限"""
        if feature in (
            QWebEnginePermission.PermissionType.MediaAudioCapture,
            QWebEnginePermission.PermissionType.MediaVideoCapture,
            QWebEnginePermission.PermissionType.MediaAudioVideoCapture,
        ):
            self.view.page().setFeaturePermission(
                security_origin,
                feature,
                QWebEnginePermission.PermissionState.GrantedPermission,
            )

    def _on_bridge_message(self, action: str, payload: dict):
        logger.debug(f"WebRTC 桥接消息: action={action}, payload={payload}")
        if action == "ready":
            self._page_ready = True
            self._flush_pending_js()
            self._enter_call_state()
        elif action == "offer":
            self._send_offer(payload)
        elif action == "answer":
            self._send_answer(payload)
        elif action == "candidate":
            self._send_candidate(payload)
        elif action == "hangup":
            self._on_hangup()
        elif action == "reject":
            self._on_reject()
        elif action == "connected":
            logger.info("WebRTC 媒体流已连接")
        elif action == "disconnected":
            logger.info("WebRTC 媒体流已断开")
        elif action == "error":
            logger.error(f"WebRTC 页面错误: {payload}")

    def _run_js(self, code: str):
        if not self._page_ready:
            self._pending_js.append(code)
            return
        try:
            self.view.page().runJavaScript(code)
        except Exception as exc:
            logger.error(f"执行 JS 失败: {exc}, code={code}")

    def _flush_pending_js(self):
        for code in self._pending_js:
            self._run_js(code)
        self._pending_js.clear()

    def _enter_call_state(self):
        mode_js = "video" if self.mode == "video" else "audio"
        name = self.user_name.replace('"', '\\"').replace("\\", "\\\\")
        if self.is_caller:
            self._run_js(f'startCall("{mode_js}", "{name}");')
        elif self.remote_offer:
            offer_json = json.dumps(self.remote_offer, ensure_ascii=False)
            self._run_js(f'receiveOffer("{mode_js}", {offer_json}, "{name}");')

    def _send_offer(self, offer: dict):
        run_async(
            self.client_manager.webrtc_private_setup(self.user_id, self.mode, json.dumps(offer)),
            error_callback=lambda exc: logger.error(f"发送 offer 失败: {exc}"),
        )

    def _send_answer(self, answer: dict):
        run_async(
            self.client_manager.webrtc_private_accept(self.user_id, json.dumps(answer)),
            error_callback=lambda exc: logger.error(f"发送 answer 失败: {exc}"),
        )

    def _send_candidate(self, candidate: dict):
        run_async(
            self.client_manager.webrtc_private_candidate(self.user_id, json.dumps(candidate)),
            error_callback=lambda exc: logger.error(f"发送 candidate 失败: {exc}"),
        )

    def receive_answer(self, answer: dict):
        """收到对方接听 SDP，转发给页面"""
        answer_json = json.dumps(answer, ensure_ascii=False)
        self._run_js(f"receiveAnswer({answer_json});")

    def receive_candidate(self, candidate: dict):
        """收到对方 ICE candidate，转发给页面"""
        candidate_json = json.dumps(candidate, ensure_ascii=False)
        self._run_js(f"receiveCandidate({candidate_json});")

    def _start_heartbeat(self):
        self._hb_timer = QTimer(self)
        self._hb_timer.timeout.connect(self._heartbeat)
        self._hb_timer.start(15000)

    def _heartbeat(self):
        run_async(
            self.client_manager.webrtc_private_heartbeat(self.user_id),
            error_callback=lambda exc: logger.debug(f"通话心跳失败: {exc}"),
        )

    def _on_hangup(self):
        if self._closed:
            return
        self._closed = True
        run_async(
            self.client_manager.webrtc_private_handup(self.user_id),
            error_callback=lambda exc: logger.error(f"挂断失败: {exc}"),
        )
        self._stop_and_close()

    def _on_reject(self):
        if self._closed:
            return
        self._closed = True
        run_async(
            self.client_manager.webrtc_private_reject(self.user_id),
            error_callback=lambda exc: logger.error(f"拒绝通话失败: {exc}"),
        )
        self._stop_and_close()

    def _stop_and_close(self):
        if self._hb_timer:
            self._hb_timer.stop()
        self._run_js("closeCall();")
        self.finished_call.emit()
        self.close()

    def _clear_active(self):
        if RTCPrivateDialog._active_dialog is self:
            RTCPrivateDialog._active_dialog = None

    def closeEvent(self, event):
        self._on_hangup()
        super().closeEvent(event)


# ==================== 群聊通话弹窗（占位版） ====================

class RTCGroupDialog(QDialog):
    """群视频通话弹窗（简化版，完成信令框架与成员展示）"""

    _active_dialog: Optional["RTCGroupDialog"] = None

    def __init__(self, client_manager, group_id: int, group_name: str,
                 is_caller: bool = True, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.group_id = group_id
        self.group_name = group_name
        self.is_caller = is_caller
        self._closed = False
        self.setWindowTitle("群视频通话")
        self.setFixedSize(520, 420)
        self.setStyleSheet(f"background-color: {COLORS['bg_elevated']}; font-family: {FONTS['family']};")

        # 同时只保留一个活动群通话弹窗
        if RTCGroupDialog._active_dialog is not None:
            try:
                RTCGroupDialog._active_dialog.close()
            except Exception:
                pass
        RTCGroupDialog._active_dialog = self
        self.finished.connect(lambda: self._clear_active())

        self._setup_ui()
        self._start_heartbeat()
        self._refresh_info()
        if is_caller:
            run_async(
                self.client_manager.webrtc_group_setup(self.group_id, []),
                error_callback=lambda exc: logger.error(f"发起群通话失败: {exc}"),
            )
        else:
            run_async(
                self.client_manager.webrtc_group_join(self.group_id),
                error_callback=lambda exc: logger.error(f"加入群通话失败: {exc}"),
            )

    @classmethod
    def _clear_active(cls):
        if cls._active_dialog is cls:
            cls._active_dialog = None

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel(f"{self.group_name} 的视频通话")
        title.setStyleSheet(f"color: {COLORS['text']}; font-size: 16px; font-weight: 600;")
        layout.addWidget(title)

        self.status_label = QLabel("正在连接群通话...")
        self.status_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 14px;")
        layout.addWidget(self.status_label)

        self.members_label = QLabel("通话成员：加载中...")
        self.members_label.setWordWrap(True)
        self.members_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: {FONTS['small']};")
        layout.addWidget(self.members_label)

        layout.addStretch(1)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        self.join_btn = QPushButton("加入通话" if not self.is_caller else "邀请成员")
        self.join_btn.setFixedHeight(40)
        self.join_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['primary']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLORS['primary_hover']}; }}
        """)
        self.join_btn.clicked.connect(self._on_join_or_invite)
        btn_layout.addWidget(self.join_btn)

        hangup = QPushButton("结束通话")
        hangup.setFixedHeight(40)
        hangup.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['danger']};
                color: {COLORS['text_on_primary']};
                border: none;
                border-radius: {RADIUS['sm']};
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLORS['danger']}dd; }}
        """)
        hangup.clicked.connect(self._on_quit)
        btn_layout.addWidget(hangup)

        layout.addLayout(btn_layout)

    def _refresh_info(self):
        run_async(
            self.client_manager.get_webrtc_group_info(self.group_id),
            callback=self._on_info_loaded,
            error_callback=lambda exc: logger.debug(f"获取群通话信息失败: {exc}"),
        )

    def _on_info_loaded(self, data: Optional[Dict]):
        if not data:
            return
        members = data.get("members") or data.get("userInfos") or []
        names = []
        for m in members:
            if isinstance(m, dict):
                names.append(m.get("nickName") or m.get("userName") or "未知")
            else:
                names.append(str(m))
        self.members_label.setText("通话成员：" + ("、".join(names) if names else "暂无"))
        state = data.get("state")
        if state:
            self.status_label.setText(f"通话状态：{state}")

    def _start_heartbeat(self):
        self._hb_timer = QTimer(self)
        self._hb_timer.timeout.connect(self._heartbeat)
        self._hb_timer.start(5000)

    def _heartbeat(self):
        run_async(
            self.client_manager.webrtc_group_heartbeat(self.group_id),
            error_callback=lambda exc: logger.debug(f"群通话心跳失败: {exc}"),
        )
        self._refresh_info()

    def _on_join_or_invite(self):
        if not isValid(self):
            return
        if self.is_caller:
            self.status_label.setText("请选择要邀请的成员（功能占位）")
        else:
            run_async(
                self.client_manager.webrtc_group_join(self.group_id),
                callback=lambda ok: self.status_label.setText("已加入通话" if ok else "加入失败") if isValid(self) else None,
                error_callback=lambda exc: logger.error(f"加入群通话失败: {exc}"),
            )

    def set_status(self, text: str):
        self.status_label.setText(text)

    def _on_quit(self):
        if self._closed:
            return
        self._closed = True
        run_async(
            self.client_manager.webrtc_group_quit(self.group_id),
            error_callback=lambda exc: logger.error(f"离开群通话失败: {exc}"),
        )
        if self._hb_timer:
            self._hb_timer.stop()
        self.reject()

    def closeEvent(self, event):
        self._on_quit()
        super().closeEvent(event)
