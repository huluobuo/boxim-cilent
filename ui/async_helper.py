#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BoxIM 异步任务辅助模块

在独立的 QThread 中运行 asyncio 事件循环，所有回调自动调度到 UI 主线程执行。
"""

import asyncio
import logging
from typing import Optional, Callable, Any, Coroutine

from PySide6.QtCore import QObject, QThread, Signal, Qt

logger = logging.getLogger(__name__)


class _AsyncWorker(QObject):
    """后台异步工作器（运行在后台 QThread）"""

    # 任务完成信号 (callback, error_callback, result, error)
    task_finished = Signal(object, object, object, object)

    def __init__(self, loop: asyncio.AbstractEventLoop):
        super().__init__()
        self._loop = loop

    def run(self):
        """在线程中运行事件循环"""
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()


class _MainThreadProxy(QObject):
    """主线程代理：所有回调通过此对象派发到 UI 主线程"""

    dispatch = Signal(object, object, object, object)

    def __init__(self):
        # 必须显式指定无父对象，保留主线程 affinity
        super().__init__()


class AsyncHelper:
    """异步任务助手

    必须在 UI 主线程创建。提交协程后，callback/error_callback 会在 UI 主线程执行。
    """

    _instance: Optional["AsyncHelper"] = None

    def __init__(self):
        self._loop: asyncio.AbstractEventLoop = asyncio.new_event_loop()
        self._thread = QThread()
        self._worker = _AsyncWorker(self._loop)
        # worker 必须是无父对象，且 moveToThread 到后台线程
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._thread.start()

        # 主线程代理（保留主线程 affinity），所有回调从这里派发
        self._proxy = _MainThreadProxy()
        # 把 worker 的信号连接到主线程的代理，强制使用 QueuedConnection
        self._worker.task_finished.connect(
            self._proxy.dispatch, Qt.ConnectionType.QueuedConnection
        )
        # 代理信号直接在本对象线程（主线程）执行
        self._proxy.dispatch.connect(self._on_task_finished)

        logger.info("异步事件循环线程已启动")

    @classmethod
    def instance(cls) -> "AsyncHelper":
        """获取单例"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def submit(
        self,
        coro: Coroutine,
        callback: Optional[Callable[[Any], None]] = None,
        error_callback: Optional[Callable[[Exception], None]] = None,
    ) -> asyncio.Future:
        """提交一个协程到后台事件循环执行

        完成后自动在 UI 主线程调用 callback(result) 或 error_callback(exception)。
        """
        if not self._loop or self._loop.is_closed():
            raise RuntimeError("异步事件循环未启动")

        future: asyncio.Future = asyncio.run_coroutine_threadsafe(coro, self._loop)

        worker = self._worker

        def on_done(f: asyncio.Future):
            try:
                result = f.result()
                worker.task_finished.emit(callback, error_callback, result, None)
            except Exception as exc:
                worker.task_finished.emit(callback, error_callback, None, exc)

        future.add_done_callback(on_done)
        return future

    def _on_task_finished(
        self,
        callback: Optional[Callable],
        error_callback: Optional[Callable],
        result: Any,
        error: Optional[Exception],
    ):
        """在 UI 主线程执行回调"""
        if error is not None:
            if error_callback:
                error_callback(error)
            else:
                logger.error(f"异步任务出错: {error}")
        else:
            if callback:
                callback(result)

    def stop(self):
        """停止后台事件循环线程"""
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.quit()
        self._thread.wait(3000)
        logger.info("异步事件循环线程已停止")


def run_async(
    coro: Coroutine,
    callback: Optional[Callable[[Any], None]] = None,
    error_callback: Optional[Callable[[Exception], None]] = None,
) -> asyncio.Future:
    """便捷函数：提交协程到全局 AsyncHelper"""
    return AsyncHelper.instance().submit(coro, callback, error_callback)
