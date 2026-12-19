"""Path resolution for Proxima-Fcitx5-theme.

All paths are derived from the current user's environment. Nothing here writes
to system directories, and the user's home directory is never hard-coded.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

THEME_ID = "proxima-isoline"
APP_ID = "isoline-theme"
SERVICE_NAME = "isoline-theme"
VERSION = "1.0.0"
OWNER_MARK = "proxima-fcitx5-theme"
OWNER_FILENAME = ".isoline-theme-owner"


@dataclass(frozen=True)
class Paths:
    home: Path
    xdg_data_home: Path
    xdg_config_home: Path
    xdg_state_home: Path
    xdg_runtime_dir: Path
    repo_root: Path
    app_dir: Path
    bundle_dir: Path
    palette_file: Path
    variants_dir: Path
    manifest_file: Path
    theme_dir: Path
    theme_conf: Path
    fcitx_config: Path
    unit_dir: Path
    unit_file: Path
    bin_dir: Path
    launcher: Path
    state_dir: Path
    state_file: Path
    lock_file: Path
    runtime_dir: Path
    socket_file: Path
    backups_dir: Path
    install_record: Path

    @classmethod
    def from_env(
        cls,
        env: dict[str, str] | None = None,
        *,
        repo_root: Path | None = None,
        uid: int | None = None,
    ) -> "Paths":
        env = dict(os.environ if env is None else env)
        home = Path(env.get("HOME") or Path.home()).expanduser()
        data_home = Path(
            env.get("XDG_DATA_HOME") or (home / ".local" / "share")
        ).expanduser()
        config_home = Path(
            env.get("XDG_CONFIG_HOME") or (home / ".config")
        ).expanduser()
        state_home = Path(
            env.get("XDG_STATE_HOME") or (home / ".local" / "state")
        ).expanduser()
        if uid is None:
            uid = os.getuid()
        runtime = Path(
            env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
        ).expanduser()

        root = (
            Path(repo_root).resolve()
            if repo_root is not None
            else Path(__file__).resolve().parents[2]
        )
        app_dir = data_home / APP_ID
        theme_dir = data_home / "fcitx5" / "themes" / THEME_ID
        state_dir = state_home / APP_ID
        runtime_dir = runtime / APP_ID
        unit_dir = config_home / "systemd" / "user"
        bin_dir = home / ".local" / "bin"

        return cls(
            home=home,
            xdg_data_home=data_home,
            xdg_config_home=config_home,
            xdg_state_home=state_home,
            xdg_runtime_dir=runtime,
            repo_root=root,
            app_dir=app_dir,
            bundle_dir=root / "dist" / THEME_ID,
            palette_file=root / "palette.json",
            variants_dir=app_dir / "variants",
            manifest_file=app_dir / "manifest.json",
            theme_dir=theme_dir,
            theme_conf=theme_dir / "theme.conf",
            fcitx_config=config_home / "fcitx5" / "conf" / "classicui.conf",
            unit_dir=unit_dir,
            unit_file=unit_dir / f"{SERVICE_NAME}.service",
            bin_dir=bin_dir,
            launcher=bin_dir / APP_ID,
            state_dir=state_dir,
            state_file=state_dir / "state.json",
            lock_file=state_dir / "daemon.lock",
            runtime_dir=runtime_dir,
            socket_file=runtime_dir / "control.sock",
            backups_dir=state_dir / "backups",
            install_record=state_dir / "install.json",
        )

    def ensure_state_dirs(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass
        self.backups_dir.mkdir(parents=True, exist_ok=True, mode=0o700)


def require_non_root() -> None:
    if os.geteuid() == 0:
        raise RuntimeError(
            "请以普通桌面用户运行安装器；本项目只做用户级安装，拒绝以 root 运行。"
        )
