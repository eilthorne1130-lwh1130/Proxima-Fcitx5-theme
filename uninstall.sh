#!/usr/bin/env bash
# Proxima-Fcitx5-theme 卸载脚本（仅当前用户）。
# 优先使用已安装到 ~/.local/share/isoline-theme 的程序离线卸载；
# 若尚未安装但位于仓库目录，则使用仓库中的安装器。
#
# 用法：./uninstall.sh [--purge] [--no-service] [--no-reload]
set -euo pipefail

usage() {
  cat <<'EOF'
Proxima-Fcitx5-theme 卸载脚本

用法：
  ./uninstall.sh [选项]
  ./uninstall.sh --purge

选项：
  --purge       同时删除状态与配置备份（默认保留备份）
  --no-service  不操作用户 systemd 服务（调试/无 systemd）
  --no-reload   不通知正在运行的 Fcitx5 重载
  -h, --help    显示本帮助

卸载会先停用服务，在 Theme/DarkTheme 仍指向本主题时恢复原值，
然后移除主题目录、程序目录、命令软链接与 systemd 单元。
EOF
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  usage
  exit 0
fi

if [ "${EUID:-$(id -u)}" -eq 0 ]; then
  echo "错误：请以普通桌面用户运行卸载脚本（不要使用 sudo/root）。" >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：需要 python3。" >&2
  exit 1
fi

installed_src="${XDG_DATA_HOME:-$HOME/.local/share}/isoline-theme"
script_dir=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -e "${BASH_SOURCE[0]}" ]; then
  script_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd) || script_dir=""
fi

SRC_ROOT=""
if [ -f "$installed_src/src/isoline_theme/installer.py" ] && [ -f "$installed_src/palette.json" ]; then
  SRC_ROOT=$installed_src
elif [ -n "$script_dir" ] && [ -f "$script_dir/palette.json" ] && [ -f "$script_dir/src/isoline_theme/installer.py" ]; then
  SRC_ROOT=$script_dir
else
  echo "错误：未找到已安装的 Proxima-Fcitx5-theme，也未在仓库目录中运行。" >&2
  exit 1
fi

exec env PYTHONPATH="$SRC_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m isoline_theme.installer --uninstall "$@"
