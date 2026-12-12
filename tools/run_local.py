#!/usr/bin/env python3
"""启动本地浏览器版，并在进程退出时清理 Uvicorn 子进程。"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    """让系统分配一个当前空闲端口，避免固定端口被其他程序占用。"""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    os.chdir(ROOT)
    port = free_port()
    process = subprocess.Popen([
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", str(port),
    ], cwd=ROOT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("本地服务提前退出，请查看上方错误信息。")
            try:
                with urllib.request.urlopen(url + "/health", timeout=0.5) as response:
                    if response.status == 200:
                        webbrowser.open(url)
                        print(f"一方报价管理系统已启动：{url}")
                        print("关闭此终端或按 Ctrl+C 将停止本地服务。")
                        return process.wait()
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("等待本地服务启动超时。")
    except KeyboardInterrupt:
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        raise SystemExit(1)
