#!/usr/bin/env bash
# 兼容入口：等同仓库根目录的卸载脚本 uninstall.sh。
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec "$ROOT/uninstall.sh" "$@"
