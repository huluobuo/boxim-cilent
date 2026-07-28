#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 配置"""

import ssl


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
    TOKEN_REFRESH_THRESHOLD = 300
    REQUEST_TIMEOUT = 30
    UPLOAD_CHUNK_SIZE = 1024 * 1024


# 禁用 SSL 校验
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE
