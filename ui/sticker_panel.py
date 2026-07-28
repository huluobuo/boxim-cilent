#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""表情包选择面板"""

import json
import logging
from typing import List, Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QGridLayout, QScrollArea, QFrame, QLineEdit, QMenu, QMessageBox
)
from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from shiboken6 import isValid

from .styles import COLORS, FONTS, RADIUS
from .async_helper import run_async

logger = logging.getLogger(__name__)


class _AsyncStickerLabel(QLabel):
    """异步加载的表情图片"""

    clicked = Signal()

    _nam: QNetworkAccessManager = None

    def __init__(self, url: str, size: int = 64, parent=None):
        super().__init__(parent)
        self._url = url
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background-color: transparent;")
        self.setText("🙂")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._load(url)

    @classmethod
    def _nam_instance(cls):
        if cls._nam is None:
            cls._nam = QNetworkAccessManager()
        return cls._nam

    def _load(self, url: str):
        if not url:
            return
        req = QNetworkRequest(QUrl(url))
        reply = self._nam_instance().get(req)
        reply.finished.connect(lambda: self._on_reply(reply))

    def _on_reply(self, reply):
        if reply.error() == reply.NetworkError.NoError:
            data = reply.readAll()
            px = QPixmap()
            px.loadFromData(data)
            if not px.isNull():
                px = px.scaled(self.width() - 8, self.height() - 8,
                               Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
                self.setPixmap(px)
                self.setText("")
        reply.deleteLater()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class StickerPanel(QWidget):
    """表情包选择面板"""

    sticker_selected = Signal(int, str)  # sticker_id, image_url

    def __init__(self, client_manager, parent=None):
        super().__init__(parent)
        self.client_manager = client_manager
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._albums = []
        self._stickers: List[dict] = []
        self._custom_stickers: List[dict] = []
        self._current_album_id: Optional[int] = None
        self._setup_ui()
        self._load_albums()

    def _setup_ui(self):
        self.setFixedSize(440, 320)
        self.setStyleSheet(f"""
            background-color: {COLORS['bg']};
            border: 1px solid {COLORS['border']};
            border-radius: {RADIUS['md']};
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # 搜索
        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索表情")
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_input']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: {RADIUS['sm']};
                padding: 4px 8px;
                color: {COLORS['text']};
            }}
        """)
        self.search_input.returnPressed.connect(self._on_search)
        search_row.addWidget(self.search_input, 1)

        search_btn = QPushButton("🔍")
        search_btn.setFixedSize(28, 28)
        search_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {COLORS['text_secondary']}; border: none; }}
            QPushButton:hover {{ color: {COLORS['primary']}; }}
        """)
        search_btn.clicked.connect(self._on_search)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        # 专辑标签
        self.tabs_layout = QHBoxLayout()
        self.tabs_layout.setSpacing(6)
        self.tabs_layout.addStretch(1)
        layout.addLayout(self.tabs_layout)

        # 表情网格
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none; background-color: transparent;")

        self.grid_widget = QWidget()
        self.grid_widget.setStyleSheet("background-color: transparent;")
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(6)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll.setWidget(self.grid_widget)
        layout.addWidget(scroll, 1)

        # 底部提示
        tip = QLabel("右键表情可添加/删除自定义表情")
        tip.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: {FONTS['tiny']};")
        layout.addWidget(tip)

    def _load_albums(self):
        run_async(
            self.client_manager.get_sticker_albums(),
            callback=self._on_albums_loaded,
            error_callback=lambda exc: logger.error(f"加载表情专辑失败: {exc}"),
        )

    def _on_albums_loaded(self, albums):
        if not isValid(self):
            return
        self._albums = albums or []
        # 清空旧标签
        while self.tabs_layout.count() > 1:
            item = self.tabs_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        # 添加自定义标签
        custom_btn = self._tab_button("自定义", None)
        self.tabs_layout.insertWidget(0, custom_btn)

        for album in self._albums:
            btn = self._tab_button(getattr(album, "name", "专辑"), getattr(album, "id", 0))
            self.tabs_layout.insertWidget(self.tabs_layout.count() - 1, btn)

        self.tabs_layout.addStretch(1)
        # 默认加载自定义
        self._select_album(None)
        self._load_custom_stickers()

    def _tab_button(self, text: str, album_id: Optional[int]) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("album_id", album_id)
        btn.setFixedHeight(28)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: none;
                border-radius: {RADIUS['sm']};
                padding: 0 10px;
                font-size: {FONTS['small']};
            }}
            QPushButton:hover {{ color: {COLORS['text']}; background-color: {COLORS['bg_hover']}; }}
        """)
        btn.clicked.connect(lambda _, aid=album_id: self._select_album(aid))
        return btn

    def _select_album(self, album_id: Optional[int]):
        self._current_album_id = album_id
        # 更新标签样式
        for i in range(self.tabs_layout.count()):
            btn = self.tabs_layout.itemAt(i).widget()
            if isinstance(btn, QPushButton):
                aid = btn.property("album_id")
                checked = (aid == album_id)
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {COLORS['primary'] if checked else 'transparent'};
                        color: {COLORS['text_on_primary'] if checked else COLORS['text_secondary']};
                        border: none;
                        border-radius: {RADIUS['sm']};
                        padding: 0 10px;
                        font-size: {FONTS['small']};
                    }}
                    QPushButton:hover {{ background-color: {COLORS['primary_hover'] if checked else COLORS['bg_hover']}; }}
                """)
        if album_id is None:
            self._render_grid(self._custom_stickers, is_custom=True)
        else:
            run_async(
                self.client_manager.get_stickers_by_album(album_id),
                callback=lambda stickers: self._on_stickers_loaded(stickers, album_id),
                error_callback=lambda exc: logger.error(f"加载表情失败: {exc}"),
            )

    def _on_stickers_loaded(self, stickers, album_id: int):
        if not isValid(self) or self._current_album_id != album_id:
            return
        self._stickers = [self._sticker_to_dict(s) for s in (stickers or [])]
        self._render_grid(self._stickers, is_custom=False)

    def _load_custom_stickers(self):
        run_async(
            self.client_manager.get_custom_stickers(),
            callback=self._on_custom_loaded,
            error_callback=lambda exc: logger.error(f"加载自定义表情失败: {exc}"),
        )

    def _on_custom_loaded(self, stickers):
        if not isValid(self):
            return
        self._custom_stickers = [self._sticker_to_dict(s) for s in (stickers or [])]
        if self._current_album_id is None:
            self._render_grid(self._custom_stickers, is_custom=True)

    def _sticker_to_dict(self, s) -> dict:
        return {
            "id": getattr(s, "id", 0),
            "albumId": getattr(s, "albumId", 0),
            "name": getattr(s, "name", ""),
            "imageUrl": getattr(s, "imageUrl", ""),
            "thumbUrl": getattr(s, "thumbUrl", ""),
            "width": getattr(s, "width", 0),
            "height": getattr(s, "height", 0),
        }

    def _render_grid(self, stickers: List[dict], is_custom: bool):
        # 清空
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if not stickers:
            empty = QLabel("暂无表情")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {COLORS['text_muted']}; padding: 40px;")
            self.grid_layout.addWidget(empty, 0, 0)
            return

        cols = 6
        for i, s in enumerate(stickers):
            url = s.get("thumbUrl") or s.get("imageUrl") or ""
            lbl = _AsyncStickerLabel(url, size=64)
            lbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            lbl.customContextMenuRequested.connect(lambda pos, st=s, custom=is_custom: self._show_sticker_menu(pos, st, custom))
            lbl.clicked.connect(lambda st=s: self._on_select(st))
            self.grid_layout.addWidget(lbl, i // cols, i % cols)

    def _on_select(self, sticker: dict):
        self.sticker_selected.emit(sticker.get("id", 0), sticker.get("imageUrl", ""))
        self.hide()

    def _show_sticker_menu(self, pos, sticker: dict, is_custom: bool):
        menu = QMenu(self)
        if is_custom:
            act = menu.addAction("删除")
            act.triggered.connect(lambda: self._delete_custom(sticker.get("id", 0)))
        else:
            act = menu.addAction("添加到自定义表情")
            act.triggered.connect(lambda: self._add_custom(sticker))
        menu.exec(self.mapToGlobal(pos))

    def _add_custom(self, sticker: dict):
        from core.models import Sticker
        s = Sticker(**sticker)
        run_async(
            self.client_manager.add_custom_sticker(s),
            callback=lambda ok: self._on_add_custom_done(ok),
            error_callback=lambda exc: logger.error(f"添加自定义表情失败: {exc}"),
        )

    def _on_add_custom_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            self._load_custom_stickers()
        else:
            QMessageBox.warning(self, "提示", "添加失败")

    def _delete_custom(self, sticker_id: int):
        run_async(
            self.client_manager.delete_custom_sticker(sticker_id),
            callback=lambda ok: self._on_delete_custom_done(ok),
            error_callback=lambda exc: logger.error(f"删除自定义表情失败: {exc}"),
        )

    def _on_delete_custom_done(self, ok: bool):
        if not isValid(self):
            return
        if ok:
            self._load_custom_stickers()
        else:
            QMessageBox.warning(self, "提示", "删除失败")

    def _on_search(self):
        keyword = self.search_input.text().strip()
        if not keyword:
            return
        run_async(
            self.client_manager.search_stickers(keyword),
            callback=lambda stickers: self._on_search_done(stickers),
            error_callback=lambda exc: logger.error(f"搜索表情失败: {exc}"),
        )

    def _on_search_done(self, stickers):
        if not isValid(self):
            return
        # 切换到搜索专辑模式（不对应真实专辑）
        self._current_album_id = -1
        self._stickers = [self._sticker_to_dict(s) for s in (stickers or [])]
        self._render_grid(self._stickers, is_custom=False)

    def refresh(self):
        self._load_albums()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
