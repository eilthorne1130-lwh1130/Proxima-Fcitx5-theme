#!/usr/bin/env bash
# Proxima-Fcitx5-theme 一键安装脚本（仅当前用户，不写入系统目录）。
#
# 用法：
#   在仓库目录中运行：  ./install.sh [选项]
#   通过管道远程运行：  curl -fsSL <install.sh 的地址> | bash -s -- [选项]
#   兼容旧入口：        ./scripts/install.sh [选项]
#
# 选项（其余参数原样传给安装器）：
#   --rebuild          用 Pillow 从 palette.json 重建素材后再安装
#   --no-service       只安装文件/主题/命令，不配置也不启动用户 systemd 服务
#   --no-reload        不通知正在运行的 Fcitx5 重载 Classic UI
#   --ref REF          管道模式下要获取的 Git 分支或标签（默认 main）
#   --repo-url URL     管道模式下使用的仓库地址（默认 GitHub HTTPS，失败时尝试 SSH）
#   --source-dir DIR   管道模式下保存并复用源码的目录
#   -h, --help         显示本帮助
#
# 环境变量：PROXIMA_REPO_URL、PROXIMA_REPO_REF、PROXIMA_SRC_DIR、
#           PROXIMA_TARBALL_URL（无 git 时的源码压缩包地址）。
set -euo pipefail

DEFAULT_OWNER_REPO="eilthorne1130-lwh1130/Proxima-Fcitx5-theme"
DEFAULT_HTTPS_URL="https://github.com/${DEFAULT_OWNER_REPO}.git"
DEFAULT_SSH_URL="git@github.com:${DEFAULT_OWNER_REPO}.git"
DEFAULT_REF="main"

REPO_URL="${PROXIMA_REPO_URL:-$DEFAULT_HTTPS_URL}"
REPO_REF="${PROXIMA_REPO_REF:-$DEFAULT_REF}"
SRC_DIR="${PROXIMA_SRC_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/proxima-fcitx5-theme}"
TARBALL_URL="${PROXIMA_TARBALL_URL:-}"

cleanup_dir=""
cleanup() {
  if [ -n "$cleanup_dir" ] && [ -d "$cleanup_dir" ]; then
    rm -rf -- "$cleanup_dir" 2>/dev/null || true
  fi
}
trap cleanup EXIT

usage() {
  cat <<'EOF'
Proxima-Fcitx5-theme 一键安装脚本（仅当前用户，不写入系统目录）

用法：
  ./install.sh [选项]                        在仓库目录中直接安装/更新
  curl -fsSL <install.sh 地址> | bash -s -- [选项]
                                             自动获取源码后安装/更新
  ./scripts/install.sh [选项]                兼容旧入口，等同 ./install.sh

选项：
  --rebuild          用 Pillow 从 palette.json 重建素材后再安装
  --no-service       只安装文件/主题/命令，不配置也不启动用户 systemd 服务
  --no-reload        不通知正在运行的 Fcitx5 重载 Classic UI
  --ref REF          管道模式下要获取的 Git 分支或标签（默认 main）
  --repo-url URL     管道模式下使用的仓库地址
                     （默认 HTTPS；私有仓库失败时自动尝试 SSH）
  --source-dir DIR   管道模式下保存并复用源码的目录
                     （默认 ~/.local/share/proxima-fcitx5-theme）
  -h, --help         显示本帮助

安装内容：
  ~/.local/share/fcitx5/themes/proxima-isoline/   主题素材与变体
  ~/.local/share/isoline-theme/                   运行时程序与源码
  ~/.local/bin/isoline-theme                      管理命令
  ~/.config/systemd/user/isoline-theme.service    自动轮换服务（用户级）
  ~/.config/fcitx5/conf/classicui.conf            仅修改 Theme 与 DarkTheme

日常使用：isoline-theme status / next / set <颜色> / pause / resume / doctor
卸载：./uninstall.sh（或从仓库运行 scripts/uninstall.sh）
EOF
}

require_value() {
  if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
    echo "错误：选项 $1 需要一个参数。" >&2
    usage >&2
    exit 2
  fi
}

