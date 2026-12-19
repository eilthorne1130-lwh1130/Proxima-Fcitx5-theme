#!/usr/bin/env bash
# 兼容入口：等同仓库根目录的一键安装脚本 install.sh。
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec "$ROOT/install.sh" "$@"
