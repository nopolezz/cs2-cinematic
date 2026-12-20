# CS2 Cinematic

把一份 CS2 比赛录像（Demo）剪成 **1080p、120 fps 的单回合集锦**。你挑回合、看分镜，Codex 负责找击杀、设计运镜、离线录制和剪辑。全程可以用中文对话，无需写代码或查 Tick。

**[下载完整项目 ZIP](https://github.com/nopolezz/cs2-cinematic/archive/refs/heads/main.zip)** · [制作第一支视频](#制作第一支视频) · [更多玩法](#更多玩法) · v0.14.0 · Windows 10/11 64 位

## 第一次使用

1. 准备好 [Codex 桌面端](https://developers.openai.com/codex/app/windows)、[Steam](https://store.steampowered.com/about/?l=schinese) 和 [CS2](https://store.steampowered.com/app/730/CounterStrike_2/?l=schinese)。如果这个账号从没在本机玩过 CS2，先正常启动游戏并退出一次。
2. 完整解压项目 ZIP，建议放到可写的英文路径，如 `D:\CS2Cine`。在 Codex 中打开**能直接看到 `Start.cmd` 的那一层文件夹**，保留隐藏目录 `.agents`。
3. 在 Codex 新对话里发送下面这段话。

```text
使用 $cs2-cinematic 初始化剪辑环境。先检查已有工具、显卡和磁盘空间。
列出缺少的组件，等我同意后再安装并复检。暂时不要启动游戏。
```

项目不捆绑第三方软件。Codex 会优先使用已有工具，经你同意后补齐缺少的剪辑组件。首次配置完成后，下次可直接从下面开始。

## 制作第一支视频

### 1. 提供 Demo

从比赛平台下载录像，解压出 `.dem` 文件。把文件路径发给 Codex，或把文件拖进对话。任选一个示例，换成自己的路径和比赛信息。

**知道高光在哪个回合**

```text
使用 $cs2-cinematic 分析 D:\Demos\match.dem 第 9 回合。
我叫 Example，绕到 B 门偷袭击杀一人，随后在 B 通连杀四人。
分镜和运镜由你设计，先给我初案。
```

**只记得打出过精彩操作**

```text
使用 $cs2-cinematic 分析 D:\Demos\match.dem。
列出值得剪的多杀和残局，告诉我回合、选手和击杀经过。
等我选好一段再设计分镜，暂时不要启动游戏。
```

### 2. 看分镜，提意见

看完初案，直接说想改哪个镜头。

> 绕后用第三人称，连续四杀保留完整第一人称。这次不放选手卡面，请给我终版。

没有修改意见就说「按你的建议出终版」。终版会列出镜头时长、切点、动画和需要录制的素材。

### 3. 确认终版，授权录制

保持 Steam 登录，退出 CS2。看完终版后，按需修改下面的补录次数再发送。

```text
按这份终版制作。允许启动 HLAE 和 CS2，仅离线录制终版列出的镜头。
如果有明显遮挡或穿模，最多补录 1 条。每条退出后恢复并核对配置。
```

**仅限本地离线 Demo。** 每条素材都会单独启动游戏，录制前备份配置，退出后恢复并核对。期间请勿操作游戏或切换账号。

### 4. 查看成片

打开 Codex 给出的 **`highlight.mp4`** 链接，或到 `.local/exports/` 下本次生成的目录查看。想调整就告诉它时间和动作，例如「第 4 秒切得太早，等第二个爆头后再切」。

默认保留游戏原声和原生击杀信息。拼接多个回合、配乐和投稿需另行安排。

### 5. 投稿后归档（可选）

> 这期已投稿，请归档。只留一份 1080p120 收藏版和拍摄、剪辑经验。先列出能清理的文件和预计释放的空间。

Codex 会验收终版，把运镜、变速、调色和混音参数存入个人风格库。只有 4K120 投稿版时，会先尝试生成并核对收藏版。**确认清理范围后才删除工程和素材，删除后无法直接重剪。** 详见[归档与清理](.agents/skills/cs2-cinematic/references/archive.md)。

## 更多玩法

| 想要的效果 | 可以这样说 |
| --- | --- |
| 对手视角回放 | 第一人称完整展示双杀，再从对手肩后回看，画面里要能看到远处的主角。 |
| 穿梭运镜 | 第三杀后镜头从主角身后升起，沿小道找到最后一人，跟拍一段再飞回主视角。 |
| 变速与原声 | 跑图加速，开枪前回到原速。切刀可以慢放，别把枪声和脚步声拉长。 |
| 卡面与入场动画 | 先居中显示 1v3，再从左下角展开黑银 ID 卡，菱形里放我提供的队标。 |
| 学习参考视频 | 学习这支视频第 3 分 19 秒的视角切换和节奏，保存到我的个人风格库。 |
| 复查与选片 | 对比补录前后的同一枪，检查画面边缘和人物遮挡，保留看得更清楚的版本。 |

## 常见问题与技术细节

<details>
<summary><strong>找不到 Skill，或不知道把 Demo 放在哪</strong></summary>

确认项目已解压，打开的目录同时包含 `Start.cmd` 和 `.agents/skills/cs2-cinematic/SKILL.md`。重新打开项目并新建对话，输入 `$cs2-cinematic`。如果仍未识别，请让 Codex 读取该 `SKILL.md` 并按其中的流程操作。

初始化后也可以把录像放进 `.local/demos/`。已有本地路径就不用再复制。制作期间保留原始 Demo，移动后告诉 Codex 新路径。

</details>

<details>
<summary><strong>录制会改动游戏设置吗？中断后怎么办？</strong></summary>

录制以 `-insecure` 启动离线回放，临时调整分辨率、窗口模式、准星和观战显示。每条结束后恢复并核对，发现冲突会暂停后续录制。

如果中断，先退出 CS2，保留原项目和 `.local/`，在原项目中发送以下消息。

```text
检查上次录制留下的设置，先告诉我哪些配置需要恢复，等我确认后再操作。
```

也可双击 `Guard.cmd` 查看待恢复范围。不要删除备份或直接覆盖整个配置目录。

</details>

<details>
<summary><strong>环境要求、磁盘空间与离线安装</strong></summary>

- 经同意可补齐 Python 3.12、HLAE、FFmpeg / FFprobe 和 Demo 解析环境。工具下载约 240 MB，建议预留 2 GiB。录制空间按镜头估算，渲染另需约每秒成片 0.41 GiB 加 1 GiB。
- 分镜精修需要可用的 OpenCL 显卡和驱动。所有导出都需要 64 位 .NET Framework C# 编译器（`csc.exe`）。基础环境检查通过后仍需留意这两项提示。`--base` 只适用于无分镜剪辑。
- 主体追踪和运动检查使用[独立 OpenCV 环境](.agents/skills/cs2-cinematic/references/tracking.md)，安装前另行确认。未安装时仍可做基础检查并人工复看。
- 工具已装但未识别时，把实际路径告诉 Codex。离线安装时将所缺文件放入项目的 `packages/`，在项目根目录运行 `.\Install.cmd --offline`。

```text
packages/
├── python.3.12.10.nupkg
├── hlae_2_193_2.zip
├── ffmpeg-9.1-essentials_build.zip
└── wheels/    按 parser-win312.lock 准备 Windows x64、Python 3.12 依赖
```

版本与校验信息见[工具清单](.agents/skills/cs2-cinematic/scripts/portable.py)和[解析依赖](.agents/skills/cs2-cinematic/scripts/parser-win312.lock)。

</details>

<details>
<summary><strong>手动入口、分镜参数与质检报告</strong></summary>

| 入口 | 用途 |
| --- | --- |
| `Start.cmd` / `Install.cmd` | 检查并初始化环境 / 确认后补齐工具 |
| `Demo.cmd` | 拖入 `.dem` 建立回合索引，结果在 `.local/plans/` |
| `Edit.cmd` | 将素材齐全的 `plan.json` 拖入后直接导出。此入口不读取已确认的分镜，按分镜制作请使用 Codex 对话。 |

- **设计**　[分镜](.agents/skills/cs2-cinematic/references/storyboard.md) · [机位参数](.agents/skills/cs2-cinematic/references/camera-motion.md) · [多杀回放与穿梭](.agents/skills/cs2-cinematic/references/coverage.md) · [卡面与后期](.agents/skills/cs2-cinematic/references/post.md)
- **画面**　支持 240 / 480 fps 采集，默认以 270° 快门合成 120 fps 成片。第三人称使用轻度模拟景深。连杀优先保留连续第一人称。
- **复核**　[运动与遮挡](.agents/skills/cs2-cinematic/references/motion.md) · [补录选片与回退](.agents/skills/cs2-cinematic/references/selection.md) · [分镜执行核对](.agents/skills/cs2-cinematic/references/consistency.md)。自动提示需要结合实拍画面判断，音画同步仍需回听。
- **导出**　成片目录中的 `timeline.json` 记录切点，`qc.json` 记录输出规格和解码检查，`sync.json` 记录原声与画面的时间映射。

</details>

<details>
<summary><strong>如何更新项目、保留个人风格和旧成片？</strong></summary>

先确认没有待恢复的录制会话。将新版 ZIP 解压到新目录，保留旧项目及其 `.local/`。用 Codex 打开新版，告诉它旧项目路径，先检查哪些工具、素材和配置可以复用。

个人风格库默认与项目目录同级，名为 `CS2-Styles/`。可单独备份，详见[参考片学习与风格复用](.agents/skills/cs2-cinematic/references/learning.md)。

</details>

请勿公开 `.local/`、账号配置、录制日志和私人素材。项目代码采用 [MIT 许可](LICENSE)。游戏、第三方工具、队标及比赛录像不随项目分发。
