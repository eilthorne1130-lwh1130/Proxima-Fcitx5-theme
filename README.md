# Proxima-Fcitx5-theme

一套面向 Fcitx5 Classic UI 的原创深色主题：石墨底色、克制的内外收边与精细圆角；强调色每 60 秒在 **Sage → Glacier → Lavender → Amber → Rose** 之间自动轮换。

![最新实机截图：Rime 输入 wai 时的候选窗](docs/screenshots/live-latest.png)

> 最新实机截图（2026-12-19）：真实输入法候选窗，8px 真圆角、紧凑边距、无角块装饰。

![五种强调色设计预览](docs/preview.png)

> 上图是用实际生成的 PNG 素材按 Fcitx 九宫格规则合成的**设计预览**，不是截图。真实运行截图见下方与 [`docs/screenshots/`](docs/screenshots/)。

| Sage | Glacier | Lavender | Amber | Rose |
|---|---|---|---|---|
| ![Sage](docs/screenshots/live-sage.png) | ![Glacier](docs/screenshots/live-glacier.png) | ![Lavender](docs/screenshots/live-lavender.png) | ![Amber](docs/screenshots/live-amber.png) | ![Rose](docs/screenshots/live-rose.png) |

这些是早期 Arch + Niri + Fcitx5 5.1.25 会话中真实候选窗的裁剪图（由测试用 D-Bus 输入上下文触发，见“实时验证”）；截图已裁掉合成测试窗口被 Niri 添加的标题栏。长候选与组字中切换强调色的实机截图见 [`live-long-amber.png`](docs/screenshots/live-long-amber.png) 和 [`live-during-switch.png`](docs/screenshots/live-during-switch.png)。这些裁剪图摄于“左右收紧、移除角块图案”与真圆角定稿之前：配色与圆角半径与当前一致，最新外观（紧凑边距、无角块装饰的真圆角）以顶部最新实机截图、设计预览和下方规格为准。

## 设计规格

- **固定色**：面板 `#202A30`、深底 `#151D23`、边框 `#354943`、普通候选 `#D1DCD5`、编号 `#82958C`、辅助文字 `#849B91`、`#AFC2B8` 用于 `HighlightColor`（仅带标记片段）。
- **动态强调色**：Sage `#8ABFA3`、Glacier `#83B8D5`、Lavender `#C5A1D9`、Amber `#D9AA79`、Rose `#D58F99`。
- **圆角**：面板 **8px 真圆角**轮廓、选中候选 **5px**、小装饰 **2px**。初版 14/8/4px 在实机评审后收紧为 8/5/2px；面板圆角外侧保持透明，由合成器按圆角裁切，因此不会再出现“圆角下叠着一层直角深色块”。`palette.json` 为最终来源。
- **间距**：面板内容边距左右 **6px**、上下 **3px**；候选之间 **8px**（左右文字边距各 4px）；候选文字上下边距 3px；选中框内外扩与九宫格切片均为 5px；边框 1px；背景九宫格切片 12px。上下留白经过两轮收紧（初版上下 12px → 6px → 3px），左右留白再由 12px 收紧到 6px（外缘文字距面板 10px，选中高亮距边框 5px）；候选间距保持 8px，避免选中高亮挤压相邻候选。
- **装饰**：面板不含角块等高线弧、短刻度或顶部状态条（均已按评审意见移除）；除圆角边框与极淡内缘外为干净纯色，四角角块互为镜像，面板中心为纯色以保证九宫格拉伸无接缝、无色带。
- **不透明度**：面板主体、1px 边框、内缘与直边在 1x 与 @2x 下全部 `alpha=255`；只有 8px 圆角弧线外侧的小三角区域透明（Fcitx 弹窗表面始终是矩形，真圆角必须由角外透明实现）。选中高亮的 5px 圆角同样是透明 PNG，并叠在不透明面板之上。没有任何深色实心方角或半透明内缘。**若需要“全像素完全不透明”而非真圆角，只能回到方形外轮廓方案**（当前已按用户选择改为真圆角）。
- **文字层级**：候选编号为 88% 字号并使用低对比灰绿；当前候选使用强调色实心圆角背景与深色文字（五种强调色上对比度均 ≥ 6.67）。

