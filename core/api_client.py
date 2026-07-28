#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM HTTP API 客户端"""

import logging
from typing import Dict, Optional, Any
import aiohttp

from .config import Config, ssl_context
from .exceptions import BoxIMException

logger = logging.getLogger(__name__)


class APIClient:
    """BoxIM HTTP API 客户端"""

    def __init__(self, access_token: Optional[str] = None):
        self.access_token = access_token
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

    def set_access_token(self, token: str):
        self.access_token = token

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
        headers = self._get_headers()
        if "headers" in kwargs:
            headers.update(kwargs.pop("headers"))
        kwargs["headers"] = headers
        async with session.request(method, url, **kwargs) as response:
            data = await response.json()
            if data.get("code") != 200:
                raise BoxIMException(f"API错误: {data.get('message')}")
            return data
