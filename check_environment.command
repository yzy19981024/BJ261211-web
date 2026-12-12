#!/bin/bash
# 网页版环境准备：只维护项目 .venv，不安装桌面依赖。
set -euo pipefail
cd "$(dirname "$0")"
PYTHON=""
for candidate in python3.11 python3.12; do
  if command -v "$candidate" >/dev/null 2>&1; then PYTHON="$(command -v "$candidate")"; break; fi
done
if [[ -z "$PYTHON" ]]; then
  echo "未找到 Python 3.11/3.12。请先安装其中一个版本。"
  read -r -n 1 -s -p "按任意键退出……"
  exit 1
fi
if [[ -x ".venv/bin/python" ]]; then
  if ! ".venv/bin/python" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] in ((3,11),(3,12)) else 1)'; then
    echo "旧虚拟环境 Python 版本不兼容，正在重建 .venv……"
    rm -rf .venv
  fi
fi
if [[ ! -x ".venv/bin/python" ]]; then
  "$PYTHON" -m venv .venv
fi
".venv/bin/python" tools/check_environment.py --repair
read -r -n 1 -s -p "按任意键退出……"