完整设计取舍、字段映射和 Fcitx 机制见下文[设计说明](#设计说明)。

## 已实现的功能

- 原生 Fcitx5 Classic UI 主题 `proxima-isoline`，只使用 Fcitx 5.1.25 支持的 `theme.conf` 字段与 PNG 九宫格。主题包同时生成 1x 与 @2x 资源；为保证 fcitx5-gtk 的 GKeyFile 能解析 `theme.conf`，不写根级 `SupportedScale`，Fcitx 与 GTK 客户端当前使用 1x 资源（原因见设计说明）。
- 每 60 秒自动轮换五种强调色，顺序固定；长期运行由单个用户 systemd 服务保证，不使用 timer、不存在重复定时任务。
- 用户级安装：不写系统目录、不覆盖已有主题或命令、不修改系统级 Fcitx 配置。
- 配置保护：只编辑 `classicui.conf` 的 `Theme` 与 `DarkTheme` 两个键，保留注释、顺序和其他设置；首次安装保存完整备份与原始值。
- 切换不重启 Fcitx、不杀进程、不发送输入事件；只原子替换主题指针并调用 `ReloadAddonConfig("classicui")`。
- 完整的 `isoline-theme` 管理命令、中文帮助与错误提示、诊断命令、卸载脚本。
- 状态与主题文件崩溃一致：`theme.conf` 携带强调色标记，启动时自动对账；服务异常退出由 systemd 拉起。

## 环境与依赖

**已验证环境**：Arch Linux（滚动）、Niri 26.04、Wayland、输出缩放 1.2、Fcitx5 5.1.25、Classic UI、Rime 输入法、用户 systemd。

运行时依赖（均已存在于桌面系统，无需安装新包）：

- Python 3（仅标准库）；
- Fcitx5 与 Classic UI 插件；
- 用户级 systemd、`systemctl` 与 `busctl`（来自 systemd）；
- D-Bus 用户会话。

构建素材时才需要 Pillow；`dist/` 中已包含生成好的 PNG，普通安装不导入 Pillow。实时截图辅助工具另需 `gi`（PyGObject）与 `grim`，普通用户不需要它们。

主题**不捆绑字体**。实机截图使用系统当前字体解析结果（文泉驿正黑）；如果想获得更细腻的字形，可在 `fcitx5-configtool` 里自行调整 Classic UI 字体，本主题不会修改它。

## 安装

### 一键安装（推荐）

克隆仓库后执行根目录的 `install.sh`：

```bash
git clone git@github.com:eilthorne1130-lwh1130/Proxima-Fcitx5-theme.git
cd Proxima-Fcitx5-theme
./install.sh
```

无需 `sudo`，脚本拒绝以 root 运行；`./scripts/install.sh` 是兼容旧文档的入口，完全等同 `./install.sh`。

也可以在**不先克隆**的情况下通过管道运行 `install.sh`（仓库公开可匿名访问时可直接用 `curl`）：

```bash
curl -fsSL https://raw.githubusercontent.com/eilthorne1130-lwh1130/Proxima-Fcitx5-theme/main/install.sh | bash -s -- --help
curl -fsSL https://raw.githubusercontent.com/eilthorne1130-lwh1130/Proxima-Fcitx5-theme/main/install.sh | bash
```

管道模式会自动获取源码：默认先尝试 GitHub HTTPS，失败时自动改用 SSH 地址（需要本机已配置 SSH 密钥；私有仓库请用这种方式或上面的 `git clone`）；统一保存/更新在 `~/.local/share/proxima-fcitx5-theme`（可用 `--source-dir` 或 `PROXIMA_SRC_DIR` 修改），再次运行同一条命令即可拉取最新 `main` 并重装。未安装 `git` 时会回退到下载源码压缩包（需 `curl` 或 `wget`，且仓库可匿名访问）。源码地址、分支/标签分别可用 `--repo-url` / `PROXIMA_REPO_URL`、`--ref` / `PROXIMA_REPO_REF` 指定。

安装器会：

1. 校验 `dist/proxima-isoline/` 与 `palette.json` 的哈希、PNG 尺寸、引用和对比度；
2. 安装主题到 `~/.local/share/fcitx5/themes/proxima-isoline/`，程序与源码到 `~/.local/share/isoline-theme/`；
3. 备份原 `~/.config/fcitx5/conf/classicui.conf`，只把 `Theme` 与 `DarkTheme` 改成 `proxima-isoline`；
4. 安装命令软链接 `~/.local/bin/isoline-theme` 与用户单元 `~/.config/systemd/user/isoline-theme.service`；
5. 若 Fcitx 正在运行，调用定向重载；启用并启动轮换服务（首次安装从 Sage 开始）。

安装后检查：

```bash
~/.local/bin/isoline-theme doctor
~/.local/bin/isoline-theme status
```

如果 `~/.local/bin` 不在 `PATH` 中，请把下面一行加入 shell 配置，或直接使用完整路径：

```bash
export PATH="$HOME/.local/bin:$PATH"
```

常用安装选项（本地与管道模式通用，`./scripts/install.sh` 也接受）：

```bash
./install.sh --rebuild     # 用 Pillow 从 palette.json 重建素材后再安装
./install.sh --no-service  # 只装文件，不操作系统服务（调试/无 systemd）
./install.sh --no-reload   # 不通知正在运行的 Fcitx5
./install.sh --help        # 中文用法说明
```

安装器拒绝以 root 运行。重复执行安装是安全的更新操作：保留首次备份与原始 `Theme`/`DarkTheme` 值、保留当前强调色与暂停状态，并重启服务以加载新资源。如果同名主题目录、命令或单元不属于本项目，安装会中止，不会覆盖。

## 交给 Agent 自动部署（Prompt）

把下面的 Prompt 直接交给有终端权限的编码 Agent（如 Claude Code），即可让它在这台已安装 Fcitx5 Classic UI 的 Linux 桌面上自动完成部署、更新或诊断。Prompt 已内置本项目最重要的安全约束：

- 只以普通桌面用户操作，禁用 `sudo`/root，不写系统目录；
- 只触碰输入法相关文件，不修改 Niri、kitty、Rime 等其它配置；
- 不重启或杀死 Fcitx5，不伪造按键，不绕过主题机制；
- 遇到不属于本项目的同名目录/命令/单元立即停止并报告，不覆盖用户备份；
- 私有仓库需提前在本机配置有读取权限的 SSH 密钥（`ssh -T git@github.com` 成功），访问令牌只放在 Agent 环境变量中，不要写进 Prompt 或提交到仓库。

### Prompt A：首次安装 / 全量部署并验收

```text
请在这台 Linux 机器上部署 Proxima-Fcitx5-theme（Fcitx5 Classic UI 深色主题，强调色每 60 秒自动轮换）。

仓库地址：git@github.com:eilthorne1130-lwh1130/Proxima-Fcitx5-theme.git
（若 SSH 不可用但 HTTPS 可访问，可改用 https://github.com/eilthorne1130-lwh1130/Proxima-Fcitx5-theme.git）

请按以下步骤执行：
1. 以当前普通桌面用户操作，绝不使用 sudo/root，不写系统目录，不修改 Niri、kitty、Rime 等输入法以外的配置。
2. 检查环境：python3（≥3.9）、git、fcitx5、systemctl --user、busctl。缺 python3 时先报告，未经我同意不要安装系统包。
3. 将仓库克隆到 ~/.local/share/proxima-fcitx5-theme（若已存在且是同一仓库，则先 git fetch 到最新 main 并重置到远端提交），进入目录运行 ./install.sh。
   仅当 systemctl --user 不可用时改用 ./install.sh --no-service。
4. 运行以下检查并原样汇报输出：
   - ~/.local/bin/isoline-theme doctor（应全部为 [ OK ]）
   - ~/.local/bin/isoline-theme status（服务 active、已启用开机启动、显示当前强调色）
   - grep -E '^(Theme|DarkTheme)=' ~/.config/fcitx5/conf/classicui.conf（两个键都应为 proxima-isoline）
   - pgrep -a fcitx5（确认 Fcitx 仍在运行，不要重启或杀死它）
5. 若 Fcitx 当前 UI 不是 classicui，只报告问题并提示我在 fcitx5-configtool 手动切换，不要自动修改 UI。
6. 若发现同名主题目录、命令或 systemd 单元不属于本项目，立即停止并报告冲突，不要覆盖或删除任何已有文件。
7. 若安装失败：汇报完整报错、~/.local/bin/isoline-theme doctor 输出，以及 journalctl --user -u isoline-theme.service -n 50 --no-pager；不要删除 ~/.local/state/isoline-theme/backups 或手工篡改 classicui.conf。

完成后用中文汇报：安装路径、当前强调色、doctor 与 status 摘要、是否重启了服务、以及 Fcitx 是否保持运行。
```

### Prompt B：更新已安装版本

```text
请把本机已安装的 Proxima-Fcitx5-theme 更新到最新 main 并验证，不要使用 sudo/root，不要修改输入法以外的配置。

步骤：
1. 若 ~/.local/share/proxima-fcitx5-theme 是 Git 仓库，进入后运行 ./install.sh；若它不存在，先 git clone git@github.com:eilthorne1130-lwh1130/Proxima-Fcitx5-theme.git 到该目录再运行 ./install.sh。
   也可以在任意目录用管道方式运行手头的 install.sh（`bash -s -- < install.sh`，脚本不在仓库目录中时进入管道模式，会自动拉取/更新上述源码目录）。
2. 确认更新后 ~/.config/fcitx5/conf/classicui.conf 中除 Theme/DarkTheme 两行外的所有内容逐字节未变；~/.local/state/isoline-theme/backups/ 中的历史备份未被删除；Fcitx5 进程未被重启或杀死。
3. 运行 ~/.local/bin/isoline-theme doctor 与 ~/.local/bin/isoline-theme status，确认全部 [ OK ]、服务 active 且已启用、当前强调色为五种之一；汇报更新前后的强调色与服务 PID。
4. 如遇冲突或失败，停止并报告，不要覆盖不属于本项目的文件。
```

### Prompt C：只诊断不修改

```text
请只读诊断本机 Proxima-Fcitx5-theme 的状态，不要修改任何文件、配置或服务，也不要使用 sudo：
1. 运行 ~/.local/bin/isoline-theme doctor 与 ~/.local/bin/isoline-theme status；
2. 查看 systemctl --user status isoline-theme.service --no-pager 与 journalctl --user -u isoline-theme.service -n 80 --no-pager；
3. 检查 ~/.config/fcitx5/conf/classicui.conf 的 Theme/DarkTheme、~/.local/share/fcitx5/themes/proxima-isoline/theme.conf 中的 "# isoline-theme accent:" 标记，以及 /run/user/$(id -u)/isoline-theme/control.sock 是否存在；
4. 用中文给出根因分析与建议的修复命令，但先不要执行。不要改动 Niri/kitty/Rime 配置，不要建议通过重启 Fcitx 或伪造按键绕过主题限制。
```

## 日常使用

统一入口：`isoline-theme`（即 `~/.local/bin/isoline-theme`）。

| 命令 | 作用 |
|---|---|
| `isoline-theme status` | 查看当前颜色、下一颜色、是否暂停、下次切换秒数、上次应用结果与服务工作状态 |
| `isoline-theme list` | 列出五种颜色、顺序与当前选中项 |
| `isoline-theme start` | 启用并启动自动轮换；解除暂停，重新计时 60 秒 |
| `isoline-theme stop` | 停止自动轮换并禁用开机自启；保留当前颜色，仍可手动换色 |
| `isoline-theme pause` | 暂停自动轮换，冻结剩余时间（服务保持运行） |
| `isoline-theme resume` | 从暂停时的剩余时间继续 |
| `isoline-theme next` | 立即切换到下一种颜色，并把下一次计时重置为 60 秒（暂停时保持暂停） |
| `isoline-theme set <颜色>` | 立即切换到指定颜色；支持 id、英文名、中文名或 HEX，如 `set glacier`、`set 薰衣草紫` |
| `isoline-theme default` | 恢复默认 Sage 配色并重置循环；不改变暂停/运行状态 |
| `isoline-theme doctor` | 检查 Fcitx UI、主题安装、配置键、服务、控制 socket、D-Bus 与上次应用错误 |
| `isoline-theme --help` | 中文帮助 |

服务停止时，`next`、`set`、`default` 仍可直接工作（客户端会加锁写入主题指针并尝试定向重载 Fcitx）；`pause`/`resume` 需要运行中的服务。`stop` 与 `pause` 的区别：`stop` 停掉服务并禁用开机自启；`pause` 只冻结计时，`resume` 后从剩余时间继续。

日志：

```bash
journalctl --user -u isoline-theme.service -f
```

## 自动轮换如何工作

- 一个用户级服务 `isoline-theme.service`（`Type=simple`、`Restart=on-failure`、`WantedBy=default.target`）运行单实例守护进程。它使用 `flock` 防止重复进程，自己用单线程事件循环和一个单调时钟截止时间计时，**没有 systemd timer**。
- 五种强调色的 PNG 在安装时一次放入同一主题目录。轮换时只原子替换 `theme.conf` 的内容，使其指向下一组 `highlight-*.png` / `prev-*.png` / `next-*.png`，然后调用 `org.fcitx.Fcitx.Controller1.ReloadAddonConfig("classicui")`。
- 重载前会查询 `NameHasOwner("org.fcitx.Fcitx5")`，并给 `busctl` 加 `--auto-start=no`。本机存在 Fcitx 的 D-Bus 激活文件，这样可避免把已经退出的 Fcitx 意外拉起。
- 守护进程不依赖 Fcitx 进程或任何候选窗：面板关闭、Fcitx 退出或重启时轮换照常进行；Fcitx 下次启动直接读取磁盘上当前的 `theme.conf`。如果重载时 Fcitx 不在，会记为“已写入，等待 Fcitx 运行”，不会视为失败。
- 状态文件位于 `~/.local/state/isoline-theme/state.json`（0600，原子写入），包含当前颜色、暂停剩余时间、上次切换与应用结果。写入顺序为 `theme.conf → 重载 → 状态`；若进程在中间崩溃，下一次启动会用 `theme.conf` 中的 `# isoline-theme accent:` 标记对账。
- 服务异常退出由 systemd 重启；守护进程启动后等待完整 60 秒再切换，不补跑错过的周期。系统休眠使用单调时钟，不会在下一次唤醒时补切换。
- 轮换失败（例如 D-Bus 暂时不可用）只记录并等待下一周期重试，不会退出或干扰输入。

## 自定义

修改 `palette.json` 后重建：

```bash
PYTHONPATH=src python3 -m isoline_theme.theme_build
python3 tools/preview.py --scale 2
./scripts/install.sh --rebuild
```

或者直接 `./scripts/install.sh --rebuild`。构建器会校验：

- 五种强调色顺序与颜色格式；
- 普通文字、编号、注释、选中态在五种强调色上的对比度；
- 圆角与九宫格切片关系（切片必须不小于圆角）；
- `highlight_margin` 与 `highlight_slice` 必须相等（Classic UI 的 `[InputPanel/Highlight/Margin]` 同时决定切片和高亮外扩）；
- 配置引用的所有 PNG 存在，主题不含 `[AccentColorField]`。

修改 `rotation.order` 或 `accent` 名称时保持 id 唯一；`interval_seconds` 默认 60，可按需修改。若只想临时换色，用 `isoline-theme set`，无需改文件。

自定义主题需通过 `palette.json` 完成。不要直接编辑已安装的 `theme.conf`：它由轮换逻辑管理，下一次切换会覆盖它。

## 实时验证与自动化测试

自动化测试（63 项，不需要 Fcitx 运行或真实的 systemd 变更）：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

覆盖调色板与对比度、素材哈希/配置/引用、圆角与九宫格接缝、状态机与 60 秒顺序（假时钟）、暂停/恢复/重启对账、失败处理、单实例与跨进程 socket、CLI、配置键级编辑与备份、冲突拒绝、卸载恢复；以及 `install.sh` / `uninstall.sh` 的端到端脚本测试（本地仓库安装/更新/卸载、管道模式经 Git 克隆并更新、无 git 时压缩包回退、冲突目录拒绝覆盖、帮助与参数校验）。

实时 UI 辅助工具 `tools/live_panel.py` 创建一个临时 Fcitx D-Bus 输入上下文（不会修改配置，也不会向真实应用注入按键），激活 Rime 输入拼音、截图并在退出时还原 Fcitx 激活状态。它用于验证真实候选窗；合成测试窗口可能被 Niri 加上标题栏，截图会裁掉该标题栏，它不是主题内容：

```bash
python3 tools/live_panel.py --input nihao \
  --screenshot /tmp/proxima-full.png --crop docs/screenshots/live-sage.png
```

完整的实测记录、60 秒轮换日志、崩溃恢复、Fcitx 重启、卸载恢复与未验证项见下文[实测记录](#实测记录)。

## 故障排查

先运行：

```bash
isoline-theme doctor
journalctl --user -u isoline-theme.service -n 50 --no-pager
```

常见情况：

- **主题不显示，仍是旧主题**
  - 检查当前 UI：`busctl --user call org.fcitx.Fcitx5 /controller org.fcitx.Fcitx.Controller1 CurrentUI` 应返回 `s "classicui"`。如果使用 `kimpanel`（KDE Plasma 面板），本主题不会生效，请在 `fcitx5-configtool` 手动切换 UI——安装器不会擅自改 UI。
  - 检查 `~/.config/fcitx5/conf/classicui.conf` 的 `Theme` 与 `DarkTheme` 是否仍为 `proxima-isoline`；修改后执行 `isoline-theme set <当前颜色>` 或重启服务以重载。
  - GTK 应用（如 Zen/Firefox 等浏览器）由 `fcitx5-gtk` 的客户端候选窗绘制，读取同一份 `theme.conf` 与 PNG。`theme.conf` 必须从 `[Metadata]` 分组开始：如果开头有 `SupportedScale=2` 之类根级键，GLib `GKeyFile` 会拒绝整个文件并回退到 default 主题（此前浏览器输入框不随主题变化的原因，已修复）。若浏览器仍显示旧样式，重新打开该应用或重新触发一次候选窗即可。
- **颜色没有在切换瞬间变化**
  - 面板底色和边框按设计不变，只有选中候选、箭头与菜单选中项换色。
  - 已经打开且空闲的候选窗不会因重载立即重绘；继续输入或重新打开候选窗即可。输入内容不会丢失。
- **圆角外侧透出应用背景**
  - 这是真圆角的正常表现：Fcitx 弹窗表面是矩形，8px 圆角弧线外侧的小三角区域必须透明才能形成圆角轮廓；面板主体、文字区、边框和直边均完全不透明。若改为所有像素不透明，只能得到方形外轮廓/直角底块。
  - 看到圆角下还有直角深色块，说明应用或浏览器仍在使用旧版主题素材；重启该应用/浏览器或重新触发候选窗即可加载当前主题。
- **服务未运行 / 无法 `start`**
  - `systemctl --user status isoline-theme.service`；`systemctl --user daemon-reload` 后重试。
  - 确认运行在启用了用户 systemd 与 D-Bus 的会话中；`busctl --user list | grep fcitx` 应能看到 Fcitx。
  - 若日志提示 `systemctl` 或 `busctl` 缺失，需要安装 systemd 工具；纯手动换色仍可使用 `isoline-theme set/next`。
- **Fcitx 没运行，轮换是否还继续？**
  - 继续。主题文件与状态仍每 60 秒推进，但不会启动 Fcitx；Fcitx 下次启动直接读取当前 `theme.conf`。
- **截图/测试时出现白色标题栏**
  - 那是 `tools/live_panel.py` 的临时 D-Bus 输入上下文没有真实 Wayland 文本输入宿主，Fcitx 创建回退窗口后被 Niri 添加的窗口装饰，不属于主题。真实应用内使用输入法时面板是输入弹出层，没有这条标题栏；`docs/screenshots/` 已裁掉它。
- **安装失败或想恢复原主题**
  - 安装前若已成功修改配置，备份与原始值保存在 `~/.local/state/isoline-theme/install.json` 与 `backups/`。运行 `./uninstall.sh`（或 `./scripts/uninstall.sh`）会自动恢复仍指向本主题的 `Theme`/`DarkTheme`。
  - 安装器拒绝覆盖不属于本项目的同名主题、命令或 systemd 单元；先手动确认并移走冲突文件。
- **配置键被手动改过**
  - 卸载只会恢复当前值仍为 `proxima-isoline` 的键；用户后来改成其他主题的键不会被覆盖。

## 卸载

在仓库目录（或管道模式保留下来的 `~/.local/share/proxima-fcitx5-theme/`）执行：

```bash
./uninstall.sh
```

`./scripts/uninstall.sh` 是兼容旧入口，等同 `./uninstall.sh`。卸载脚本优先使用已安装到 `~/.local/share/isoline-theme/` 的程序离线卸载，不依赖源码。

卸载会先停止并禁用服务，在值仍属于本主题时恢复 `Theme`/`DarkTheme` 的原值并通知 Classic UI 重载，然后才删除主题目录、程序目录、命令软链接与 systemd 单元，避免 Fcitx 指向不存在的主题。备份文件默认保留（位于 `~/.local/state/isoline-theme/backups/`），旧的轮换状态会被清除，确保下次重新安装从默认 Sage 开始；需要连同备份与状态一起清理时：

```bash
./uninstall.sh --purge
```

管道模式的源码检出 `~/.local/share/proxima-fcitx5-theme/` 不会被卸载删除（便于再次安装/更新），不需要时可直接手动删除。

卸载后原始主题（本机为 `default` / `default-dark`）恢复生效。重复执行卸载是安全的。

## 已知限制

- **拼音不能单独着色**：Classic UI 5.1.25 的 `NormalColor` 同时用于普通候选与面板拼音；本主题把两者设为 `#D1DCD5`，`#AFC2B8` 用于 `HighlightColor`（带 `HighLight` 标记的片段）。没有修改 Rime 或编写自定义 Fcitx 插件。
- **静止候选窗延迟重绘**：`ReloadAddonConfig("classicui")` 不强制重绘已经打开且空闲的候选窗；下一次按键/候选更新或新打开窗口时使用新配色。没有通过重启 Fcitx 或伪造按键来规避。
- **GTK 客户端自绘候选窗**：GTK 应用（浏览器、终端外的多数 GTK 程序等）由 `fcitx5-gtk` 在应用进程内绘制候选窗。它通过 GLib `GKeyFile` 解析 `theme.conf`（要求文件以 `[section]` 开始，不能有根级键），只实现 `InputPanel` 主题子集，不使用 `SupportedScale`/`@2x`，也不处理 `Menu`/托盘。移除了根级 `SupportedScale` 后该路径可正常加载本主题；已确认运行中的 Zen 进程将文件监视指向 `proxima-isoline` 主题目录（即主题加载成功），未另做浏览器候选窗逐像素截图。
- **测试窗口标题栏**：只出现在合成 D-Bus 测试上下文，真实输入时不存在，不属于主题。
- **菜单与托盘**：配置与图标已提供且能通过加载校验，但未做逐项可见性验收。
- **Niri 窗口不透明度和输入法弹层**：Niri 26.04 在渲染 Fcitx 的 Wayland 输入法弹层（`zwp_input_popup_surface_v2`）时，会乘以所属应用窗口的 `window-rule` opacity。Niri 配置中 `kitty`（以及 `QQ`、`WeChat`）的 `opacity 0.85` 会让这些应用内的整个输入框以 85% 不透明度合成；主题面板主体与边框已完全不透明（仅圆角弧外侧透明），但客户端无法抵消合成器施加的 alpha。要在此类应用中让输入框完全不透明，必须修改 Niri/对应应用的窗口不透明度规则（例如去掉 kitty 的 `opacity 0.85` 并改用 kitty 自身的 `background_opacity 0.85`，或让 kitty 完全不透明）；本项目按用户要求只修改输入法相关文件，没有改动 `niri` 或 `kitty` 配置。
- **字体与 DPI**：不捆绑字体；实际只验证了 1.2 小数缩放，1x/1.5x/2x 仅做离线九宫格合成验证。由于移除了根级 `SupportedScale`，Fcitx 与 GTK 客户端当前使用 1x 素材。
- **版本与发行版**：实测环境是 Arch + Fcitx5 5.1.25 + Niri + Wayland；其他 Fcitx5 版本、X11、KDE 等未实机验证。
- **自动轮换依赖用户 systemd**：没有 systemd 时仍可用 `isoline-theme next/set/default` 手动换色，但无法后台定时轮换。
- **长期运行**：做了 10 分钟级连续运行验证；未做多天 soak。

## 设计说明

Proxima-Fcitx5-theme 的视觉语言来自等高线地图、精密仪器的刻度面板与石墨材质。目标是在 Fcitx5 Classic UI 有限的主题能力内，做出一套克制、清晰、有辨识度且能自动轮换强调色的输入法面板，而不是给默认皮肤换一组颜色。

### 视觉规则

- **石墨底色与真圆角**：面板主体使用完全不透明的 `#202A30`，边框 `#354943` 只有 1px，内侧加一条极淡的高光边缘。面板为真正的 8px 圆角轮廓：只有圆角弧线外侧的小三角区域透明，由合成器/客户端按 alpha 裁出圆角；面板内部、文字区、边框与直边全部 `alpha=255`。此前曾把四角填成不透明 `#151D23` 以避免透明，但会形成“圆角下叠着一层直角深色块”，已按用户最新选择改回真圆角。选中高亮的透明 5px 圆角只叠加在不透明面板之上，不会露出应用内容。
- **无角块装饰**：面板不再绘制右上角/左下角的等高线弧与短刻度，四角在 1x/@2x 下完全镜像；除 8px 圆角轮廓、1px 边框与极淡内缘外，背景为干净纯色，不绘制任何会进入或干扰文字区的图案。
- **强调色是“仪表状态”而非整块换肤**：强调色只出现在当前候选项背景与收边、翻页箭头、菜单选中项；面板底色与边框始终不变，所以每 60 秒轮换时不会出现整窗变色。
- **精细圆角**：初版按需求使用 14px / 8px / 4px；实机截图评审后由用户指定收紧为 **面板 8px / 选中框 5px / 小元素 2px**。九宫格切片边距同步收紧到面板 12px、选中框 5px（与选中圆角半径一致）。
- **上下与左右紧凑**：面板 `ContentMargin` 上下经过两轮收紧（初版 12px → 6px → 最终 **3px**），左右由 12px 收紧到 **6px**；`TextMargin` 上下为 **3px**、左右保持 4px；`Highlight/Margin` 与 `highlight_slice` 统一为 **5px**（不能小于选中圆角 5px，因为 Classic UI 用同一组值控制九宫格切片与高亮外扩）。与上一版相比，双行面板逻辑高度约 70→52px（1.2 缩放下约 84→62px）；外缘文字距面板左右边框由 16px 变为 10px（6+4），选中高亮左缘距边框 5px，面板整体宽度减少 12 逻辑 px；候选间距仍为 8px，选中高亮与相邻候选保留 3px 净空。高亮上下比文字区各外扩 5px，与面板外框仍保留 1px 内距，没有裁切或覆盖文字。
- **无顶部状态条、无角块图案**：初版在面板左上角有一条强调色状态条与圆点刻度，实机评审后按用户要求取消；顶部右侧/底部左侧的等高线弧与短刻度也已移除。当前面板只保留圆角边框与极淡内缘，四角角块在 1x/@2x 下互为镜像；备选状态条图片也不再生成或安装。
- **不包字体**：Classic UI 的字体属于 `classicui.conf`，主题只设置编号与注释字号倍率。实机验证使用系统默认 CJK 字体（文泉驿正黑）。

### 颜色系统

`palette.json` 是唯一颜色来源。`src/isoline_theme/theme_build.py` 在生成时校验对比度，任何低于阈值的组合都会让构建失败。

| 角色 | 颜色 | 用途 |
|---|---|---|
| panel | `#202A30` | 主面板背景 |
| deep | `#151D23` | 深色背景 / 选中候选文字 |
| border | `#354943` | 1px 面板边框 |
| candidate_text | `#D1DCD5` | 普通候选文字与面板拼音（见限制） |
| label_text | `#82958C` | 普通候选编号 |
| aux_text | `#849B91` | 注释等辅助文字 |
| preedit_text | `#AFC2B8` | `HighlightColor`（仅带标记片段） |
| selected_label_text | `#19252B` | 选中候选编号 |
| selected_aux_text | `#26363A` | 选中候选注释 |

强调色按固定顺序轮换：Sage `#8ABFA3` → Glacier `#83B8D5` → Lavender `#C5A1D9` → Amber `#D9AA79` → Rose `#D58F99` → Sage。

生成器检查的最小对比度（WCAG 对比度）：

- 普通候选/面板文字在石墨底色上：≥ 7.0（实测 10.39 / 7.83）。
- 编号、辅助文字：≥ 4.5（实测 4.62 / 4.93）。
- 选中候选深色文字在五种强调色上：≥ 6.5（Rose 最低 6.67）。
- 选中编号 / 注释：分别 ≥ 6.0 / 4.5。

#### 拼音颜色的取舍

Fcitx5 5.1.25 Classic UI 的 `InputPanelThemeConfig` 只有 `NormalColor` 同时用于预编辑拼音、普通候选文字和面板辅助文本，没有独立的拼音颜色字段。当前用户配置关闭了应用内 preedit，Rime 提交给面板的拼音不携带 `HighLight` 标记，因此 `HighlightColor` 也不能把面板拼音改成 `#AFC2B8`。

最终选择：`NormalColor=#D1DCD5` 保证候选词最清晰；`HighlightColor=#AFC2B8` 仅对主动带标记的文本片段生效。没有修改 Rime，也没有引入自定义 Fcitx 插件来绕过主题引擎限制。这一点在实机截图中可以直接看到：拼音与普通候选同为浅灰绿。

### 布局与 Fcitx 字段映射

| 视觉需求 | 实现字段 | 实际值 |
|---|---|---|
| 面板内容边距 | `[InputPanel/ContentMargin]` | 左右 6，上下 3（三轮收紧后的最终值） |
| 面板边框 1px | `[InputPanel/Background]` 图片烘焙 + 回退 `BorderWidth=1` | 1px `#354943` |
| 候选之间间距 8px | 每项 `[InputPanel/TextMargin]` 的左右边距相加 | 左右各 4 → 间距 8 |
| 候选文字上下留白与点击高度 | 同上 | 上下各 3 |
| 高亮内边距 5px | `[InputPanel/Highlight/Margin]` 同时决定九宫格切片与外扩 | 四边 5 |
| 防止选中点击区重叠 | `[InputPanel/Highlight/HighlightClickMargin]` | 四边 2 |
| 背景九宫格切片 12px | `[InputPanel/Background/Margin]` | 四边 12，≥ 面板圆角 8 |
| 高亮九宫格切片 5px | `[InputPanel/Highlight/Margin]` | 四边 5，= 选中圆角 5 |
| 面板真圆角 8px | 背景 PNG：8px 透明圆角轮廓 + 1px 圆角边框线 | 8px，切片 12px；角外透明，主体 alpha=255 |
| 选中圆角 5px | 高亮 PNG 透明圆角轮廓（叠加在不透明面板上） | 5px，切片 5px |

几个容易混淆的概念：

1. **背景九宫格边距** `[InputPanel/Background/Margin]` 只决定 PNG 的九块如何切分与拉伸；它不等于内容边距。
2. **内容边距** `[InputPanel/ContentMargin]` 是文字与面板边框之间的整体留白：左右 6px，上下 3px。初版四边均为 12px；第一次实机评审后上下收到 6px；用户反馈“上下宽太大了”后上下收到 3px（同时将 `TextMargin` 上下收到 3px）；用户反馈“两边的间隔太大了”后左右由 12px 收到 6px（`TextMargin` 左右保持 4px，候选间距仍为 8px）。现在外缘文字距左右边框 10px，选中高亮距边框 5px。
3. **文字边距** `[InputPanel/TextMargin]` 同时作用于上方拼音区和每个候选词，因此水平候选间距是左右值之和（4+4=8px）；上下各 3px 决定候选行高度与拼音行/候选行之间的间距。不把左右值降到 2 或 3，是因为高亮四边外扩 5px：间距 8px 时高亮与相邻候选仍有 3px 净空，间距 6px 只剩 1px。
4. **高亮边距** `[InputPanel/Highlight/Margin]` 在 Classic UI 中身兼两职：既是高亮图的九宫格切片，也是高亮相对候选文字向外扩展的宽度。也就是说，九宫格切片边距必须 ≥ 选中圆角 5px，且与外扩边距是同一组值；最终取 **5px**（正好等于圆角半径）。`palette.json` 用 `highlight_margin` 与 `highlight_slice` 两个名字表达时，构建器强制二者相等，避免预览和真实渲染不一致。
5. 高亮左右各外扩 5px，而候选文字间距为 8px，所以选中框边缘与相邻候选之间有 3px 净空。点击区通过 `HighlightClickMargin=2` 向内缩，避免相邻候选的点击区域重叠。
6. **真圆角与不透明度的取舍**：Fcitx 的 Wayland 输入弹层/GTK 候选窗表面始终是矩形，主题只能通过 PNG 的 alpha 控制轮廓。因此“8px 圆角且角外透明”与“全像素完全不透明（外轮廓必为方形）”不可兼得。当前按用户最新选择采用**真圆角**：只有 8px 圆角弧线外侧的小三角区域透明，面板主体、边框、内缘与直边全部 `alpha=255`；不再使用深色实心角块，所以不会出现“圆角下叠着一层直角”。选中高亮仍是透明圆角 PNG，但只绘制在不透明面板之上。

### 素材与生成

`dist/proxima-isoline/` 是已生成的主题包，共 43 个文件：42 个主题文件（36 个 PNG、`theme.conf` 与 5 份变体配置，清单 `files` 记录这 42 项）加上 `manifest.json` 本身：

- `panel.png` / `panel@2x.png`：64×64 逻辑像素的 9-slice 背景；只有纯色填充、8px 真圆角边框与极淡内缘，没有等高线、短刻度或其他角块装饰；中心区域完全平坦，四角角块互为镜像。
- `highlight-<accent>.png` / `@2x`：40×40 的 9-slice 选中背景；强调色填充，1px 暗收边 + 内侧淡高光。
- `prev-<accent>.png` / `next-<accent>.png` / `@2x`：14×18 细线箭头。
- `menu-check.png` / `menu-arrow.png` / `@2x`：菜单勾选与子菜单图标。
- `theme.conf` 与 `variants/theme-<accent>.conf`：五份配置只有强调色相关引用和颜色不同，其余内容完全一致。
- `manifest.json`：调色板 SHA-256、每个文件的 SHA-256、像素/逻辑尺寸、轮换顺序与间隔。

生成流程使用 Pillow 以 8× 超采样绘制再缩回目标尺寸，同时输出 1x 和 @2x。所有图像是 PNG，不依赖 SVG 解码。

**GKeyFile 兼容性（浏览器/GTK 客户端）**：`theme.conf` 必须以 `[Metadata]` 等分组开头，不能出现 `SupportedScale=2` 这类根级键。Fcitx 自身的 INI 解析器接受根级键，但 `fcitx5-gtk` 的客户端候选窗用 GLib `GKeyFile` 读取同一份 `theme.conf`；GKeyFile 遇到第一个分组前的键会拒绝整个文件，导致 GTK 应用回退到 default 主题（这正是浏览器输入框不随主题变化的原因）。因此 `theme.conf` 不写 `SupportedScale`，构建器同时校验根级键必须为空。Fcitx 与 GTK 客户端当前都使用 1x PNG；@2x 文件仍随包生成并校验，但当前未被启用。

构建结束会校验：

- PNG 可解码、尺寸和 @2x 关系正确；
- 面板与选中高亮在 1x 和 @2x 下都只有四个圆角方块（边长等于各自圆角半径）内允许透明/抗锯齿像素：面板角外像素接近完全透明（极端角点 alpha ≤ 20），圆角弧线平滑，圆角内侧与整个主体全部 `alpha=255`；中心块为纯色（避免拉伸色带/接缝）；面板直边和 1px 边框也全部 `alpha=255`；
- 面板与选中高亮都不含不透明深色方角底块；半透明内缘必须先合成到独立图层再叠加，不能直接用 Pillow 在 RGBA 上替换 alpha 的绘制方式（旧版曾因此产生 alpha 169/224 的半透明孔）；
- 面板边框颜色正确；
- 所有主题配置引用的文件存在，颜色与 `palette.json` 一致；
- 主题配置不含 `[AccentColorField]`，避免桌面强调色覆盖轮换；
- 对比度阈值。

自动化测试 `test_panel_corners_are_clean_and_symmetric` 另外断言：面板四角角块在 1x/@2x 下完全镜像对称，且角块内没有高于边框/内缘的亮色装饰像素，防止角块等高线、短刻度或其他图案回归（构建器本身只校验上述 alpha 几何、核心不透明、边框颜色、引用与对比度）。

### 切换机制

所有五套强调色素材一次安装到同一个主题目录 `~/.local/share/fcitx5/themes/proxima-isoline/`。轮换时：

1. 将 `variants/theme-<accent>.conf` 内容原子写入主题目录的 `theme.conf`（同目录临时文件 + fsync + rename，带 `# isoline-theme accent: <id>` 标记）。
2. 先向 `org.freedesktop.DBus` 查询 `NameHasOwner(org.fcitx.Fcitx5)`。本机存在 D-Bus 激活文件，直接调用未运行的 Fcitx 会把它意外拉起来；查询与后续调用都带 `--auto-start=no`。
3. 仅在 Fcitx 正在运行时调用 `org.fcitx.Fcitx.Controller1.ReloadAddonConfig("classicui")`。它只执行 Classic UI 的 `reloadConfig()`，重新读取 `classicui.conf` 与 `theme.conf`/PNG，不重载核心配置、Rime 或输入上下文。
4. 提交状态文件。

`apply_accent()` 不重启 Fcitx、不发送键盘事件，也不写用户 `classicui.conf`。真正换色只替换一个指向完整变体的配置文件，因此不会出现新旧强调色图片混用。

### Classic UI 限制与设计边界

- 静止打开且空闲的候选窗不会因重载立即重绘；下一次按键、候选更新或重新打开时才用新主题。活跃组字时重载不会丢字（见测试报告）。
- 由 GTK 客户端绘制的候选面板（`fcitx5-gtk` 的客户端候选窗）同样读取 `~/.config/fcitx5/conf/classicui.conf` 与主题目录的 `theme.conf`/PNG，并用 `GFileMonitor` 监视配置与 `theme.conf`；它只实现 `InputPanel` 子集、不支持 `@2x`/`SupportedScale` 与 `Menu`。`theme.conf` 的任何根级键都会导致其回退 default 主题，因此构建器禁止根级键；浏览器等 GTK 应用的输入框现在会使用本主题的 1x 素材、紧凑垂直边距与真圆角。
- **Niri 窗口不透明度**：Niri 26.04（v26.04 `src/layout/tile.rs` 的 `render_popups`）渲染 IME popup 时会将所属窗口的 `window-rule opacity` 乘以弹层 alpha；`kitty` 的 `opacity 0.85` 会让整个 Fcitx 输入框以 85% 不透明度合成，面板主体 PNG 即使 `alpha=255` 也无法覆盖。此问题只能通过修改 Niri 或对应应用的窗口不透明度规则解决，不属于主题/Fcitx 可修复范围。
- 装饰只能通过九宫格背景、固定 overlay（现已禁用）和图片按钮实现，无法像自绘 UI 一样任意定位图形元素。
- 菜单与托盘样式与主面板同源，但未做逐项视觉验收。
- 不捆绑字体；字重与字形由用户 `classicui.conf` 的 `Font` 决定。

## 实测记录

- 项目：Proxima-Fcitx5-theme 1.0.0
- 测试日期：2026-12-19（Asia/Shanghai）
- 结论摘要：主题在 Fcitx5 5.1.25 + Niri + Wayland 会话中真实加载，五种强调色按 60 秒顺序自动轮换；暂停/恢复、手动切换、崩溃拉起、Fcitx 退出期间继续轮换、重启后恢复、组字中重载不丢字均已实测。后续按用户反馈将圆角收紧为 8/5/2px、取消顶部状态条，修复面板边框/选中高亮内缘的半透明绘制，并把上下留白从初版 12px 收紧到 6px。因用户反馈四角外侧透明，曾按用户选择将四角填成不透明深色 `#151D23`；随后用户看到“圆角下还有一层直角”并反馈“上下宽太大”，明确选择**真圆角（透明角）**：已移除深色实心角填充，恢复真正 8px 圆角轮廓（仅圆角弧外侧透明，面板主体/边框/直边全部 `alpha=255`），并再次收紧上下留白（`ContentMargin` 上下 6→3、`TextMargin` 上下 6→3、`Highlight/Margin` 与切片 6→5，双行面板逻辑高度约 70→52px，1.2 缩放下预计约 84→62px）。最新一轮按用户反馈“两边的间隔太大了”将 `ContentMargin` 左右 12→6px（候选间距仍为 8px），并移除右上角/左下角的等高线弧与短刻度；面板四角角块在 1x/@2x 下完全镜像，外缘文字距边框 10px、选中高亮距边框 5px，整体宽度减少 12 逻辑 px。浏览器等 GTK 应用输入框不随主题变化的根因是 `theme.conf` 根级 `SupportedScale=2` 被 GLib `GKeyFile` 拒绝并回退 default 主题；已移除根级键、重新生成/安装并验证 GTK 客户端可解析且运行中的 Zen 已监视本主题目录。kitty 中整个输入框透明定位为 Niri 26.04 将 kitty 的窗口 `opacity 0.85` 乘到 Fcitx 的 IME popup 上；按用户“不要更改输入法以外文件”的要求未修改 Niri/kitty 配置，主题侧无法覆盖合成器 alpha。未验证项集中在其他 DPI、其他 Fcitx/桌面版本、菜单外观和多天运行，详见第 6 节。根目录一键安装脚本 `install.sh` 与卸载脚本 `uninstall.sh`（支持本地仓库与管道远程/压缩包回退）已实现，经 63 项自动化测试和本机真实更新、卸载、全新安装验证，记录见第 5 节。

### 1. 测试环境

| 项目 | 值 |
|---|---|
| 发行版 / 内核 | Arch Linux rolling / Linux 7.3.9-arch1-1 |
| 桌面 / 协议 | Niri 26.04 / Wayland |
| 输出缩放 | 1.2（1600×900 逻辑，1920×1080 物理） |
| Fcitx5 | 5.1.25-1，Classic UI（`CurrentUI = classicui`） |
| 输入法 | Rime（`fcitx5-rime` 5.1.17-1），默认输入法 `rime` |
| 原主题配置 | `Theme=default`，`DarkTheme=default-dark`，`UseDarkTheme=False`，`Font="Sans 10"`，`PreeditEnabledByDefault=False` |
| 字体解析 | `Sans:lang=zh-cn` → 文泉驿正黑（主题未修改字体） |
| 工具 | Python 3.14、Pillow 13.0.0（仅测试/构建）、PyGObject 3.58.2、grim、busctl/systemctl（用户 systemd） |

未安装任何系统包，未写入 `/usr` 或系统级 Fcitx 目录。

### 2. 自动化测试

命令：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

结果：**63 项全部通过**（约 3.8 秒，无失败）。测试不依赖真实 Fcitx 会话，也不改动用户配置。

| 测试文件 | 覆盖内容 |
|---|---|
| `test_palette_theme.py` | 调色板固定色/顺序/对比度；配置错误拒绝；42 个素材文件哈希与引用；五份变体仅强调色不同；PNG 真圆角、边框、中心纯色；面板与高亮仅在圆角角块内允许透明像素，主体/边框/直边与非角区域 `alpha=255`（1x/@2x），极端角点接近全透明，无深色实心方角；面板四角角块在 1x/@2x 完全镜像且无亮色角块装饰（右上/左下等高线与短刻度移除回归）；九宫格角块不拉伸、接缝无透明孔洞；1x/1.2x/1.5x/2x 离线合成；@2x 尺寸；`theme.conf` 根级键拒绝（保障 fcitx5-gtk GKeyFile 兼容） |
| `test_engine.py` | 假时钟下精确 60 秒轮换与完整顺序/回绕；错过周期只前进一次；暂停冻结剩余时间、重启后恢复、恢复后继续；手动命令重置计时；失败时颜色不回退/不丢失；启动时按 `theme.conf` 标记对账；损坏状态隔离；0600 权限 |
| `test_installer.py` | 配置逐行编辑保留注释/顺序/CRLF/重复键；缺失键添加与卸载删除；首次安装备份；重复安装保留首次备份与当前强调色；外来主题/命令/单元拒绝覆盖；卸载只恢复仍属于本主题的键；`--purge`；卸载后重新安装从 Sage 开始；文件锁互斥；无守护进程时直接切换 |
| `test_daemon.py` | 真实子进程守护进程与 Unix socket；status/pause/resume/next/set/default；非法命令；第二个守护进程退出且只有一个进程；重启保留颜色与暂停状态；Fcitx 不存在时 `deferred` 且**从不调用 ReloadAddonConfig**；正常 SIGTERM 清理 socket |
| `test_cli.py` | 中文帮助/版本/无参数帮助；`set` 支持 id、英文、中文、HEX；无效颜色与错误码；停止状态下手动换色；`pause` 在服务停止时的提示；`doctor` 无 Fcitx 时可用；内部 `daemon` 入口拒绝额外参数 |
| `test_one_click.py` | 一键脚本端到端：本地仓库 `./install.sh` 安装/更新/卸载（含 `scripts/` 兼容入口）、管道模式经 Git 克隆与更新、非本项目目录与 Git 仓库拒绝覆盖、无 git 时压缩包回退与临时目录清理、`--help`/未知选项/未安装时卸载为空操作 |

几何与对比度关键实测（生成时断言）：

- 面板圆角 8px、选中圆角 5px、小元素 2px；背景切片 12px、高亮切片与高亮外扩均为 5px（等于选中圆角半径）。面板内容边距左右 6px、上下 3px；候选文字左右 4px、上下 3px（候选间距 8px）；高亮四边外扩 5px。
- 普通候选/面板底色对比度 10.39；面板文字/编号 4.62；辅助文字 4.93；选中深色文字在五种强调色上最低为 Rose 的 6.67，满足阈值。
- 九宫格在 80×52、300×120、720×360 逻辑尺寸及 2x 物理尺寸下四角与源图逐像素一致，内部无透明孔洞；1.2/1.5/2.0 小数/整数缩放的离线合成无接缝。
- 面板与选中高亮均为真圆角：仅四个圆角半径大小的角块内允许透明/抗锯齿像素，面板极端角点 `alpha<=20`，主体、1px 边框、内缘、直边与非角区域全部 `alpha=255`（1x 与 @2x 均逐像素校验）；中心拉伸块为纯色 `#202A30`（避免色带/接缝）。旧的深色实心角填充已移除，因此不再存在“圆角下叠一层直角”的方角底块。旧版因 Pillow 在 RGBA 上直接绘制半透明内缘而出现边框 alpha 169/224 等半透明孔，已通过独立图层 `alpha_composite` 修复，并由构建器与测试共同回归检查。
- 面板角块装饰已移除：`panel.png` 与 `panel@2x.png` 的四个 12px 逻辑角块互为精确镜像（比较差异为空），角块内不透明像素的最大 RGB 通道 1x 为 70、@2x 为 81（边框/内缘抗锯齿，无亮色短刻度）；`palette.json` 中仅用于旧等高线的 `contour` 颜色键已删除。
- 布局公式（Classic UI/GTK 相同）：双行面板逻辑高度 = 2×字体高度 + 2×ContentMargin 上下 + 4×TextMargin 上下。按旧实机测得字体高度约 16.8px 计算，上一版（Content 6 / Text 6）约 69.7px，1.2 缩放约 84px；当前版本（Content 3 / Text 3）约 51.7px，1.2 缩放约 62px。单行最小逻辑高度约 16.8+2×3+2×3≈28.8px，仍大于背景 9-slice 上下切片之和 24px，不会压缩失真。
- 横向布局：外缘文字距面板左右边框 = `ContentMargin.h + TextMargin.h`，由 12+4=16px 减为 6+4=10px；高亮左缘距边框 = `ContentMargin.h + TextMargin.h - Highlight/Margin.h`，由 11px 减为 5px；每侧内容边距减少 6px，面板宽度相应减少 12 逻辑 px（1.2 缩放下约 14 物理 px）。候选间距保持 `2×TextMargin.h=8px`，高亮外扩 5px 后与相邻候选仍有 3px 净空。
- `theme.conf` 不包含任何根级键（从 `[Metadata]` 开始），校验器会拒绝根级 `SupportedScale=2`；`dist` 中 `theme.conf` 与五份变体均可被 GLib `GKeyFile` 成功解析（实测 `g_key_file_load_from_file` 全部 OK）。因此 Fcitx 与 fcitx5-gtk 都使用 1x PNG，@2x 文件仍生成并校验但当前未启用。
- `highlight_margin` 与 `highlight_slice` 必须相等的约束已加入校验（Fcitx 用 `[InputPanel/Highlight/Margin]` 同时控制切片与外扩）。

### 3. 真实 UI 与视觉验证

#### 方法

`tools/live_panel.py` 通过 `org.freedesktop.portal.Fcitx` 创建临时输入上下文（`display=wayland:`、capability `0x60`），设置光标矩形并 `FocusIn`，将 Fcitx 切换到 Rime 后用 `ProcessKeyEvent` 发送真实 keysym；用 `grim` 截取真实屏幕，按面板底色连通域定位并裁剪面板；结束时 `FocusOut`、`DestroyIC` 并还原 Fcitx 的激活状态。

说明：临时 D-Bus 输入上下文没有真实 Wayland 文本输入宿主，Fcitx 会创建回退窗口，Niri 给它加了白色标题栏；**标题栏不是主题内容**，裁剪图已去掉。真实应用中的输入法面板是输入弹出层，没有该标题栏。面板像素与布局由 Classic UI 真实渲染。

#### 结果

| 检查项 | 结果 | 证据 |
|---|---|---|
| 主题正常加载 | 通过 | 实机面板底色为 `#202A30`（每张裁剪图中 21,481–21,482 个精确像素），边框为 `#354943`（378 个精确像素） |
| 拼音显示 | 通过 | `nihao` 显示为 `ni hao`，位于候选上方、左对齐；5/5 按键被 Rime 处理 |
| 中文候选与提交 | 通过 | 出现 `1 你好`、`2 拟好` 等 5 个候选；按空格提交首选后，输入上下文信号 `CommitString` 收到 `"你好"` |
| 当前候选高亮 | 通过 | 首选“你好”使用强调色实心 5px 圆角背景、深色文字与编号；五种强调色实测中心像素与配置 HEX 完全一致 |
| 五种颜色 | 通过 | 裁剪图主强调色像素计数（±1）：Sage 1009、Glacier 984、Lavender 981、Amber 982、Rose 981；JPEG/色彩管理未偏移 |
| 14/8/4 初版 → 最终圆角 | 按评审调整 | 初版截图后用户反馈“圆角太大”，最终采用 **8/5/2px**；重建素材并重新截图确认 |
| 顶部状态条 | 按评审取消 | 初版左上强调色条/圆点/刻度已移除；`theme.conf` 不再有 `Overlay`，安装目录不再含 indicator 图片 |
| 面板主体/边框不透明 | 通过（PNG + 历史实机） | 重建后 1x/@2x 面板与高亮非角区域全部 alpha=255；此前在较亮的 Steam 窗口上方触发真实候选窗（Sage）时，面板上方背景像素约为 `(80,89,85)`，而面板顶边第一行像素为 `(53,72,67)`（不透明 `#354943`），其下两行内缘 `(41,55,57)`/`(39,51,57)` 是边框与面板的内缘混合，再下一行起为精确 `#202A30`；没有背景色透出。该实机证据采集自四角实心版本；当前真圆角版本的主体/边框绘制路径相同，仅圆角弧外侧按设计透明 |
| 圆角下出现“一层直角” | 已修复（PNG + 生成校验 + 预览） | 用户反馈圆角周边有问题、圆角下还有一层直角：根因是上一版按“完全实心不透明”选择将四角填成 `#151D23` 深色方形角块，圆角线位于其上形成双层观感。用户确认改为**真圆角**：已移除深色角填充，恢复 8px 圆角轮廓；面板 1x/@2x 仅圆角角块内允许透明（极端角点 alpha=0，弧线抗锯齿），主体、文字区、1px 边框与直边全部 alpha=255，不再有方角底块。`docs/preview.png` 已用最终素材重新生成；随后用户提供了最终外观的真实候选窗截图 `docs/screenshots/live-latest.png`（Rime 输入 `wai`） |
| 面板四角实心深色（历史方案） | 已按用户反馈取消 | 用户此前反馈看到面板四个圆角外侧透明并选择“圆角填实心深色”；当时面板 PNG 全部像素 alpha=255、四角为 `#151D23`，实机在 Steam 上方（背景约 `(70,75,78)`）验证角块不透明。该方案随后被用户指出“圆角下还有一层直角”，已由上一行的真圆角方案取代 |
| 浏览器/GTK 应用输入框不随主题变化 | 已修复（配置解析 + 进程验证） | 根因：`theme.conf` 以根级 `SupportedScale=2` 开头；Fcitx 自身 INI 解析器接受根级键，但 fcitx5-gtk 客户端候选窗使用的 GLib `GKeyFile` 报 “Key file does not start with a group” 并拒绝整个文件，GTK 应用回退到 default 主题（default 主题位于系统 XDG 数据目录，回退路径为 `fcitx5/themes/default/theme.conf`）。修复：移除根级键、构建器/测试强制根级为空；重建后 `dist` 的 6 份配置全部通过 `GKeyFile` 解析。15:48 安装后检查运行中的 Zen 进程（PID 3007）`inotify` 监视：已监视 `~/.local/share/fcitx5/themes/proxima-isoline` 目录（GLib 对 `theme.conf` 的文件监视实际落在其父目录 inode 5249106），说明 GTK 模块已成功加载本主题而非回退 default。另用独立 GLib 脚本验证原子替换 `theme.conf` 会产生被其回调接受的 `created` 事件，可驱动后续重载。未另做浏览器候选窗逐像素截图 |
| kitty 中整个输入框 85% 透明 | 原因已定位；按用户约束未修改 Niri/kitty | `kitty.conf` 注释写明透明由 Niri 处理（`background_opacity 1.0`），Niri `config.kdl` 给 `app-id=^kitty$` 设了 `opacity 0.85`。Niri 26.04 源码 `src/layout/tile.rs::render_inner` 把 `win_alpha` 传入 `window.render_popups`，`src/window/mapped.rs::render_popups` 对 `PopupKind::InputMethod` 使用 `alpha * 1.0`；Fcitx Wayland 输入框通过 `zwp_input_popup_surface_v2` 属于 kitty 窗口，所以整块输入框按 85% 合成，面板主体即使 `alpha=255` 也无法抵消。用户明确要求不修改输入法外的文件（包括 kitty/Niri 配置），故未改；客户端无法覆盖合成器 alpha |
| 上下留白收紧 | 已按两轮评审调整 | 第一轮用户反馈“上下太高了”：`[InputPanel/ContentMargin]` 由四边 12 改为左右 12、上下 6，`[InputPanel/TextMargin]` 上下保持 6；实机测得面板填充高度 92→78 物理 px（1.2 缩放，含边框约 84px）。第二轮用户反馈“上下宽太大了”：`ContentMargin` 上下 6→3、`TextMargin` 上下 6→3、`Highlight/Margin` 与九宫格切片 6→5；按 Classic UI/GTK 同一布局公式计算，双行面板逻辑高度约 70→52px，1.2 缩放下约 84→62px（缩小约 26%）；单行高度约 29px，仍大于背景九宫格上下切片 24px。高亮完整收在面板内（上下各留 1px 内距），无裁切；`docs/preview.png` 已更新 |
| 左右留白与角块图案 | 已按用户反馈调整（PNG + 配置 + 测试 + 预览） | 用户反馈“两边的间隔太大了”，并要求去掉右上角、左下角的图案。已将 `[InputPanel/ContentMargin]` 左右由 12 改为 6（上下仍 3）；`[InputPanel/TextMargin]` 左右保持 4，候选间距仍 8px、高亮与相邻候选保留 3px 净空。外缘文字距边框 16→10px，选中高亮距边框 11→5px，面板整体窄 12 逻辑 px。移除了顶部右侧与底部左侧角块内的三道等高线弧和顶部右侧三条短刻度，以及不再使用的 `contour` 调色板键；面板仅保留纯色、8px 圆角边框与极淡内缘，1x/@2x 四角角块逐像素镜像一致。63 项测试通过，`docs/preview.png` 已按新素材重生成（871×1195） |
| 长拼音/长候选不溢出 | 通过 | 输入 `zhonghuarenmingongheguo`（23/23 按键），面板 857px 物理宽，长候选完整显示，无裁切、无溢出，翻页箭头保留 |
| 多候选/翻页提示 | 通过 | 5 个横排候选 + 右箭头；`nihao` 页同时显示灰色不可用左箭头与高亮右箭头 |
| 画面无接缝/拉伸变形 | 通过（离线 + 实机目视） | 圆角 PNG 切片测试通过；实机四角与边框连续，无可见接缝 |
| 组字中重载不丢字 | 通过 | 输入 `nihao`（5/5）→ 执行 `isoline-theme next`（Sage→Glacier）→ 继续输入 `ma`（2/2）；截图显示预编辑完整保留为 `ni hao ma`，候选更新，新的 Glacier 高亮生效 |
| 面板关闭时轮换继续 | 通过 | 长时间 soak 期间无候选窗打开，仍按 60 秒推进（见第 4 节日志） |
| 真实物理键盘 + 普通应用人工输入 | **未验证** | 自动化测试通过 D-Bus 输入上下文与 Rime 完成；没有使用真实键盘在普通窗口里人工逐字验收 |
| 其他 DPI 实机 | **未验证** | 仅 1.2 实机；1x/1.2x/1.5x/2x 的九宫格几何由离线测试覆盖 |
| 菜单/托盘外观 | **未验证** | 菜单配置与 PNG 图标通过加载校验，未实际打开菜单逐项目检 |

#### 截图

- 最新实机截图：[`live-latest.png`](docs/screenshots/live-latest.png)（用户提供的真实候选窗截图：Rime 输入 `wai`，8px 真圆角与紧凑边距）
- 五色面板：[`live-sage.png`](docs/screenshots/live-sage.png)、[`live-glacier.png`](docs/screenshots/live-glacier.png)、[`live-lavender.png`](docs/screenshots/live-lavender.png)、[`live-amber.png`](docs/screenshots/live-amber.png)、[`live-rose.png`](docs/screenshots/live-rose.png)
- 长输入与长候选：[`live-long-amber.png`](docs/screenshots/live-long-amber.png)
- 组字中切换颜色：[`live-during-switch.png`](docs/screenshots/live-during-switch.png)
- Fcitx 重启后读取当前配色：[`live-after-restart.png`](docs/screenshots/live-after-restart.png)
- 设计预览（非截图）：[`preview.png`](docs/preview.png)（已用最新素材重新生成：面板真实 8px 透明圆角、左右与上下更紧凑、无角块装饰；标题栏宽度也已按文字实际宽度修正）
- 说明：五色、长输入、组字中切换与重启后的截图摄于圆角收紧之后、真圆角/上下二次收紧/左右收紧与去角块图案之前；配色与圆角半径与当前一致。最新外观以 `live-latest.png`、`preview.png` 和生成素材为准。

### 4. 动态功能与稳定性

#### 60 秒轮换

在 10 分钟 soak 窗口内，服务自 2026-12-19 11:42:09.758 起连续运行。日志摘录（`journalctl --user -u isoline-theme.service`）：

```text
11:42:09.758 启动 accent=glacier paused=False interval=60s apply=applied
11:43:09.816 轮换 → lavender：applied
11:44:09.843 轮换 → amber：applied
11:45:09.834 轮换 → rose：applied
11:46:09.855 轮换 → sage：deferred（Fcitx5 当前未运行；theme.conf 已更新）
11:47:09.866 轮换 → glacier：applied
11:48:09.895 轮换 → lavender：applied
11:49:09.941 轮换 → amber：applied
11:50:10.017 轮换 → rose：applied
11:51:10.073 轮换 → sage：applied
11:52:10.071 轮换 → glacier：applied
```

顺序严格为 Sage → Glacier → Lavender → Amber → Rose → Sage。相邻切换间隔约 59.99–60.08 秒，偏差来自定时器唤醒和一次重载耗时，没有累计漂移跳变或补跑。`deferred` 说明 Fcitx 停止时仍更新主题文件且不视为失败。

**10 分钟持续运行**：从 11:42:09.758 观察到 11:52:25（10 分 15 秒），共 10 次自动切换，完整走过两轮五色循环。相邻间隔分别为 60.058、60.027、59.991、60.021、60.011、60.029、60.046、60.076、60.056、59.998 秒（最小 59.991、最大 60.076、平均 60.031 秒）。期间没有手工换色/暂停去重置计时；守护进程始终只有 1 个（PID 30183），`list-timers` 中没有任何 `isoline` timer，RSS 在运行 6 分 22 秒与 10 分 15 秒时均为 23,364 KB。日志只包含启动、轮换、一次 Fcitx 不在时的 deferred 和重载结果，无错误循环或重启。

#### 功能验收

| 场景 | 实测结果 |
|---|---|
| 暂停 / 恢复 | 实测暂停后 `remaining_seconds=23`，保持暂停跨越数分钟与一次服务重启，剩余时间仍为 23 秒；`resume` 报告“将在 23 秒后切换”；`start_fresh` 恢复为完整 60 秒。暂停状态下手动 `set`/`next` 不会解除暂停或改变剩余时间（自动化 + 实机状态检查） |
| 暂停后到点实际切换 | 由假时钟引擎测试覆盖（39.9 秒不切、40.0 秒切换）；实机 `resume` 后立即暂停，未单独等待到点 |
| `next` / `set` / `default` | 实机逐一执行；`set` 支持 `rose`、`冰蓝`、`琥珀`、`Rose`、`#8ABFA3`；`default` 回到 Sage 且保持暂停状态 |
| `stop` 后手动换色 | 实机 `stop` 后服务 `inactive`、`disabled`；`set glacier` 直接写入并重载成功；`start` 后重新启用、解除暂停并从 Glacier 开始完整 60 秒 |
| 重复任务/进程 | soak 期间 `pgrep` 只有 1 个守护进程；`systemctl --user list-timers` 无 `isoline` timer；第二个守护进程启动会立即退出 |
| 异常退出恢复 | 对 PID 30166 执行 `kill -9`（11:42:06）；systemd 在 11:42:09.758 拉起 PID 30183，accent 仍为 `glacier`，倒计时重置为 60 秒，状态与主题一致 |
| Fcitx 退出期间轮换 | 停止前为 Rose；`fcitx5-remote -e` 后进程为空；等待 68 秒后状态变为 Sage（11:46:09 `deferred`），期间 `pgrep fcitx5` 始终为空，证明守护进程没有通过 D-Bus 激活 Fcitx |
| Fcitx 重启后恢复 | Fcitx 退出 68 秒期间从 Rose 切到 Sage，重启（PID 31526）后 11:47:09 的周期切换为 Glacier 成功应用。另在暂停服务后把主题设为 Sage，退出并用 `fcitx5 -d` 重启 Fcitx（PID 32761），不触发任何重载即打开面板，`live-after-restart.png` 显示直接加载了当前 Sage 配色；随后 `resume` 继续计时 |
| 面板关闭时轮换 | soak 全程无候选窗，日志照常按 60 秒推进 |
| 主题配置不被轮换修改 | 安装后 `classicui.conf` 的 `Theme`/`DarkTheme` 始终为 `proxima-isoline`，轮换只写主题目录的 `theme.conf` |

### 5. 安装、卸载与配置保护

- 首次安装：`./scripts/install.sh` 成功；备份 `~/.local/state/isoline-theme/backups/classicui.conf.20261219-112932.bak`。`diff -u` 证明只有 `Theme=default → proxima-isoline` 与 `DarkTheme=default-dark → proxima-isoline` 两行改变，其余注释与设置逐字节保留。
- 原主题 `/usr/share/fcitx5/themes/default` 与 `default-dark` 保持不动；安装器、轮换代码与服务从未写入 Rime 配置或数据目录；无系统目录改动。输入测试由 Rime 正常处理，可能按 Rime 自身机制记录词频，不属于本项目写入。
- 首次安装时发现 systemd 单元对 `WorkingDirectory` 加引号导致路径不被识别；已移除该字段并重新安装，当前单元 `active`、`enabled`，`ExecStart` 指向用户目录。
- 重复安装（更新素材/代码）保留同一备份文件与首次原始值、保留当前强调色和暂停状态；修复单元语法后实机安装/重复安装 4 次均成功。评审调整圆角与取消顶部状态条后再次更新成功。
- 冲突保护由自动化测试覆盖：外来同名主题目录、命令、systemd 单元均拒绝覆盖；配置符号链接拒绝修改；root 运行被拒绝。
- **实机卸载**：运行 `./scripts/uninstall.sh` 成功输出恢复路径；服务变为 `inactive`，单元被移除（`is-enabled` 显示 `not-found`），主题目录、程序目录、命令软链接与单元均不存在。`classicui.conf` 恢复为 `Theme=default`、`DarkTheme=default-dark`，与原始备份逐字节一致（`cmp` 通过）。Fcitx 保持运行（`fcitx5-remote --check` 返回 0）。备份与 `daemon.lock` 保留，`state.json` 被清除。
- **卸载后重新安装**：再次运行 `./scripts/install.sh` 成功，当前强调色从默认 Sage 开始（没有继承卸载前的 Glacier），生成新备份 `classicui.conf.20261219-115258.bak`，原值仍正确记录为 `default` / `default-dark`，服务重新 `active`/`enabled`，`doctor` 全部通过。
- **最终状态**：11:55:39 再次执行安装以同步最新代码与 README，服务保持 `active`/`enabled`、未暂停；随后 11:56:39 正常切换到 Lavender，交付时主题处于自动轮换运行中。
- **不透明修复后更新**：12:08:25–12:08:26 重新运行 `./scripts/install.sh` 同步新的 `panel*.png`、`highlight-*.png`、生成器、测试与文档；安装保留当前强调色（Amber）与备份，服务重启后 `active`/`enabled`，`doctor` 全部 `[ OK ]`。12:13:31 再次安装同步 README 与源码（保留当时的 Lavender、备份与原配置值）；核对安装目录：36 个 PNG、5 个强调色变体配置与已安装 `manifest.json` 的哈希均与 `dist` 一致，`theme.conf` 等于当前强调色变体，主题目录无多余或缺失文件，源码与 README 与仓库同步。实机在 Steam 窗口上方触发候选窗确认面板边框/内缘不再半透明。
- **上下留白收紧后更新**：12:18:03 安装 `content_margin_v=6` 的新配置与素材（保留 Glacier），实机在 Steam 窗口上方触发候选窗，测得面板填充高度由 92 减至 78 物理像素（1.2 缩放，含边框整体约 84px），高亮完整、无裁切，顶/底边框仍为不透明 `#354943`。12:19:52 最终安装以同步文档与源码（保留 Lavender），服务保持 `active`/`enabled`，58 项测试全部通过；重新核对 36 个 PNG、5 个变体与 `manifest.json` 哈希一致性及 `theme.conf` 当前变体，无缺失或多余文件。
- **四角实心化后更新**：15:28:23 安装“圆角填实心深色”版本（保留 Sage）；实机在 Steam 窗口上方（背景约 `(70,75,78)`）触发候选窗，面板左上角 `(426,345)` 起为精确 `(21,29,35)` 不透明深色角块，背景没有混入，整体高度仍约 84px（1.2 缩放），边框与面板内部仍为 `#354943` / `#202A30`。15:29:51 最终安装同步本次 README、设计说明与源码（保留 Glacier），58 项测试全部通过，服务 `active`/`enabled`；核对 36 个 PNG、5 个强调色变体配置与已安装 `manifest.json` 哈希均与 `dist` 一致，`theme.conf` 等于当前强调色变体，主题目录无多余或缺失文件。
- **GTK/浏览器配置兼容修复**：15:48:10 安装移除根级 `SupportedScale=2` 后的配置与源码（保留 Rose），`dist` 的 `theme.conf` 与五份变体均通过 GLib `GKeyFile` 解析；安装器重写 `classicui.conf` 触发 GTK 模块重新加载，运行中的 Zen（PID 3007）`inotify` 监视其后包含 `~/.local/share/fcitx5/themes/proxima-isoline` 目录（回退 default 时会监视 default 主题路径）。15:55:39 最终安装同步最终 README、设计说明与源码（保留 Glacier），58 项测试全部通过，服务 `active`/`enabled`；安装后 `theme.conf` 无根级键、GKeyFile 解析正常，36 PNG + 5 变体 + `manifest.json` 哈希与 `dist` 一致，源码/README/调色板与仓库同步；未改动 `~/.config/niri/config.kdl`、`~/.config/kitty/kitty.conf` 或任何非输入法文件。
- **真圆角与上下二次收紧**：16:15:01 重新生成 `dist` 并安装最终版素材与配置（`ContentMargin` 左右 12/上下 3、`TextMargin` 左右 4/上下 3、`Highlight/Margin` 与 `highlight_slice` 5、圆角 8/5/2）。已移除四角深色实心填充，面板改为真 8px 圆角：1x/@2x 面板与高亮只在圆角角块内透明/抗锯齿，主体、边框、内缘与直边全部 `alpha=255`；`docs/preview.png` 用最终素材重新生成。58 项测试全部通过；`doctor` 全部 `[ OK ]`，服务 `active`/`enabled`；安装后核对 36 PNG、5 变体与 `manifest.json` 哈希与 `dist` 一致，`theme.conf` 为当前强调色变体，源码/README/调色板与仓库同步；Zen（PID 3007）的 `inotify` 仍监视本主题目录（inode 5249106）。`~/.config/niri/config.kdl`（mtime 2026-12-19 10:27:57）与 `~/.config/kitty/kitty.conf`（mtime 2026-07-29 19:07:50）未改动；`classicui.conf` 仍仅 `Theme`/`DarkTheme` 两键为本主题。
- **左右收紧与移除角块图案**：16:25:51 重新生成 `dist` 并安装（`ContentMargin` 左右 12→6、上下 3；`TextMargin` 左右 4、上下 3；`Highlight/Margin` 与 `highlight_slice` 5）。移除右上角/左下角的等高线弧与顶部右侧短刻度及不再使用的 `contour` 调色板键；`panel.png`/`panel@2x.png` 四角角块精确镜像、无亮色装饰像素。59 项测试全部通过（约 3.0 秒）；`doctor` 全部 `[ OK ]`，服务 `active`/`enabled`（重启后新 PID 83346，`accent=sage`）；安装后核对 36 PNG、5 变体、`manifest.json`、源码、README、palette 与 `dist`/仓库一致，`theme.conf` 为当前强调色变体，6 份配置 GLib GKeyFile 解析全部 OK；Zen（PID 3007）inotify 仍监视主题目录 inode 5249106。`docs/preview.png` 更新为 871×1195。`~/.config/niri/config.kdl`（mtime_ns 1797647277836578314）与 `~/.config/kitty/kitty.conf`（mtime_ns 1785323270086685238）未改动；对原始备份的 diff 仍只有 `classicui.conf` 的 `Theme`/`DarkTheme` 两行变化。本轮未重拍实机截图。
- **文档复核与同步重装**：独立复核确认代码与素材无缺陷，发现两处文档表述问题，已修正：`dist/proxima-isoline/` 实际为 43 个文件（42 个主题文件 + `manifest.json`），以及四角镜像/无亮色装饰由测试 `test_panel_corners_are_clean_and_symmetric` 断言而非构建器。16:38:02 重新安装以同步修正后的 README（保留当前 Lavender，服务 `active`/`enabled`，新 PID 88747）；核对 README、`manifest.json`、5 变体与 36 PNG 和仓库/`dist` 一致，`theme.conf` 等于当前 Lavender 变体（`dist/theme.conf` 是默认 Sage 模板），`doctor` 全部 `[ OK ]`，Zen inotify 仍监视主题目录，niri/kitty mtime 未变。
- **一键安装脚本与实测（2026-12-19 17:00–17:03）**：新增根目录 `install.sh`（本地仓库直接安装 / 管道远程安装两用：默认 HTTPS，失败自动回退 SSH；已存在受管检出时 `git fetch --depth 1` 更新；无 git 时用 curl/wget + tar 回退并清理临时目录）与 `uninstall.sh`（优先使用已安装程序离线卸载），`scripts/install.sh`、`scripts/uninstall.sh` 改为兼容入口；安装器补充捕获 `BundleError`/`PaletteError`/root 保护错误并给出友好中文提示，卸载时 `daemon-reload` 失败改为记录提示而非中断。17:00:57 在实机运行 `./install.sh` 更新现有安装：返回 0，保留首次备份与原值（`default`/`default-dark`），当前 Rose 配色保留，服务 PID 88747→96928，`doctor` 全部 `[ OK ]`，`classicui.conf` 哈希不变，Fcitx PID 32761 保持运行并收到 Classic UI 重载；41 个图片/变体文件与 `manifest.json` 哈希与 `dist` 一致。17:01:59 实机运行 `./uninstall.sh`：服务 inactive/not-found，主题/程序/命令/单元移除，`classicui.conf` 恢复 `Theme=default`、`DarkTheme=default-dark`，备份保留、Fcitx 未重启；随即再次运行 `./install.sh` 全新安装成功（新备份 `classicui.conf.20261219-170159.bak`，从 Sage 开始，服务 active/enabled，PID 97287，`doctor` 全部 `[ OK ]`）。17:02:07 `isoline-theme next` 切到 Glacier 并通知 Fcitx 重载；17:03:07 守护进程自动轮换到 Lavender 且 `applied`，证实更新/重装后 60 秒轮换正常。文档按用户要求合并为单一 `README.md`，新增最新实机截图 `docs/screenshots/live-latest.png` 与“交给 Agent 自动部署（Prompt）”一节。

### 6. 已知限制与未验证项

**主题引擎限制（已在“设计规格”与“设计说明”中说明）**

1. Classic UI 5.1.25 的 `NormalColor` 同时控制面板拼音与普通候选文字。本主题让两者共用 `#D1DCD5`；`#AFC2B8` 用于带 `HighLight` 标记的片段。没有修改 Rime 或加入自定义 Fcitx 插件。
2. 已打开且空闲的候选窗不会因定向重载立即重绘；下一次按键/候选变化或重开时生效。输入不丢失。没有用重启 Fcitx 或伪造输入绕过。
3. 由 GTK 客户端自行绘制的候选面板（`fcitx5-gtk`）只实现 `InputPanel` 子集，不支持 `@2x`/`SupportedScale` 和 `Menu`；它使用 GKeyFile，要求 `theme.conf` 根级无键。已移除此前的根级 `SupportedScale=2`，现在可加载本主题（1x 资源），但浏览器候选窗外观未另做逐像素截图。
4. 菜单/托盘样式未做可见性验收。
5. 字体未捆绑；截图字形取决于系统字体。
6. 高亮右缘与下一候选仅 3px 净空（5px 内边距 vs 8px 候选间距的算术结果）；点击区已用 2px 收缩避免重叠。
7. **真圆角与完全不透明的取舍**：Fcitx 弹窗表面始终是矩形，主题只能靠 PNG alpha 决定轮廓；“8px 真圆角（角外透明）”与“所有像素不透明（外轮廓必为方形）”不可兼得。当前按用户最新选择采用**真圆角**：仅 8px 圆角弧外侧的小三角区域透明，面板主体、边框、内缘与直边全部 `alpha=255`，不再有深色实心直角底块。此前按“完全不透明”要求填实的深色角块方案已取消。
8. **Niri 窗口不透明度会作用于 IME 弹层**：Niri 26.04 将所属应用窗口的 `window-rule opacity` 乘到 Fcitx 的 `zwp_input_popup_surface_v2` 上。kitty 的 `opacity 0.85` 使 kitty 内整个输入框以 85% 不透明度显示；QQ/WeChat 的同类规则也会如此。该效果在合成器侧，主题/Fcitx 无法消除；按用户要求未修改 Niri 或 kitty 配置。若允许修改桌面配置，可将 kitty 的 Niri `opacity 0.85` 移除并在 `kitty.conf` 用 `background_opacity 0.85`（仅背景透明），或让 kitty 保持不透明。
9. 为兼容 fcitx5-gtk 的 GKeyFile，`theme.conf` 不写根级 `SupportedScale`，因此 Fcitx Classic UI 与 GTK 客户端目前都使用 1x 资源；在 1.2 缩放屏幕上仍清晰可用，真正 2x HiDPI 未验证。

**未实机验证**

- 真实物理键盘在普通应用中逐字输入；使用临时 D-Bus 输入上下文 + Rime key event 验证。
- 1x / 1.5x / 2x 实际显示效果（仅离线九宫格合成验证；1.2 已实机验证；当前配置使用 1x 素材）。
- 浏览器/GTK 客户端候选窗的逐像素截图与人工输入（已通过 GKeyFile 解析、Zen inotify 监视主题目录确认加载；未单独对浏览器候选窗截图）。
- kitty 中完全不透明的输入框（在用户禁止修改 kitty/Niri 配置的条件下无法绕过 Niri 的窗口 opacity 继承；未做进一步修改）。
- X11、KDE Plasma、kimpanel UI、其他 Fcitx5 版本、非 Arch 发行版。
- 没有 systemd 的环境下自动轮换（手动命令可用）。
- 多天连续运行（本次为 10 分钟级 soak）。
- 多显示器、热插拔与混合 DPI。
- 真实系统休眠/唤醒后的行为（设计上使用单调时钟，不补切换）。

### 7. 测试结论

在目标环境中，Proxima-Fcitx5-theme 已作为真实 Fcitx5 Classic UI 主题加载，五种强调色按指定顺序以 60 秒间隔自动轮换；暂停/恢复、手动操作、服务崩溃恢复、Fcitx 停止与重启恢复、组字过程中重载不丢字均通过实测；面板恢复真正的 8px 圆角（仅圆角弧外侧透明，主体、边框、内缘与直边完全不透明，无深色实心直角底块）；上下留白经过两轮收紧，最终 `ContentMargin` 上下 3px、`TextMargin` 上下 3px、高亮切片/外扩 5px，双行面板逻辑高度约 52px（1.2 缩放下约 62px，较上一版约 84px 明显更紧凑）；左右留白随后由 12px 收紧至 6px（候选间距仍 8px），并移除右上角/左下角等高线弧与短刻度，面板四角角块在 1x/@2x 逐像素镜像，外缘文字距边框 10px、面板宽度减少 12 逻辑 px；生成校验、63 项测试与离线预览通过且无裁切；`theme.conf` 已改为 GKeyFile 兼容格式（无根级键），修复了浏览器等 fcitx5-gtk 客户端回退 default 主题的问题。kitty 中整个输入框透明已定位为 Niri 窗口 opacity 继承，因用户要求不改动输入法以外的文件而未修改，属已说明的环境限制。用户原配置和主题得到保护。根目录 `install.sh`/`uninstall.sh` 一键脚本及管道远程安装/回退已通过 63 项自动化测试、沙箱与实机（更新、卸载、全新安装、手动 `next` 与 60 秒自动轮换）验证。未验证项如上，均未在文档或结论中宣称已验证。

## 项目结构

```text
palette.json                 颜色、圆角、间距、轮换顺序与间隔的唯一来源
src/isoline_theme/           仅标准库的运行时、生成器与安装器
  palette.py                 调色板、对比度与约束校验
  theme_build.py             Pillow 素材生成与静态几何校验
  bundle.py                  清单与 INI 子集解析、哈希与原子写
  apply.py                   原子替换 theme.conf + 防激活的定向 D-Bus 重载
  engine.py                  可注入时钟的轮换状态机
  daemon.py                  单定时器循环、Unix socket 与信号处理
  client.py                  IPC 与无守护进程时的加锁直写
  cli.py                     isoline-theme 命令
  installer.py               安装/卸载、键级配置编辑、备份与冲突保护
  service.py                 用户 systemd 单元与 systemctl 封装
  state.py / lock.py / paths.py
dist/proxima-isoline/        已生成且校验通过的 42 个主题文件 + manifest.json（共 43 个文件）
bin/isoline-theme            命令入口
install.sh                   一键安装脚本（本地仓库 / 管道远程两用）
uninstall.sh                 一键卸载脚本（优先使用已安装程序，离线可用）
scripts/install.sh           兼容入口，等同根目录 install.sh
scripts/uninstall.sh         兼容入口，等同根目录 uninstall.sh
tools/preview.py             设计预览合成
tools/live_panel.py          实时 Fcitx D-Bus 输入上下文截图辅助
tests/                       63 项自动化测试（含一键脚本端到端测试）
docs/preview.png             五色设计预览（由实际生成的素材合成）
docs/screenshots/            真实面板截图（live-latest.png 为最新实机截图）
```

## 许可

代码与素材由本项目原创生成，使用 MIT 许可；详见 `LICENSE`。
