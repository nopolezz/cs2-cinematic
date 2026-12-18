# CS2 Cinematic

用 Codex 把一份 CS2 Demo 剪成 **1080p、120 fps 的单回合集锦**。你描述高光、确认分镜，Codex 负责定位事件、设计运镜、离线录制、剪辑和质检。

[下载完整项目 ZIP](https://github.com/nopolezz/cs2-cinematic/archive/refs/heads/main.zip) · [MIT 许可](LICENSE) · v0.12.0 · Windows 10/11 x64

## 第一次使用

### 1. 打开项目，检查环境

准备好 Codex、Steam 和 CS2。将 ZIP 完整解压到可写的英文路径，例如 `D:\CS2Cine`。用 Codex 打开包含 `Start.cmd` 的那一层目录，保留隐藏文件夹 `.agents`。

在 Codex 里发送以下消息。

```text
使用 $cs2-cinematic 初始化剪辑环境。先检查已有工具和磁盘空间，列出缺少的组件。等我同意后再安装并复检。暂时不要启动游戏。
```

项目不捆绑第三方软件。Codex 会优先复用已有工具，经你同意后在项目内补齐 Python、HLAE、FFmpeg 和 Demo 解析环境。默认精修需要支持 OpenCL 的显卡和驱动。

### 2. 放入 Demo，描述高光

将解压后的 `.dem` 放进 `.local/demos/`，或直接告诉 Codex 文件路径。把示例中的文件名、回合和高光经过换成自己的。选手 ID 和时间点可选，无需查 Tick。

```text
使用 $cs2-cinematic 分析 match.dem 第九回合。我绕到 B 门偷袭一人，随后在 B 通连杀四人。
请先给出高光定位、分镜、运镜和选手卡面设计，等我反馈。
```

### 3. 确认分镜，开始制作

先看初案，用自己的话提意见。例如「绕后用第三人称，连续四杀保留第一人称，卡面用黑银色」。没有改动也可以直接说「按你的建议出终版」。

终版会列出每个镜头的时长、画面、切点、动画和录制范围。**确认终版并授权本次录制后**，Codex 才会启动 HLAE 和 CS2 回放。录制前请登录 Steam 并退出 CS2，录制期间不要操作游戏或切换账号。

### 4. 查看成片

打开 `.local/exports/` 下本次生成的文件夹，播放 **`highlight.mp4`**。同目录的 `timeline.json` 记录剪辑时间线，`qc.json` 记录帧率、解码和音画同步检查。每次导出都保留旧版。

成片保留游戏原声和原生击杀信息。目前每次制作一个回合，配乐、多回合拼接和投稿由你自行完成。

> **仅限本地离线 Demo。** 每条录制前会备份相关游戏配置，退出后恢复并核对。如遇中断，请保留原项目和 `.local`，关闭 CS2，告诉 Codex「检查上次录制留下的设置，先给我看恢复范围」。

## 自定义风格

| 想调整的内容 | 可以这样告诉 Codex |
| --- | --- |
| 运镜 | 闪光弹落地时用低机位，让敌人和闪光弹同框。 |
| 入场动画 | 先居中显示 1v3，再从左下角引入选手 ID。 |
| 选手卡面 | 用我的中文 ID，菱形里放我提供的透明 PNG 队标。 |
| 学习参考片 | 学习 `D:\Clips\reference.mp4`，重点看第二段卡面的入场节奏。 |

默认采用 [Cinematic Pro](.agents/skills/cs2-cinematic/references/cinematic-pro.json) 风格和 Cinematic V3 精修。可以单独学习参考视频，无需启动游戏。卡面配色、入场节奏和残局动画时点可直接复用，运镜、转场和调色会结合新 Demo 调整。

个人风格库默认保存在项目同级的 `CS2-Styles/`，可单独备份。详见[风格学习与复用](.agents/skills/cs2-cinematic/references/learning.md)。

## 进阶用法与排错

以下操作均可交给 Codex。手动运行命令时，在项目根目录打开 PowerShell，替换示例文件名和编号。使用项目专用 Python 时，将 `python` 换成 `.\.local\python312\python.exe`。

<details>
<summary><strong>手动操作入口和文件位置</strong></summary>

| 入口 | 操作 | 结果 |
| --- | --- | --- |
| `Start.cmd` | 双击检查环境并初始化 | `.local/report.md` |
| `Install.cmd` | 双击，按 Y 补齐缺失组件，按 N 取消 | 安装后自动复检 |
| `Guard.cmd` | 退出 CS2 后双击 | 在副本演练配置恢复，有待处理会话时只预览 |
| `Demo.cmd` | 拖入 `.dem`，选择选手和回合。只建索引时直接回车跳过选手 | `.local/plans/` |
| `Edit.cmd` | 素材录齐后拖入本次 `plan.json` | `.local/exports/` 下的新成片 |

拖放和命令行直接执行相应步骤。希望先讨论设计、修改分镜时，请使用 Codex 对话。

</details>

<details>
<summary><strong>工具版本、磁盘空间和离线安装</strong></summary>

完整下载约 240 MB，建议为工具预留 2 GiB。录制空间按每批素材估算，渲染另需约每秒成片 0.41 GiB 加 1 GiB。初始化不启动游戏，不修改系统 PATH、执行策略或已有 Python 环境。

| 组件 | 版本与来源 | 校验 |
| --- | --- | --- |
| Python x64 | [3.12.10 · NuGet](https://www.nuget.org/packages/python/3.12.10) | SHA-512、venv、SSL |
| HLAE | [2.193.2 · advancedfx](https://github.com/advancedfx/advancedfx/releases/tag/v2.193.2) | SHA-256、Source 2 组件 |
| FFmpeg 和 FFprobe | [9.1 · Gyan](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) | SHA-256、H.264 和 AAC 编解码 |
| demoparser2 及依赖 | [0.42.2 · PyPI](https://pypi.org/project/demoparser2/0.42.2/) | 版本、SHA-256、依赖和导入检查 |

环境检查支持 64 位 Python 3.10 及以上，新建解析环境使用 3.12 x64。安装用到 Windows PowerShell、curl、tar 和 certutil。剪辑及动画还需 NumPy 和 64 位 .NET Framework C# 编译器。

**离线安装**　将缺少的安装包放在以下位置，运行 `.\Install.cmd --offline`，按 Y 确认。校验失败时请检查来源与版本。已验证的组件可以复用。

```text
packages/
├── python.3.12.10.nupkg
├── hlae_2_193_2.zip
├── ffmpeg-9.1-essentials_build.zip
└── wheels/    按 parser-win312.lock 准备 Windows x64 CPython 3.12 依赖包
```

**已安装但未识别**　把实际路径告诉 Codex，或在 `.local/paths.json` 里只填写需要覆盖的项。`steam` 指向 Steam 根目录，`cs2` 指向包含 `game` 的游戏根目录。

```json
{
  "ffmpeg_bin": "E:/Tools/ffmpeg/bin",
  "hlae": "E:/Tools/HLAE",
  "parser_python": "E:/MyEditor/venv/Scripts/python.exe"
}
```

</details>

<details>
<summary><strong>定位选手、回合和时间范围</strong></summary>

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/demo.py "match.dem" --player "Example" --round 3 --card "My ID" --mode demo --at 03:00
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/demo.py "match.dem" --player "Example" --round 5 --mode left --start 01:26 --end 01:10
```

- `--player` 使用游戏昵称，`--card` 单独设置卡面 ID。昵称优先精确匹配，带空格前缀的短名须唯一。重名用 SteamID64，重赛用 `--freeze-tick`。
- `--at` 只提示位置，保留全回合。单独指定 `--start` 取前后各 10 秒，配合 `--end` 在区间两侧各留 3 秒。
- 时间使用 `分:秒`。`--mode` 可选 `elapsed`（冻结结束后经过）、`left`（下包前倒计时）、`plant`（下包后经过）或 `demo`（整场估算时间）。

打开 `.local/plans/本次目录/index.html` 查看选手、回合、击杀和下包信息。选定选手与回合后，`plan.html` 展示分镜、机位和空间估算。脚本读取同目录的 `index.json` 和 `plan.json`。

计划优先保留第一人称击杀，第三人称提供补充角度。多个分镜可共用一条素材，采集总时长与成片时长会有差异。缺少冻结结束或回合结束记录、断线、重赛及特殊模式可能需要人工核对。

</details>

<details>
<summary><strong>预演机位、单条试录和批量采集</strong></summary>

以下两条命令分别用于批量预演和单条预检，均不启动游戏。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/batch.py ".local/plans/本次目录/plan.json" "D:/Demos/match.dem"
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/capture.py ".local/plans/本次目录/plan.json" "D:/Demos/match.dem" --shot S03
```

**选择机位**　打开 `.local/batches/批次编号/index.html` 查看轨迹和朝向。绿色区域表示视场。第三人称机位中，0 为推荐，1 和 2 为备选。程序会尝试读取本机地图的 v36 导航网格，缺失时按人物轨迹和构图选位。墙体遮挡、穿模和手部动作仍需看实拍预览。

- `S` 表示单个分镜，`T` 表示含前后余量的整条素材。批量命令追加 `--select S03 S04` 或 `--select T01 T02`，两类编号分开使用。
- 第三人称可追加 `--camera "机位.json"`，多个机位重复传入。文件包含计划的 `sha256`、分镜号 `shot` 和关键帧数组 `keys`。每帧包含递增的 `tick`、位置 `xyz`、注视点 `look_at`、视场角 `fov`，可选 `roll`。第一人称不可覆盖机位。

**开始采集**　核对选手、镜头编号和磁盘空间，明确授权后在原命令追加 `--record`。批量实录必须指定 `--select`。支持 64 Tick、1080p、240 或 480 fps，单条最长 60 秒，片头需预留至少 380 Tick。已有 HLAE 应指向同一套 FFmpeg。

**检查素材**　每条结果保存在 `.local/takes/本次目录/`。`preview.mp4` 为 120 fps 预览，`capture.json` 记录采集检查，`raw/take0000/` 保留原始 `video.mp4` 和 `audio.wav`。预览采用近似快门，最终调色在剪辑时完成。

**暂停与续录**　在实录批次目录新建空文件 `pause`，当前条目完成后暂停。按原编号、顺序和机位文件追加 `--resume 原批次编号`，先离线核验已完成项。继续实录仍需授权和 `--record`。异常中断先检查配置。

</details>

<details>
<summary><strong>剪辑、卡面和画质参数</strong></summary>

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py ".local/plans/本次目录/plan.json"
```

默认只生成时间线。检查镜头来源、跳过项和击杀帧，确认后追加 `--render`。同一镜头默认选用最近通过检查的匹配素材。缺少可选角度会记录并跳过，关键击杀缺少完整覆盖时停止出片。

| 选项 | 用途 |
| --- | --- |
| `--style "profile.json"` | 应用已选个人风格的卡面和残局动画参数 |
| `--card-style silver`、`--card-color "#62FF24"` | 选择黑银卡面或指定强调色 |
| `--logo "队标.png"` | 菱形内使用透明队标，默认显示名字首字 |
| `--card-layer "卡面.mov"` | 自备 640×272、120 fps、600 帧透明卡面，与 `--logo` 二选一 |
| `--no-title`、`--no-card` | 分别关闭居中字效和左下角卡面 |
| `--proof` | 只生成同帧精修对照 |
| `--base --render` | 关闭 OpenCL 精修，输出基础版 |

有足够入场时间和对应素材时，先居中显示 1v1 至 1v5 残局或 3K 至 5K 多杀动画，再单独展示选手 ID。残局优先，连续击杀尽量保持第一人称。

`--render` 默认启用精修，兼容原有 `--finish` 参数。精修采用 270° 快门，原声跟随画面变速。第一人称保护准星和击杀栏，第三人称合并缩放与推镜，使用轻度模拟景深和局部锐化。时间线和质检报告的 `quality_profile` 为 `cinematic-v3`。显卡预检失败时会提示并停止。

**逐镜调整**　使用 `--focus "look.json"`。顶层的 `sha256`、`round` 与计划一致，`shots` 按分镜号填写。下面是 `shots` 的示例。

```json
{
  "S03": {
    "start": [0.35, 0.5, 0.37, 0.55],
    "end": [0.535, 0.46, 0.465, 0.55],
    "rack": true,
    "blur": 1.45,
    "lift": 0.135,
    "push": 0.037
  }
}
```

`start` 和 `end` 依次填写焦区中心横纵坐标、横纵半径，均按画幅比例计算。`rack` 控制转焦，`blur` 控制外圈虚化半径（0–8 像素），`lift` 控制主体提亮（0–0.45），`push` 控制推近比例（0–0.085）。第一人称只支持 `push`。

</details>

<details>
<summary><strong>补录后保留原剪辑，或导入旧素材</strong></summary>

同一 Demo、回合和分镜结构下，可用已审阅的时间线保留原片、切点、击杀和字效。以下命令仅替换两个非关键事件镜头，检查后追加 `--render`。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py "本次计划/plan.json" --match "原剪辑/timeline.json" --replace S02 S08
```

单独使用 `--match` 会固定全部原片。变更时长较大或关键事件无法对齐时，请重新编排。

导入自有旧素材时，使用 `--library "素材映射.json"` 补齐缺失分镜，与 `--match` 分开使用。顶层字段为 `sha256`、`round` 和 `shots`。`shots` 按 S 编号映射到片段数组，每段包含 `path`（`video.mp4` 和 `audio.wav` 所在目录）、`origin`（原片第 0 帧对应的 Demo Tick）、`lo`（起点）和 `hi`（不含该终点）。请先核对片段归属和时间范围。

</details>

<details>
<summary><strong>配置备份、中断恢复和开发验证</strong></summary>

**配置保护**　可告诉 Codex「帮我备份当前 CS2 配置」。备份位于 `.local/guard/`，覆盖显示、设备变量、用户变量和主键位。Steam 启动参数仅保存摘要。

录制以 `-insecure` 启动离线回放，临时切换窗口模式、准星和观战显示。异常中断后，`pending.json` 会保留在原项目。关闭 CS2 后运行 `Guard.cmd` 查看恢复范围。确认后按字段恢复，保留其他改动。若账号、启动项或字段冲突，请保留现场，避免整目录覆盖。

**接入采集模块**　用 `with guard.recording() as session` 包含从启动准备到游戏完全退出的全过程。启动时传入 `launch_args`，锁定视角后执行 `enter`，离开视角前执行 `leave`。退出上下文后核对 `session["result"]`。

**环境和测试**　`--check` 只检查，`--batch` 初始化但不下载。测试会故意模拟一次空离线目录安装失败，请以最终测试结果为准。

```powershell
.\Start.cmd --check
.\Start.cmd --batch
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/setup_env.py doctor --json --seconds 60 --fps 240
python -I -B -X utf8 -m unittest discover -s tests -v
```

环境检查与安装退出码为 `0` 通过、`1` 运行失败、`2` 待补齐、`3` 未找到 Python、`4` 需要 Python 3.12、`5` 用户取消。

</details>

## 隐私与许可

请勿公开 `.local/`、个人风格库、Demo、账号配置或录制日志。反馈问题前请移除账号和本机路径等信息。

项目代码采用 [MIT 许可](LICENSE)。游戏、第三方工具、队标和比赛录像不随项目分发。请使用已获授权的素材。
