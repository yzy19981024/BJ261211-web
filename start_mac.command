#!/bin/bash
# 日常浏览器版启动入口：不检查、不安装、不升级依赖。
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x ".venv/bin/python" ]]; then
  echo "尚未准备运行环境，请先双击“check_environment.command”。"
  read -r -n 1 -s -p "按任意键退出……"
  exit 1
fi
export QUOTE_LOOKUP_DATA_DIR="${QUOTE_LOOKUP_DATA_DIR:-$HOME/Library/Application Support/QuoteLookup}"
mkdir -p "$QUOTE_LOOKUP_DATA_DIR"
exec .venv/bin/python tools/run_local.py