installer_args=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --rebuild|--no-service|--no-reload)
      installer_args+=("$1")
      ;;
    --ref)
      require_value "$@"
      REPO_REF=$2
      shift
      ;;
    --ref=*)
      REPO_REF=${1#*=}
      if [ -z "$REPO_REF" ]; then
        echo "错误：--ref 不能为空。" >&2
        exit 2
      fi
      ;;
    --repo-url)
      require_value "$@"
      REPO_URL=$2
      shift
      ;;
    --repo-url=*)
      REPO_URL=${1#*=}
      if [ -z "$REPO_URL" ]; then
        echo "错误：--repo-url 不能为空。" >&2
        exit 2
      fi
      ;;
    --source-dir)
      require_value "$@"
      SRC_DIR=$2
      shift
      ;;
    --source-dir=*)
      SRC_DIR=${1#*=}
      if [ -z "$SRC_DIR" ]; then
        echo "错误：--source-dir 不能为空。" >&2
        exit 2
      fi
      ;;
    *)
      echo "错误：未知选项 $1。" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

if [ "${EUID:-$(id -u)}" -eq 0 ]; then
  echo "错误：请以普通桌面用户运行安装脚本（不要使用 sudo/root）。" >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：需要 python3（运行时仅使用标准库）。" >&2
  echo "  Arch: sudo pacman -S python    Debian/Ubuntu: sudo apt install python3" >&2
  exit 1
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
  echo "错误：需要 Python 3.9 或更新版本（当前：$(python3 --version 2>&1)）。" >&2
  exit 1
fi

if ! command -v fcitx5 >/dev/null 2>&1; then
  echo "提示：未在 PATH 中找到 fcitx5；仍可安装文件，但主题不会显示，直到安装并启用 Fcitx5 Classic UI。" >&2
fi

is_project_root() {
  [ -n "${1:-}" ] &&
    [ -f "$1/palette.json" ] &&
    [ -f "$1/src/isoline_theme/installer.py" ] &&
    [ -f "$1/dist/proxima-isoline/manifest.json" ] &&
    [ -f "$1/bin/isoline-theme" ]
}

script_dir=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -e "${BASH_SOURCE[0]}" ]; then
  script_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd) || script_dir=""
fi

checkout_matches() {
  local dir=$1 origin=""
  [ -d "$dir/.git" ] || return 1
  origin=$(git -C "$dir" remote get-url origin 2>/dev/null </dev/null) || return 1
  case "$origin" in
    "$REPO_URL"|"$DEFAULT_HTTPS_URL"|"$DEFAULT_SSH_URL") return 0 ;;
    *) return 1 ;;
  esac
}

# 返回 0=成功，1=网络/克隆失败，2=目标目录冲突（不应重试）
git_fetch_or_clone() {
  local url=$1
  export GIT_TERMINAL_PROMPT=0
  if [ -e "$SRC_DIR" ] || [ -L "$SRC_DIR" ]; then
    if [ -L "$SRC_DIR" ] || [ ! -d "$SRC_DIR" ]; then
      echo "错误：源码目录 $SRC_DIR 不是普通目录，拒绝使用。" >&2
      return 2
    fi
    if [ -d "$SRC_DIR/.git" ]; then
      if ! checkout_matches "$SRC_DIR"; then
        echo "错误：源码目录 $SRC_DIR 属于其他 Git 仓库，拒绝覆盖。请用 --source-dir 指定其他目录，或手动移走它。" >&2
        return 2
      fi
      if ! git -C "$SRC_DIR" fetch --quiet --depth 1 "$url" "$REPO_REF" </dev/null >/dev/null; then
        return 1
      fi
      if ! git -C "$SRC_DIR" checkout --quiet --force --detach FETCH_HEAD </dev/null >/dev/null; then
        return 1
      fi
      return 0
    fi
    if [ -n "$(ls -A "$SRC_DIR" 2>/dev/null)" ]; then
      echo "错误：源码目录 $SRC_DIR 已存在且不是本项目的 Git 检出，拒绝覆盖。请用 --source-dir 指定其他目录，或手动移走它。" >&2
      return 2
    fi
  else
    mkdir -p -- "$(dirname -- "$SRC_DIR")"
  fi
  if ! git clone --quiet --depth 1 --branch "$REPO_REF" "$url" "$SRC_DIR" </dev/null >/dev/null; then
    rm -rf -- "$SRC_DIR"
    return 1
  fi
  return 0
}

