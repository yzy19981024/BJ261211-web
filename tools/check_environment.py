#!/usr/bin/env python3
"""一方报价管理系统网页版环境检查与修复。"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"
EXPECTED = {
    "fastapi": "0.167.0",
    "starlette": "1.10.0",
    "pydantic": "2.14.4",
    "uvicorn": "0.56.0",
    "openpyxl": "3.1.5",
    "psycopg": "3.3.10",
}
OPTIONAL_IMPORTS = {"python-multipart": "multipart", "jinja2": "jinja2", "itsdangerous": "itsdangerous", "cryptography": "cryptography"}


def run(command: list[str]) -> int:
    print("$", " ".join(command))
    return subprocess.call(command, cwd=ROOT)


def python_version_ok() -> bool:
    return sys.version_info.major == 3 and sys.version_info.minor in (11, 12)


def inspect_environment() -> list[str]:
    errors: list[str] = []
    print(f"项目：一方报价管理系统 网页版 {ROOT}")
    print(f"Python：{sys.version.split()[0]}")
    print(f"系统：{platform.system()} {platform.release()} / {platform.machine()}")
    if not python_version_ok():
        errors.append("Python 版本需为 3.11.x 或 3.12.x")
    for package, expected in EXPECTED.items():
        try:
            actual = metadata.version(package)
        except metadata.PackageNotFoundError:
            actual = "未安装"
        print(f"{package}: {actual}（{'正常' if actual == expected else '需要 ' + expected}）")
        if actual != expected:
            errors.append(f"{package} 版本不匹配：当前 {actual}，要求 {expected}")
    for package, module in OPTIONAL_IMPORTS.items():
        try:
            metadata.version(package)
            __import__(module)
            print(f"{package}: 已安装")
        except (metadata.PackageNotFoundError, ImportError):
            errors.append(f"缺少运行依赖：{package}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="检查或修复一方报价管理系统网页版运行环境")
    parser.add_argument("--check", action="store_true", help="只检查，不安装或修改")
    parser.add_argument("--repair", action="store_true", help="按 requirements.txt 安装/校正依赖")
    args = parser.parse_args()
    if not python_version_ok():
        print("错误：请使用 Python 3.11 或 3.12 运行本脚本。")
        return 2
    errors = inspect_environment()
    if run([sys.executable, "-m", "pip", "check"]) != 0:
        errors.append("pip check 未通过")
    if errors and args.repair:
        print("\n发现环境差异，开始按 requirements.txt 修复……")
        if run([sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS)]) != 0:
            print("依赖安装失败。")
            return 1
        errors = inspect_environment()
        if run([sys.executable, "-m", "pip", "check"]) != 0:
            errors.append("pip check 修复后仍未通过")
    if errors:
        print("\n环境仍有问题：")
        for error in errors:
            print("-", error)
        return 1
    print("\n环境检查通过。此结果只代表当前 Python 环境依赖符合项目版本。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
