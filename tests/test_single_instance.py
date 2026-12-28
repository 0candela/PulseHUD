"""应用单实例：跨进程互斥、第二实例唤醒已有窗口、第二实例不创建主窗口。"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from heartwidget.single_instance import (  # noqa: E402
    InstanceSignalServer,
    SingleInstanceLock,
    signal_existing_instance,
)


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _key() -> str:
    return f"HeartWidgetPython_Test_{uuid.uuid4().hex}"


def _wait_file(path: Path, timeout: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.read_text(encoding="utf-8").strip():
            return True
        time.sleep(0.03)
    return path.exists()


def test_single_instance_lock_is_unique_and_released():
    key = _key()
    first = SingleInstanceLock(key)
    second = SingleInstanceLock(key)
    try:
        assert first.acquire() is True
        assert first.owned is True
        # 同一时刻第二个锁（模拟同时双击出的第二实例）必须拿不到
        assert second.acquire() is False
        assert second.owned is False
        first.release()
        assert first.owned is False
        # 前一个实例退出后，新实例可以正常启动
        assert second.acquire() is True
        assert second.owned is True
    finally:
        first.release()
        second.release()


def test_second_process_gets_no_lock_and_wakes_first_process(qapp, tmp_path):
    """子进程持有锁并监听唤醒；父进程模拟第二实例：抢锁失败但能唤醒已有窗口。"""
    key = _key()
    ready = tmp_path / "ready.txt"
    activated = tmp_path / "activated.txt"
    child_code = r"""
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QCoreApplication, QTimer
from heartwidget.single_instance import SingleInstanceLock, InstanceSignalServer
key, ready, activated = sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
lock = SingleInstanceLock(key)
if not lock.acquire():
    ready.write_text("FAIL", encoding="utf-8")
    raise SystemExit(2)
app = QCoreApplication([])
srv = InstanceSignalServer(key=key)
if not srv.listening:
    ready.write_text("NOLISTEN", encoding="utf-8")
    srv.close(); lock.release(); raise SystemExit(3)
def on_activate():
    activated.write_text("ok", encoding="utf-8")
    app.quit()
srv.activated.connect(on_activate)
ready.write_text("READY", encoding="utf-8")
QTimer.singleShot(15000, app.quit)
app.exec()
srv.close()
lock.release()
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT) + os.pathsep + env.get("PYTHONPATH", "")
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(PROJECT), key, str(ready), str(activated)],
        cwd=str(PROJECT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        assert _wait_file(ready), f"child failed: {child.stderr.read() if child.poll() is not None else 'timeout'}"
        assert ready.read_text(encoding="utf-8") == "READY", ready.read_text(encoding="utf-8")

        # 第二个实例拿不到锁
        second = SingleInstanceLock(key)
        assert second.acquire() is False
        second.release()

        # 第二实例发出唤醒请求，已有实例收到并处理
        assert signal_existing_instance(key=key, timeout=2.0) is True
        assert _wait_file(activated)
        assert activated.read_text(encoding="utf-8") == "ok"
        assert child.wait(timeout=6) == 0
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)


def test_signal_server_emits_activate_for_live_window(qapp):
    from PySide6.QtWidgets import QWidget

    key = _key()
    server = InstanceSignalServer(key=key)
    assert server.listening is True
    window = QWidget()
    window.setWindowTitle("PulseHUD")
    window.resize(200, 80)
    window.show()
    qapp.processEvents()
    window.hide()
    qapp.processEvents()
    seen: list[int] = []

    def on_activate():
        seen.append(1)
        if window.isMinimized():
            window.showNormal()
        elif not window.isVisible():
            window.show()
        window.raise_()
        window.activateWindow()

    server.activated.connect(on_activate)

    # 用非阻塞 QLocalSocket 在主线程模拟第二实例发来 show（不跨线程，避免 Qt 清理竞态）
    from PySide6.QtNetwork import QLocalSocket

    sock = QLocalSocket()
    sent = {"done": False}
    sock.connectToServer(key)
    deadline = time.monotonic() + 4.0
    try:
        while time.monotonic() < deadline and not seen:
            qapp.processEvents()
            if not sent["done"] and sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
                sock.write(b"show\n")
                sock.flush()
                sent["done"] = True
            time.sleep(0.01)
        qapp.processEvents()
        assert seen == [1]
        assert window.isVisible() is True
    finally:
        try:
            sock.abort()
        except Exception:
            pass
        server.close()
        window.close()
        window.deleteLater()
        server.deleteLater()
        qapp.processEvents()


def test_main_as_second_instance_exits_without_creating_window(monkeypatch):
    """main() 以真实启动参数进入时，拿不到单实例锁 → 只发唤醒信号后返回 0。"""
    import heartwidget.app as app_mod
    import heartwidget.single_instance as si_mod

    calls = {"signal": 0}

    class FakeLock:
        def __init__(self, key=None):
            self.key = key
            self.owned = False

        def acquire(self):
            return False

        def release(self):
            pass

    def fake_signal(key=None, timeout=4.0):
        calls["signal"] += 1
        return True

    monkeypatch.setattr(si_mod, "SingleInstanceLock", FakeLock)
    monkeypatch.setattr(si_mod, "signal_existing_instance", fake_signal)

    assert app_mod.main(["run.py"]) == 0
    assert calls["signal"] == 1