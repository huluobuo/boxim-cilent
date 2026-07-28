#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 样式系统（深色主题，参考 box-im-master 网页版）"""

# ============== 颜色 ==============
# 深色主题（Discord / 现代 IM 风格）
COLORS = {
    # 主色
    "primary": "#5865F2",          # 靛蓝主色
    "primary_hover": "#4752C4",
    "primary_active": "#3C45A5",
    "primary_light": "#404EED33",   # 20% 透明度叠加感
    "primary_soft": "#5865F2",
    "primary_dim": "#404EED22",     # 低饱和度主色背景

    # 背景层级
    "bg": "#313338",               # 聊天主背景
    "bg_sidebar": "#1E1F22",       # 左侧导航栏
    "bg_list": "#2B2D31",          # 中间会话列表
    "bg_hover": "#3E4147",         # hover 背景
    "bg_selected": "#404249",      # 选中态背景
    "bg_input": "#383A40",         # 输入框背景
    "bg_elevated": "#40444B",      # 弹窗/浮层背景
    "bg_tooltip": "#111214",       # 深色提示

    # 边框
    "border": "#1E1F22",
    "border_strong": "#3F4248",

    # 文字
    "text": "#F2F3F5",             # 主文字
    "text_secondary": "#B5BAC1",   # 次要文字
    "text_muted": "#949BA4",       # 弱化文字
    "text_on_primary": "#FFFFFF",

    # 消息气泡
    "msg_self_bg": "#5865F2",      # 自己消息
    "msg_self_text": "#FFFFFF",
    "msg_other_bg": "#2B2D31",     # 对方消息
    "msg_other_text": "#F2F3F5",
    "msg_quote_bg": "#1E1F22",     # 引用消息背景

    # 状态色
    "success": "#3BA55D",
    "warning": "#FAA81A",
    "danger": "#ED4245",
    "info": "#00A8FC",

    "accent_success": "#3BA55D",
    "accent_warning": "#FAA81A",
    "accent_danger": "#ED4245",
    "accent_info": "#00A8FC",

    # 提示/系统消息
    "tip_bg": "#1E1F22",
    "tip_text": "#B5BAC1",

    "unread": "#ED4245",
    "at": "#ED4245",
}

# ============== 字体 ==============
FONTS = {
    "family": "Microsoft YaHei, PingFang SC, Segoe UI, sans-serif",
    "title": "16px",
    "body": "14px",
    "small": "13px",
    "caption": "12px",
    "tiny": "11px",
}

# ============== 圆角 ==============
RADIUS = {
    "xs": "3px",
    "sm": "6px",
    "md": "8px",
    "lg": "12px",
    "xl": "16px",
    "bubble": "16px",
    "avatar": "50%",
}

# ============== 阴影 ==============
SHADOW = {
    "panel": "0 8px 16px rgba(0,0,0,0.24)",
    "popover": "0 4px 12px rgba(0,0,0,0.28)",
    "bubble": "0 1px 2px rgba(0,0,0,0.20)",
    "bubble_mine": "0 2px 8px rgba(88,101,242,0.35)",
}

# 头像柔和配色（深色背景下降低饱和度）
AVATAR_PALETTE = [
    ("#5865F2", "#FFFFFF"),
    ("#EB459F", "#FFFFFF"),
    ("#3BA55D", "#FFFFFF"),
    ("#FAA81A", "#1E1F22"),
    ("#00A8FC", "#FFFFFF"),
    ("#9B59B6", "#FFFFFF"),
    ("#E67E22", "#FFFFFF"),
    ("#1ABC9C", "#FFFFFF"),
]


def avatar_color(name: str) -> tuple:
    """根据名字哈希取固定头像配色 (bg, fg)"""
    if not name:
        return AVATAR_PALETTE[0]
    idx = sum(ord(c) for c in name) % len(AVATAR_PALETTE)
    return AVATAR_PALETTE[idx]


# ============== 全局 QSS ==============
GLOBAL_QSS = f"""
QWidget {{
    font-family: {FONTS['family']};
}}

QLineEdit, QTextEdit {{
    font-family: {FONTS['family']};
}}

QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical {{
    background-color: #202225;
    border-radius: 4px;
    min-height: 40px;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QToolTip {{
    background-color: {COLORS['bg_tooltip']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: {RADIUS['sm']};
    padding: 4px 8px;
}}
"""
