<h1 align="center">CS2 Cinematic</h1>

<p align="center">把 CS2 比赛录像拖进 Codex，用中文说出想看的镜头。<br>从找高光、设计运镜到离线录制和剪辑，交付一支 120 fps 的集锦。</p>

<p align="center">
  <a href="https://github.com/nopolezz/cs2-cinematic/releases/download/v0.15.0/cs2-cinematic-main.zip"><strong>下载完整项目 ZIP</strong></a> ·
  <a href="#第一次使用">第一次使用</a> ·
  <a href="#选一种剪法">选一种剪法</a> ·
  <a href="#跟着剪一支集锦">跟着剪一支集锦</a> ·
  <a href="#核心功能">核心功能</a>
</p>

| 场景嵌字 | 第三人称同框 | 第一人称连杀 |
| :---: | :---: | :---: |
| [![Nuke 卷门上的 SPIRIT vs FALCONS 字样](docs/images/nuke-opening.jpg)](docs/images/nuke-opening.jpg) | [![TeSeS 与从另一侧进场的对手同时出现在 A 点](docs/images/nuke-crossfire.jpg)](docs/images/nuke-crossfire.jpg) | [![donk 在 Ancient 背闪后用 USP 连续击杀](docs/images/ancient-usp.jpg)](docs/images/ancient-usp.jpg) |

<p align="center"><sub>实片截图 · Spirit vs Falcons《INDUSTRY BABY》 · 点击图片查看大图</sub></p>

## 第一次使用

