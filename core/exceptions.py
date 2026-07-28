#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 异常定义"""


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
