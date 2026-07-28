#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 离线消息缓存"""

import json
import os
import time
from typing import List, Dict, Optional
from datetime import datetime

from core.models import Message


class OfflineCache:
    """离线消息缓存管理器"""
    
    def __init__(self, cache_dir: str = "cache", user_id: Optional[int] = None):
        self.cache_dir = cache_dir
        if user_id is not None:
            self.cache_dir = os.path.join(cache_dir, f"user_{user_id}")
        self.messages_file = os.path.join(self.cache_dir, "offline_messages.json")
        self.sync_state_file = os.path.join(self.cache_dir, "sync_state.json")

        # 确保缓存目录存在
        os.makedirs(self.cache_dir, exist_ok=True)

        # 加载离线消息
        self.offline_messages: List[Dict] = self._load_messages()
        self.sync_state: Dict = self._load_sync_state()
    
    def _load_messages(self) -> List[Dict]:
        """加载离线消息"""
        if os.path.exists(self.messages_file):
            try:
                with open(self.messages_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"加载离线消息失败: {e}")
        return []
    
    def _save_messages(self):
        """保存离线消息"""
        try:
            with open(self.messages_file, 'w', encoding='utf-8') as f:
                json.dump(self.offline_messages, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存离线消息失败: {e}")
    
    def _load_sync_state(self) -> Dict:
        """加载同步状态"""
        if os.path.exists(self.sync_state_file):
            try:
                with open(self.sync_state_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"加载同步状态失败: {e}")
        return {
            "last_sync_time": 0,
            "last_message_id": 0,
            "last_private_message_id": 0,
            "last_group_message_id": 0,
        }
    
    def _save_sync_state(self):
        """保存同步状态"""
        try:
            with open(self.sync_state_file, 'w', encoding='utf-8') as f:
                json.dump(self.sync_state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存同步状态失败: {e}")
    
    def add_message(self, message: Dict):
        """添加离线消息"""
        self.offline_messages.append(message)
        self._save_messages()
    
    def get_pending_messages(self) -> List[Dict]:
        """获取待发送的消息"""
        return self.offline_messages
    
    def remove_message(self, message_id: int):
        """移除已发送的消息"""
        self.offline_messages = [
            msg for msg in self.offline_messages 
            if msg.get('id') != message_id
        ]
        self._save_messages()
    
    def clear_messages(self):
        """清空离线消息"""
        self.offline_messages = []
        self._save_messages()
    
    def update_sync_state(self, last_message_id: int):
        """更新同步状态"""
        self.sync_state["last_sync_time"] = time.time()
        self.sync_state["last_message_id"] = last_message_id
        self._save_sync_state()
    
    def get_last_sync_time(self) -> float:
        """获取上次同步时间"""
        return self.sync_state.get("last_sync_time", 0)
    
    def get_last_message_id(self) -> int:
        """获取上次同步的消息ID"""
        return self.sync_state.get("last_message_id", 0)

    def get_last_private_message_id(self) -> int:
        """获取私聊上次同步的最大消息ID"""
        return self.sync_state.get("last_private_message_id", 0)

    def get_last_group_message_id(self) -> int:
        """获取群聊上次同步的最大消息ID"""
        return self.sync_state.get("last_group_message_id", 0)

    def update_last_private_message_id(self, message_id: int):
        """更新私聊最大消息ID"""
        current = self.sync_state.get("last_private_message_id", 0)
        if message_id > current:
            self.sync_state["last_private_message_id"] = message_id
            self.sync_state["last_message_id"] = max(
                message_id, self.sync_state.get("last_message_id", 0)
            )
            self._save_sync_state()

    def update_last_group_message_id(self, message_id: int):
        """更新群聊最大消息ID"""
        current = self.sync_state.get("last_group_message_id", 0)
        if message_id > current:
            self.sync_state["last_group_message_id"] = message_id
            self.sync_state["last_message_id"] = max(
                message_id, self.sync_state.get("last_message_id", 0)
            )
            self._save_sync_state()

    def get_pending_count(self) -> int:
        """获取待发送消息数量"""
        return len(self.offline_messages)