1. 在 **Windows 10 / 11 64 位**上准备好 [Codex 桌面端](https://developers.openai.com/codex/app/windows)、[Steam](https://store.steampowered.com/about/?l=schinese) 和 [CS2](https://store.steampowered.com/app/730/CounterStrike_2/?l=schinese)。如果这个账号从没在本机玩过 CS2，先正常启动游戏并退出一次。
2. 解压整个项目，在 Codex 中打开**能直接看到 `Start.cmd` 的文件夹**。保留隐藏目录 `.agents`，无需全局安装 Skill。
3. 新建对话，复制下面这段话。

```text
使用 $cs2-cinematic 初始化剪辑环境，检查已有工具、显卡和磁盘空间。
先告诉我缺什么，等我同意后再安装并复检。暂时不要启动游戏。
```

项目不捆绑第三方软件。Codex 会优先复用本机已有工具。初始化完成后，准备好解压出的比赛录像 `.dem` 即可。

## 选一种剪法

| 你想要的效果 | 可以直接这样说 | 你会看到什么 |
| --- | --- | --- |
| **A · 自动速剪** | “我叫 Example，把第 9 回合的五杀直接剪好。” | 授权采集后直接看 1080p120 成片，配乐可选。 |
| **B · BGM 高光集锦** | “用这首歌编排几轮高光，让关键击杀落在鼓点上。” | 先看一份全片方案，再看完整的 1080p120，确认后导出 4K120。 |
| **C · 单回合叙事** | “把这轮 1v3 拍成短片，先让我看到对手怎么包围过来。” | 先讨论初案，再确认逐镜分镜和运镜，默认交付 1080p120。 |

**不记得回合也能开始。** 把 Demo 拖进对话或发来本地路径，告诉 Codex「先列出这场的多杀和残局，写清回合、选手和击杀经过，等我挑选，先别启动游戏」。无需查 Tick。

## 跟着剪一支集锦

以 **BGM 高光集锦** 为例。下面用《INDUSTRY BABY》的实际镜头演示，你可以把地图、回合、选手和音乐换成自己的。

![选片、设计、采集、审片、交付。用户确认方案和采集范围，Codex 离线制作，审片通过后再输出 4K120。](docs/images/workflow.svg)

### 1. 发录像和音乐

把两份 Demo 和一首歌放进同一条对话，附上你最想保留的画面。

```text
使用 $cs2-cinematic 做一支 BGM 高光集锦，配乐用我发的 INDUSTRY BABY。
开头把两队名字放在 Nuke 的卷门上，保留 sh1ro 守坡三杀和 donk 的手枪三杀。
结尾用 Ancient 第 24 回合 m0NESY 的残局。其他回合和运镜由你决定。
先给我一份完整拍摄方案，暂时不要启动游戏。
```

### 2. 看拍摄方案

Codex 会核对比赛事件，听音乐的起伏，解释每个关键镜头要拍什么。以最后一段为例，观众先跟着 m0NESY 打残局，再通过镜头移动看清最后一名防守者的位置。

| ① 留住枪线 | ② 飞向对手 | ③ 交代胜负 |
| :---: | :---: | :---: |
| [![m0NESY 在 A 点持 AWP 看向远处的对手](docs/images/ancient-awp.jpg)](docs/images/ancient-awp.jpg) | [![穿梭镜头抵达 magixx 的肩侧](docs/images/ancient-handoff.jpg)](docs/images/ancient-handoff.jpg) | [![magixx 到达箱旁的 C4，开始拆包](docs/images/ancient-defuse.jpg)](docs/images/ancient-defuse.jpg) |
| 保留开镜、命中和拉栓，让观众看清每次转火。 | 从 m0NESY 身边飞出，沿通道接入 magixx 的视角。 | 反杀后跟进包点，一镜拍完拆包，听到确认音再收尾。 |

想改镜头，直接说「第一枪后多留一点拉栓动作，借门框跳过赶路，别一路快放」。

### 3. 确认方案，授权采集

保持 Steam 登录，退出 CS2。核对本次镜头清单，按需要调整补拍次数。

```text
按这份方案制作。允许启动 HLAE 和 CS2，仅离线采集清单中的镜头。
如有明显穿模、遮挡或关键动作缺失，最多补拍 1 条。
每条录制前备份配置，退出后恢复并核对，配置异常就停止。
```

> 仅支持本地离线 Demo。游戏窗口可能短暂弹出，随后会尝试交还焦点。可以切换到其他应用，录制中请勿最小化或操作 CS2，也不要切换 Steam 账号。

### 4. 看整片，按需修改

打开 Codex 返回的 `highlight.mp4`。想修改时，指出时间或动作就行。Codex 会优先复用已有原片，确实缺镜头时再核对补拍范围。

> 赛点局从狙击手飞到防守者时有点抖。只修归位前的几帧，保留这一枪的原声和其他镜头。

### 5. 导出投稿版

```text
当前剪辑确认通过。保留这份 1080p120 收藏版，按同一版剪辑制作 4K120 投稿版。
检查画面、帧率和音画同步，把两个文件的链接发给我。
```

4K120 从高帧率原片或无损中间片上采样导出。这里只生成本地文件，由你自行投稿。

<details>
<summary><strong>投稿完成后，如何只留一份收藏版？</strong></summary>

> 这期已投稿，请验收 1080p120 收藏版，保存拍摄和剪辑经验。列出可清理文件、共用素材和预计释放的空间，等我确认后再删除。

先核对成片和可检索的风格笔记，再确认清理范围。删除原片后无法直接重剪。详见[归档与清理](.agents/skills/cs2-cinematic/references/archive.md)。

</details>

## 常见问题

<details>
<summary><strong>Codex 找不到 Skill，Demo 该放在哪？</strong></summary>

确认打开的项目根目录同时包含 `Start.cmd` 和 [.agents/skills/cs2-cinematic/SKILL.md](.agents/skills/cs2-cinematic/SKILL.md)。重新打开项目并新建对话，输入 `$cs2-cinematic`。仍未识别时，让 Codex 直接读取该文件并按流程操作。

可以发送 Demo 的本地路径，或放进初始化后的 `.local/demos/`。无需重复复制。制作期间保留原始录像，移动文件后告诉 Codex 新路径。

</details>

<details>
<summary><strong>录制中断，怎样恢复正常游戏配置？</strong></summary>

录制使用 `-insecure` 离线回放，临时调整分辨率、窗口模式、准星和观战显示。每条录完后恢复并核对。若意外中断，先退出 CS2，保留原项目和 `.local/`，双击 `Guard.cmd` 查看待恢复项。也可以在原项目里这样说。

```text
检查上次录制留下的设置，先告诉我哪些配置需要恢复，等我确认后再操作。
```

不要删除备份或直接覆盖整个游戏配置目录。

</details>

<details>
<summary><strong>需要哪些工具？能离线安装吗？</strong></summary>

- 可按需补齐 Python 3.12、HLAE、FFmpeg / FFprobe 和 Demo 解析环境。精修需可用的 OpenCL 显卡和驱动，导出需 64 位 .NET Framework C# 编译器。录制和渲染空间按本次片长、镜头与缓存估算。
- 主体追踪及部分运动检查使用[独立 OpenCV 环境](.agents/skills/cs2-cinematic/references/tracking.md)。缺少组件时先说明影响，再确认是否安装。
- 离线安装可按[工具清单](.agents/skills/cs2-cinematic/scripts/portable.py)和[解析依赖](.agents/skills/cs2-cinematic/scripts/parser-win312.lock)准备文件，在项目根目录运行 `.\Install.cmd --offline`。

```text
packages/
├── python.3.12.10.nupkg
├── hlae_2_193_2.zip
├── ffmpeg-9.1-essentials_build.zip
└── wheels/    Windows x64、Python 3.12 依赖
```

</details>

<details>
<summary><strong>手动入口、换对话续作和项目更新</strong></summary>

| 入口 | 用途 |
| --- | --- |
| `Start.cmd` / `Install.cmd` | 检查环境 / 确认后补齐工具 |
| `Demo.cmd` | 拖入 `.dem` 建立回合索引 |
| `Edit.cmd` | 用素材齐全的 `plan.json` 直接导出，不读取已确认的分镜。按分镜制作请用 Codex 对话。 |

续作时打开原项目，提供作品编号和要修改的内容。更新前先检查是否有待恢复会话，把新版解压到新目录，保留旧项目及其 `.local/`。让 Codex 核对可复用的工具、素材和配置。个人风格库默认位于项目同级的 `CS2-Styles/`。

代码采用 [MIT 许可](LICENSE)。请勿公开 `.local/`、个人配置、录制日志和私人素材。游戏、第三方工具及比赛录像不随项目分发。

</details>

## 核心功能

| 功能 | 能做什么 |
| --- | --- |
| [高光定位](.agents/skills/cs2-cinematic/references/projects.md) | 按选手、回合、近似时间或事件筛选多杀和残局，跨地图组织同一支作品。 |
| [分镜与运镜](.agents/skills/cs2-cinematic/references/coverage.md) | 连续第一人称、越肩、对手反打、俯侧回放、FPV 穿梭与归位。 |
| [音乐与变速](.agents/skills/cs2-cinematic/references/movie.md) | 分析音乐起伏和起音，调整乐句与多个击杀落点，分别控制相机运动和比赛速度。 |
| [原声与包装](.agents/skills/cs2-cinematic/references/post.md) | 保留原速枪声，按需设计场景嵌字、选手卡面和残局动画。 |
| [采集与质检](.agents/skills/cs2-cinematic/references/production.md) | 支持 240 / 480 fps 离线采集，检查遮挡、疑似重影和停帧，异常素材留待复核。 |
| [精修与交付](.agents/skills/cs2-cinematic/references/movie.md) | 默认 270° 快门合成运动模糊，支持局部返工、断点续作、1080p120 与 4K120 导出。 |
| [风格学习](.agents/skills/cs2-cinematic/references/techniques.md) | 从参考片与已确认的成片提取拍法，结合新场景提出镜头组合，记录需要避开的旧问题。 |