acquire_with_git() {
  local rc=0
  if git_fetch_or_clone "$REPO_URL"; then
    return 0
  else
    rc=$?
  fi
  [ "$rc" -eq 2 ] && return 1
  if [ "$REPO_URL" = "$DEFAULT_HTTPS_URL" ] && [ -z "${PROXIMA_REPO_URL:-}" ]; then
    echo "提示：HTTPS 获取失败，尝试 SSH 地址 $DEFAULT_SSH_URL ..." >&2
    if git_fetch_or_clone "$DEFAULT_SSH_URL"; then
      return 0
    fi
  fi
  return 1
}

acquire_with_tarball() {
  local url=$TARBALL_URL downloader=""
  if [ -z "$url" ]; then
    url="https://codeload.github.com/${DEFAULT_OWNER_REPO}/tar.gz/refs/heads/${REPO_REF}"
  fi
  if command -v curl >/dev/null 2>&1; then
    downloader="curl"
  elif command -v wget >/dev/null 2>&1; then
    downloader="wget"
  else
    echo "错误：需要 git（推荐）或 curl/wget 来获取安装源。" >&2
    return 1
  fi
  if ! command -v tar >/dev/null 2>&1; then
    echo "错误：解压安装源需要 tar。" >&2
    return 1
  fi
  cleanup_dir=$(mktemp -d "${TMPDIR:-/tmp}/proxima-install.XXXXXX")
  echo "未找到 git，改用压缩包下载安装源：$url"
  if [ "$downloader" = "curl" ]; then
    if ! curl -fsSL "$url" </dev/null | tar -xz -C "$cleanup_dir" --strip-components=1; then
      echo "错误：下载或解压安装源失败：$url" >&2
      return 1
    fi
  else
    if ! wget -qO- "$url" </dev/null | tar -xz -C "$cleanup_dir" --strip-components=1; then
      echo "错误：下载或解压安装源失败：$url" >&2
      return 1
    fi
  fi
  SRC_ROOT=$cleanup_dir
  return 0
}

SRC_ROOT=""
if is_project_root "$script_dir"; then
  SRC_ROOT=$script_dir
  echo "Proxima-Fcitx5-theme 一键安装（本地仓库：$SRC_ROOT）"
else
  echo "Proxima-Fcitx5-theme 一键安装（获取安装源：$REPO_URL，ref=$REPO_REF）"
  if command -v git >/dev/null 2>&1; then
    if ! acquire_with_git; then
      echo "错误：无法获取安装源。" >&2
      echo "  可手动克隆仓库后在仓库目录运行 ./install.sh：" >&2
      echo "    git clone $DEFAULT_SSH_URL" >&2
      echo "    cd Proxima-Fcitx5-theme && ./install.sh" >&2
      exit 1
    fi
    SRC_ROOT=$SRC_DIR
  else
    if ! acquire_with_tarball; then
      exit 1
    fi
  fi
  if ! is_project_root "$SRC_ROOT"; then
    echo "错误：获取到的安装源无效（缺少 palette.json / src / dist）。" >&2
    exit 1
  fi
  if [ "$SRC_ROOT" = "$SRC_DIR" ]; then
    echo "安装源已就绪：$SRC_ROOT（$(git -C "$SRC_ROOT" rev-parse --short HEAD 2>/dev/null </dev/null || echo '未知版本')）"
  else
    echo "安装源已就绪：$SRC_ROOT"
  fi
fi

status=0
PYTHONPATH="$SRC_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m isoline_theme.installer "${installer_args[@]}" || status=$?

if [ "$status" -eq 0 ]; then
  case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *)
      echo "提示：$HOME/.local/bin 不在 PATH 中；可运行 ~/.local/bin/isoline-theme，或将其加入 shell 的 PATH。"
      ;;
  esac
fi
exit "$status"
