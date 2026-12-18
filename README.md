# CS2 Cinematic

**用一段比赛描述，把 CS2 Demo 剪成 1080p 120 fps 的单回合集锦。**

[下载完整项目 ZIP](https://github.com/nopolezz/cs2-cinematic/archive/refs/heads/main.zip) · [MIT 许可证](LICENSE) · v0.12.0 · Windows 10/11 x64

这是给 Codex 使用的项目级 Skill。提供 Demo、回合和大概经过，助手会定位击杀，提出分镜和卡面方案，收到反馈后给出详细终版。你确认方案与录制范围后，助手才会启动 HLAE 和 CS2 回放、录制和剪片。保留游戏原声，暂不自动配乐、拼接多个回合或代为投稿。

## 用一句话开始

下载并解压 ZIP，用 Codex 打开包含 `Start.cmd` 和 `.agents` 的项目目录，发送以下消息。

```text
使用 $cs2-cinematic 帮我初始化 CS2 剪辑环境。先检测已有工具和磁盘空间，告诉我缺什么。等我同意后，帮我安装缺少的工具并复检。不要启动游戏。
```

项目只提供 Skill、脚本、文档和测试。Codex 会优先复用本机工具，经你同意后可在项目内补齐 Python、HLAE、FFmpeg 和 Demo 解析环境。无需逐个手动运行脚本。请自行准备 Steam、CS2 和本机 Demo。

## 让助手学习喜欢的风格

在 Codex 里说「使用 $cs2-cinematic 学习我指定的参考视频，重点复现第二段的入场卡面」。给文件路径或文件夹即可。助手会按单回合分析，提供有时间依据的剪辑规则和重点样片。支持只学一个效果，或组合不同来源的运镜和卡面。无需先录游戏。

默认 [Cinematic Pro](.agents/skills/cs2-cinematic/references/cinematic-pro.json) 随项目提供。参考帧、样片和个人规则默认存在项目同级的 CS2-Styles，可单独备份。项目更新后可以重新指定旧库。不要公开个人库。学习依赖本机 FFmpeg、FFprobe、项目解析环境里的 NumPy，渲染动画还需要 .NET 编译器。

当前能直接应用左下旋入卡面的主题色和节奏、居中 1vN 的阶段时点。通过 `edit.py --style "选定的 profile.json 路径"` 使用。运镜、调色和转场由助手结合证据与新 Demo 规划及验证。切点和卡面检测会有误差，无法从压缩视频精确反推工程。详见[学习与复用方式](.agents/skills/cs2-cinematic/references/learning.md)。

## 第一次用，先完成这三步

1. **解压完整项目。** 选一个可写的新目录，例如 `D:\CS2Cine`。用 Codex 打开能看到 `Start.cmd` 的那一层，保留隐藏的 `.agents`。只复制 SKILL.md 会缺少脚本。
2. **先检测。** 在 Codex 里发送下面第一句话。没有 Codex 也能双击 `Start.cmd` 做环境检查。下载和安装需要单独同意。Steam 和 CS2 由你准备，实录前登录 Steam 并退出 CS2。
3. **放入素材。** 初始化后将解压的 `.dem` 放到 `.local/demos`，或告诉 Codex 本机文件路径。发送第二句话，把回合和经过换成自己的。

```text
使用 $cs2-cinematic，先只检查这台电脑的剪辑环境，列出缺少的工具和磁盘空间。不要启动游戏。
```

```text
使用 $cs2-cinematic，分析我放入的 Demo。第九回合，B 门先偷袭一人，随后在通道拿到四杀。请先给出分镜、运镜和卡面设计，等我反馈。
```

**适用范围**　仅限本地离线 Demo。不要用于联网对局。所有录制都会先备份涉及的游戏配置，并在退出后核对。首次实录前建议先用 `Guard.cmd` 在副本上演练。遇到异常请保留原项目和 `.local`。

| 想做的事 | 使用方式 |
|---|---|
| 检测或补齐环境 | Start.cmd 检测，Install.cmd 经确认后安装 |
| 定位选手和回合 | Demo.cmd 生成事件索引与候选镜头 |
| 反馈分镜、定制机位和精修 | 在 Codex 中使用 `$cs2-cinematic` |
| 从录好的素材直接出精修版 | 将本次 plan.json 拖到 Edit.cmd |
| 查看结果 | `.local/exports` 下本次新目录的 highlight.mp4 和 qc.json |

默认精修需要支持 OpenCL 的显卡与驱动。采集使用 240 或 480 fps 原片，具体空间由每批计划估算。电脑配置、地图遮挡和 Demo 兼容性都会影响结果，请查看预演和实录抽帧。

## 在 Codex 里制作一条高光

上传 Demo 并说「第九回合，B 门偷袭一个，回身在通道连杀四个」。有喜欢的镜头或卡面就一起说，其他细节由助手设计。能定位时无需填写额外信息。

1. 先看高光定位、逐镜初案、运镜、光影和入场设计。直接用自己的话提意见，也可以说「按你的建议出终版」。
2. 再看详细终版。它会列出每镜的画面、时长、衔接、字效、用到的素材和需要的录制范围。确认这份方案及执行范围后才开始制作。
3. 助手按约定检查素材、修正、精修和质检，交付可供投稿的本地文件。不会代发。上述确认由 Codex 对话执行，单独使用命令行或拖放入口不会发起设计对话。

## 这一版支持的多杀镜头

普通 3K、4K、5K 有足够的入场空间时，可先居中显示多杀字效，再在左下角展示选手 ID。若有残局则优先使用残局字效。自动根据移动、交火间隔和武器记录安排绕行、对手反打与换枪镜头。连续击杀优先保持第一人称，最后一杀恰逢回合结束时，会检查后续存活样本，尽量保留收尾。

支持中文卡面。选手名优先精确匹配。如果游戏昵称含空格分隔的前缀，短名仅在唯一匹配时生效。录制前核对索引里的完整名字和身份。

## 从一份 Demo 开始

解析环境就绪后，将解压好的 .dem 拖到 **Demo.cmd** 上。按提示选择选手序号和回合，卡面名可以留空。只要回合索引时，选手序号直接回车。也可以将文件放入 `.local/demos` 后双击 Demo.cmd。

在 Codex 里也可以直接说「使用 $cs2-cinematic，分析这份 Demo 第三回合，选手叫 Example，大约在整场 3 分钟时出现残局，请生成录制计划」。只需提供已有信息，无需自己查询 Tick。该阶段不启动 Steam、CS2 或 HLAE。

每次运行在 `.local/plans` 新建一个独立目录，不改写旧结果。

| 文件 | 内容 |
|---|---|
| index.html | 玩家、正式回合、阵营胜负、有效击杀及下包索引 |
| plan.html | 关键事件、镜头设计、第一人称与第三人称采集条目、可展开的候选机位 |
| index.json | Demo 指纹、选手别名、SteamID64 及回合事件，仅本地使用 |
| plan.json | 选中范围、按 Tick 对齐的事件、机位轨迹、采集范围、资源估算与注意事项 |

只建索引时不会生成 plan 文件。A 类素材优先保住第一人称击杀过程，B 类为补拍机位。同一条素材可以服务多个镜头。时间范围包含首尾 Tick。预跳转位置只用来提前定位。未压缩体积是估算值，合计时长为素材量，不代表成片时长。

### 可选的命令行用法

在解压目录运行。若初始化时安装了项目专用 Python，将 python 换成 `.\.local\python312\python.exe`。脚本会自动选用初始化阶段配置的解析环境。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/demo.py
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/demo.py "match.dem" --player "Example" --round 3 --card "My ID" --mode demo --at 03:00
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/demo.py "match.dem" --player "Example" --round 5 --mode left --start 01:26 --end 01:10
```

时间格式为分和秒。--at 是定位提示，不会截断整回合。--start 单独使用会取前后各 10 秒，配合 --end 会在所选区间两侧各留 3 秒。--mode 支持 elapsed（冻结结束后经过）、left（下包前倒计时）、plant（下包后经过）和 demo（按实测 Tick 频率估算整场时间）。不确定时间时可以只提供回合。昵称忽略大小写，重名时用 SteamID64，重赛用 --freeze-tick 指定冻结结束 Tick。

适用于有正式冻结结束与回合结束事件的标准 CS2 对局。重赛、断线、暂停、机器人、缺失样本或特殊模式可能需要人工核对。残局表示当时存活人数，是否胜利另看胜方。受闪记录不等于整屏白光。第三人称坐标仅由人物与道具样本计算，未加载地图碰撞模型，需在实拍前检查墙体、遮挡和镜头构图。

## 第一次使用

1. 将压缩包完整解压到一个新的可写目录，例如 `D:\CS2Cine`。保留隐藏文件夹 `.agents`。建议预留至少 2 GiB 给工具。录制另需空间。
2. 双击 **Start.cmd** 查看检测结果。无需先装 Python。缺少工具时双击 **Install.cmd**，读完提示按 **Y** 同意，按 **N** 取消。已经知道需要补齐工具时可直接双击 Install.cmd。
3. 等待自动复检。成功后打开 `.local/report.md` 查看报告。已有工具优先复用，Steam 和 CS2 需要你自己安装。不要复制他人分享的 .local 文件夹。
4. 确保 CS2 已退出，双击 **Guard.cmd**。它会在临时副本演练 1920 × 1080 窗口录制和绿色准星切换，验证正常退出和中断后的恢复。演练不会改动实际游戏配置。

使用 Codex 时，打开含 Start.cmd 的目录，输入「使用 $cs2-cinematic 帮我初始化 CS2 剪辑环境」。仅要求检查时不会下载文件。授权补齐后，Skill 可以代为执行安装和复检。

## 游戏配置与中断保护

给 Codex 输入「帮我备份当前 CS2 配置」，即可生成一份独立备份。备份位于本项目 .local/guard 下，包含选中账号的显示、设备变量、用户变量与主键位共四个文件，以及校验信息。Steam 启动参数仅保留摘要，不复制登录资料或整份 localconfig.vdf。独立备份不自动覆盖游戏原件。

若检测出待处理会话，先保留当前项目，关闭 CS2，告诉 Codex「检查上次录制留下的设置，先给我看恢复范围」。Guard.cmd 只预览，不会写回。确认会话后，恢复模块只处理该次录制涉及且仍为预期临时值的字段，保留其他改动。如遇冲突，请保持 .local/guard 和 Steam 配置原状。切勿用别的电脑或历史会话的配置整目录覆盖。

## 多机位预演与批量采集

建议先告诉 Codex「用 $cs2-cinematic 帮我给这份 Demo 的第三回合做机位预演，暂时不要启动游戏」。看到预演后，再指定要录的序号。新计划会加密第三人称位置采样并读取蹲伏量，旧计划可以重新生成以提高精度。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/batch.py ".local/plans/本次计划目录/plan.json" "D:/Demos/match.dem"
```

默认仅生成离线报告，不启动游戏。打开终端给出的 `.local/batches/批次编号/index.html`。拖动滑块查看人物、相机轨迹和朝向。报告中的绿色区域仅示意视场，未绘制实际地图。每个第三人称镜头默认比较 13 个候选，输出推荐和两个备选。带 0 的 JSON 为推荐，1 和 2 为备选，可交给下方单条录制的 --camera。

对登场镜头优先考虑侧前方迎拍，换枪时优先考虑持枪侧。候选按场景和轨迹打分，不能保证手部一定可见。需要指定多个机位时，在 batch.py 命令追加 `--select T03 T06 --camera "S02.json" --camera "S08.json"`。这里的编号只作示例，机位文件中的 shot 要对应所选素材。先离线预演，确认后实录和续录使用相同的编号、顺序与机位文件。

- 自动读取本机同名地图 VPK 中的 v36 导航网格，只读且不提取地图。比较相机离开可通行区域的频率、视线沿途离网比例、主体构图、距离与横摇速度。缺少地图或版本不兼容时仅按轨迹和构图选位。离网可能是台阶、坑洞、箱子或遮挡，不能证明穿墙。地图版本差异、动态道具和实际姿态均需看画面。请优先核对提示风险的镜头。
- 追加 `--select S03 S04` 仅预演这两个分镜。大批量优先用 T 编号，如 `--select T01 T02`，便于一次录完整段第一人称。请使用报告中的实际编号，不混用两类编号。连续动作已经合并到同一 T 条目时，无需重复录多个 S 条目。
- 仅当用户明确授权了具体范围，再给该条命令追加 `--record`。实录必须列出编号。按顺序逐条启动和退出，每条独立备份、核对账号、配置和素材。整批会按未压缩体积预检空间。遇到异常停止，不强制重录。采集时刷新报告可看进度和已通过的预览。
- 在实录批次目录新建名为 `pause` 的空文件，可在当前条目完成后暂停。按原顺序再次传入相同编号并追加 `--resume 原批次编号` 可离线检查完成项。恢复实录仍需 --record 及对应授权。完成项会核对计划、音画和报告的文件指纹，已完成的不再录。若上次异常或强行中断，先恢复配置并核对这条素材，再单独指定剩余编号。不要直接编辑进度文件。

## 单条镜头试录

在计划页选好一个镜头后，可以告诉 Codex「先预检这份计划里的 S03，确认后再用原 Demo 离线试录这一条，退出并核对配置」。S 编号只录分镜区间，T 编号包含计划里的前后余量，可能覆盖多个第一人称镜头。不要使用线上对局。录制前先退出 CS2，保持 Steam 登录，录制期间请勿操作游戏或切换账号。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/capture.py ".local/plans/本次计划目录/plan.json" "D:/Demos/match.dem" --shot S03
```

默认仅预检。明确允许后，在相同命令末尾追加 `--record`。每次只录一条。支持 64 Tick、1920×1080、240 或 480 fps 的计划，单条最长 60 秒，需要至少 380 Tick 的片头余量。请使用英文项目目录，原始 Demo 路径可以含中文。仅使用可信的本机工具和自己生成的计划。既有 HLAE 应已配置同一套 FFmpeg。对于项目私有的 HLAE，录制时可新建缺失的 ffmpeg/ffmpeg.ini。

录制时先核验 Demo，再复制到本次独立目录并备份配置。以 -insecure 启动离线回放，临时切换窗口模式、准星和观战显示，使用原生击杀信息。退出后核对配置并检查录像。游戏可能重写 console.log，原日志副本保存在本次目录。Steam 自行维护的云缓存不参与回写。

- 在 `.local/takes/本次目录` 查看 preview.mp4、capture.json 和 raw/take0000 中的 video.mp4 与 audio.wav。保留高帧率原片。预览使用时间混合近似 270° 快门并降至 120 fps，尚未进行最终调色。自由机位结束时若检测到孤立尾帧跳变，预览用上一帧代替。剪辑时按 usable_source_frames 读取原片可用帧数，仍需抽查跳变判断。
- 每条独立保留 Demo 副本、控制脚本和本地核对信息，注意磁盘空间和隐私。仅在画面、原声和配置核对后再继续其他镜头。画面自动检查只能发现部分黑屏或静帧，机位穿墙、遮挡、表情和构图仍需看预览。
- 第三人称可追加 `--camera 本地机位.json`。文件包含本计划的 sha256、shot（S 编号）和 keys 数组。每帧给出递增的 tick、世界坐标 xyz、注视点 look_at 和视场角 fov，可选 roll。位置、注视点与角度在帧间线性插值，区间外保持端点。第一人称禁止覆盖机位。
- 若退出异常或有待恢复提示，先确认 CS2 完全关闭，再按上节核对。不会强制终止其他程序。遇到重名、视角丢失或音画校验失败时应保留输出排查。

## 输出单回合集锦

1. 录制结束后，在同一个项目找到 `.local/plans/本次计划目录/plan.json`。确保所需镜头的原始 video.mp4、audio.wav 和 capture.json 齐全。优先录齐包含所有击杀的第一人称素材。第三人称和动画需要相应分镜素材，建议在预览时确认选手、受闪动作、遮挡和视角。
2. 将本次 plan.json 拖到 **Edit.cmd**。仅执行离线剪辑。输出位于 `.local/exports/新目录`。每次独立渲染，不覆盖旧片。打开 highlight.mp4 查看结果，timeline.json 记录镜头来源、取样曲线、击杀帧位和跳过项，qc.json 记录时间戳、帧数、音画长度及完整解码检查。
3. 准备约每秒成片 0.41 GiB 加 1 GiB 的可用空间。使用已配置的解析 Python 与 NumPy、FFmpeg、FFprobe 和 Windows 自带的 64 位 .NET Framework C# 编译器。源码在本地临时目录编译后运行，结束时清理中间文件。请只运行可信项目，不要运行他人的 .local。

命令行不加输出选项时只排时间线。确认后追加 `--render` 直接出精修版，拖放到 Edit.cmd 也默认精修。已有命令里的 `--finish` 仍然有效。

### 补录后保持剪辑节奏

用已经审阅的本地时间线固定原片、切点、击杀和字效。镜头编号以本次计划为准。以下命令只排时间线，不会启动游戏。经检查后追加 `--render` 渲染。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py "本次计划/plan.json" --match "原剪辑/timeline.json" --replace S02 S08 --finish --focus "本次计划/look.json" --card-style silver --logo "我的标志.png"
```

- 仅 `--replace` 指定的分镜采用最新通过检查的原片。其余分镜固定原素材。若只传 `--match`，所有原片都固定。
- 仅用于同一 Demo、同一回合、同一分镜结构的小幅补录。无法自动对齐关键事件、跨回合、旧工程映射或明显改变时长的素材。失败时先核对来源，必要时重新编排。
- `--card-style silver` 使用黑银卡面。可用自己的透明 PNG 作菱形标志，未提供时用名字首字。省略此项使用经典配色。自带整张透明卡面时使用 `--card-layer`，不与 `--logo` 同用。

### 逐镜精修

精修使用 Windows 64 位 GPU OpenCL 驱动。导出前自动检查，失败时会停止并提示。若明确希望关闭 GPU 精修，可用 `--base --render` 输出基础版。

- 命令行和拖放出片默认使用 Cinematic V3，保留 270° 运动模糊。第三人称采用与第一人称一致的色彩基准，将缩放与推镜合并为一次采样，用轻度景深和局部锐化保留人物、枪身和远处目标的细节。第一人称继续保护准星和击杀栏。时间线和质检报告中的 `quality_profile` 标记为 `cinematic-v3`。无需先制作测试片。只有主动指定 `--proof` 才生成同帧对照。
- 可选 `--focus look.json`。顶层 sha256、round 与 plan.json 一致，shots 按分镜号列出需要调整的项。例如 `"S03":{"start":[0.35,0.5,0.37,0.55],"end":[0.535,0.46,0.465,0.55],"rack":true,"blur":1.45,"lift":0.135,"push":0.037}`。坐标为左上角起算的横纵比例，后两项为横纵半径比例。rack 在两块区域间转焦，默认依镜头移动焦区。blur 为画面外圈模拟虚化半径，范围 0 至 8 像素。lift 为主体提亮系数，范围 0 至 0.45。push 为推近比例，范围 0 至 0.085。第一人称只可调整 push。不要把示例坐标套用到所有素材。
- 可选 `--card-color "#62FF24"` 指定内置卡面强调色，--no-title 关闭中心字效，--no-card 关闭选手卡面。自备透明卡面按源图颜色呈现。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py ".local/plans/本次计划目录/plan.json"
```

- 同一镜头有多条录制时，使用同一 Demo、选手、编号、区间下最近通过采集检查的报告。缺少可选角度会跳过并记录。首杀可以用覆盖完整保护区间的越肩素材替代，未覆盖的击杀会停止输出。手动认定不合格的原片需先从本地候选中排除。
- 120 fps 时间线上按动作调整速度，用 270° 快门窗口对 240 或 480 fps 原帧加权，不在镜头边界混合。实际细腻程度受源帧率和慢放倍率限制。原声按同一时间曲线伸缩。第三人称使用中心清晰、边缘柔化的模拟景深，未读取游戏深度缓冲。
- 有对应的残局和登场素材时，居中显示 1v1 至 1v5 动画，左下角单独显示 ID。菱形默认显示名字首字，追加 `--logo "本机队标.png"` 可使用自备透明队标。也可以通过 --card-layer 传入与当前 ID 匹配的 640×272、120 fps、600 帧透明 MOV。请使用有权使用的素材。
- 可用 --library 传入自有旧片的本地 JSON 映射，补齐缺少的镜头。顶层字段为 sha256、round 和 shots。shots 按 S 编号映射到片段数组，每段含 path（本地原片与同名音轨所在目录）、origin（原片第 0 帧的 Demo Tick）、lo、hi（可用起点与不含终点）。旧片需自行核实 Tick 和归属，自动剪辑以该范围为准。映射及含路径的时间线仅供本地使用。

## 采集模块接入说明

在已获授权的离线采集流程中，用 `with guard.recording() as session` 包裹从准备启动到 CS2 完全退出的完整生命周期。进入时先检查进程与账号并生成已验证的独立快照。调用者在启动时传入 launch_args，锁定目标视角后执行 enter，离开视角或退出前执行 leave。上述接口提供参数，不会自行启动游戏。退出上下文时按字段检查并恢复，检查 session["result"] 可区分完全一致与已保留其他改动。不要把异步启动后返回的时间当作游戏退出时间。

进程被强制终止时不会执行退出逻辑，pending.json 会留在原项目中。下次初始化和录制前会检查它。恢复操作按文件写入，单个文件以临时副本替换。若中途再次中断，重新预览后可以继续。账号不符、游戏未退出、启动项变化或关键字段冲突时会停止写入。不同文件间没有系统级原子事务，恢复期间应避免手动修改或云同步。

## 安装范围

按缺失项下载，完整下载约 240 MB。无需管理员权限，不修改系统 PATH、执行策略、正常游戏配置或已有解释器。不启动 Steam、CS2 和 HLAE。仅在本项目的 .local 内使用工具、报告及缓存，已有个人素材无需移动。

| 组件 | 固定来源 | 验证方法 |
| --- | --- | --- |
| Python 3.12.10 x64 | [Python NuGet 包](https://www.nuget.org/packages/python/3.12.10) | SHA-512、版本、venv 和 SSL |
| HLAE 2.193.2 | [advancedfx 发布包](https://github.com/advancedfx/advancedfx/releases/tag/v2.193.2) | SHA-256、可执行文件及 Source 2 组件 |
| FFmpeg 9.1 | [Gyan Windows 构建](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) | SHA-256、12 帧 1080p120 H.264 与 AAC 编解码 |
| demoparser2 0.42.2 及依赖 | [PyPI](https://pypi.org/project/demoparser2/0.42.2/) | 10 个二进制包的版本和 SHA-256、pip check、导入测试 |

现有 64 位 Python 3.10 及以上支持体检。新建解析环境使用 Python 3.12 x64。未找到合适版本时，按同意的安装范围在 .local/python312 补齐。系统需要自带 Windows PowerShell、curl.exe、tar.exe 和 certutil.exe。若企业策略阻止执行，请保留策略并向管理员确认。

已验证的组件逐个启用。某个包失败时，其他已验证的组件会保留，重新运行可复用。解析器导入成功后才切换本地环境指针。已有工具目录冲突时不会覆盖。报告中的硬件编码器仅说明 FFmpeg 列出该功能，显卡、游戏与 HLAE 的真实录制性能需另测。

## 离线和非标准路径

网络受限时，可将下列可信原始安装包放入与 Start.cmd 同级的 packages 目录。仅需要提供缺失组件对应的文件。

- `packages/python.3.12.10.nupkg`
- `packages/hlae_2_193_2.zip`
- `packages/ffmpeg-9.1-essentials_build.zip`
- `packages/wheels/` 内放置 parser-win312.lock 所列的 Windows x64 CPython 3.12 依赖包

在 PowerShell 运行 `.\Install.cmd --offline` 并按 Y，离线模式不会向网络请求缺失的安装包。在线模式也会优先验证本地同名压缩包。校验失败请核实来源与版本，不要关闭校验。

工具位置特殊时，可让 Codex 创建或修改 `.local/paths.json`，只填要覆盖的项。示例路径需换成自己的可信本地路径。

```json
{
  "ffmpeg_bin": "E:/Tools/ffmpeg/bin",
  "hlae": "E:/Tools/HLAE",
  "parser_python": "E:/MyEditor/venv/Scripts/python.exe"
}
```

steam 指 Steam 根目录，cs2 指包含 game 的游戏根目录。本机 paths.json 指定的无效工具路径不会被便携安装自动覆盖。请先修正后再试。

## 维护与验证

```powershell
.\Start.cmd --check
.\Start.cmd --batch
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/setup_env.py doctor --json --seconds 60 --fps 240
python -I -B -X utf8 -m unittest discover -s tests -v
```

--check 只检查，不创建工作区。--batch 初始化但不下载。只有已获用户明确授权时可用 `.\Install.cmd --yes` 或 `.\Install.cmd --offline --yes`。退出码 0 表示基础检查通过，1 表示错误，2 表示待补齐，3 表示未找到 Python，4 表示解析器需要 3.12，5 表示用户取消。测试中故意用空离线目录模拟一次失败，以确认已有环境不被切换。

## 隐私与许可

公开包只包含源码、说明和测试。请勿分享 `.local`、`packages`、Demo、私人机位文件、Steam 账号配置和录制日志。反馈问题时提供已脱敏的报错、操作步骤与版本即可。

项目代码使用 [MIT](LICENSE)。未附带游戏、第三方工具、职业战队队标、选手照片或比赛录像。请自行确认素材的使用权限。
