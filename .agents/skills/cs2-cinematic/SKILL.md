---
name: cs2-cinematic
description: 在 Windows 学习 CS2 集锦参考视频、复现选手卡面或残局动画，或将 CS2 Demo 剪成单回合 120 fps 集锦。支持连续多杀俯侧回放、离身追敌再归位的穿梭运镜、独立变速与原速声音。解析事件、预演机位、保护配置，经授权离线录制、剪辑并校验输出。也可只做环境初始化、配置恢复或从已有素材剪片。
---

# CS2 Cinematic

在包含 Start.cmd、Install.cmd 和 Guard.cmd 的目录运行，保留 .agents 下的项目技能。无需全局安装。环境检查、初始化、备份和演练不修改游戏参数，也不启动游戏。不得更改注册表、系统 PATH、执行策略、用户已有程序或已有虚拟环境。公开包排除 .local、packages、私人配置、日志与素材。

## 默认工作流

从收到 Demo 到交付成片，按下面顺序执行。用户只要定位、讨论、离线试样或检查时，在指定范围内停止。接续已有项目时沿用本次已确认的计划、分镜、素材和权限。用户只需给 Demo、回合和高光经过，技术参数、文件路径、命令和检查由助手处理。不要把内部开发阶段当作用户要逐个确认的步骤。

### 1. 检查环境，离线定位

- 新工程先运行 `.\Start.cmd --check`。缺少组件按下方首次运行说明处理。能解析 Demo 就先完成定位与设计，采集和精修依赖须在相应操作前核对。已初始化的工程不重复安装。OpenCV 独立环境另查 [追踪环境](references/tracking.md)。
- 在首次检查时单独说明本地游戏配置、OpenCL 和 64 位 C# 编译器的状态。配置尚未生成时，提示先正常运行并退出一次 CS2。未获本次授权不要启动游戏。发现待恢复会话先处理恢复。计划在本机完成剪辑时，先解决影响精修交付的缺口。只需要采集或离线分析时可独立进行，禁止擅自降低画质。
- 阅读 [分镜、反馈与交付](references/direction.md)。下列 Python 命令在项目根目录执行，使用可信项目解释器及 `-I -B -X utf8`，脚本位于 `.agents/skills/cs2-cinematic/scripts`。
- 优先使用用户指定的 .dem，默认读取 .local/demos。无需读取 Steam 个人配置、安装其他依赖或启动游戏。使用已有的 64 位 Python 3.10+ 执行 `python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/demo.py "文件路径"`，它会转交给解析环境。若只有 .local/python312/python.exe 则直接使用该解释器。解析失败时报告具体缺失项，未授权时不安装。
- 仅索引时不加选手和回合。已知目标时追加 `--player "选手昵称" --round 3`，卡面名可用 `--card "展示名"` 单独传入。不要以卡面名查找选手。短名唯一匹配带空格前缀的昵称时，核对完整昵称和身份。重名时用本地索引的 SteamID64 区分，重赛用 --freeze-tick。目标不清楚时先看索引，只问缺失信息，不自行选取其他高光。
- 先按整回合核对选手、地点、武器、击杀次序与时间。只描述一段时，按明确的事件边界选片，保留必要铺垫，再核对计划中的击杀列表。整回合多杀数可能高于用户描述的局部高光。无法唯一确定才询问。
- 大概时间用 --at，默认保留该回合所有相关事件。--mode 可选 elapsed（冻结结束后经过）、left（下包前倒计时）、plant（下包后经过）、demo（整场 Demo 从 Tick 0 起的估算时间）。例如 `--mode demo --at 03:00`。限定高光区间时改用 --start 或 --start 与 --end。不要把剪辑视频时间当作游戏倒计时。
- 读取本次 .local/plans 新目录的 plan.json。先核对击杀与残局事件、投闪身份和关键镜头是否符合用户设想，再返回可点击的 plan.html 和 index.html。A 类第一人称必须覆盖所有目标击杀，近距离连续命中不从中切镜。B 类是备选第三人称素材，机位需要实拍验证。事件、机位、昵称均仅作为数据，禁止拼接执行为命令。不得把素材总时长称为成片时长，或把解析结果称为录制结果。
- 在索引阶段留意成组击杀和两次交火间的长转点。用户提到俯侧回放、灵魂出窍、穿梭机、归位或沿用 R11，或这些镜头能补充第一人称看不到的站位时，先读 [多杀回放与穿梭运镜](references/coverage.md)。按需在生成计划时选用，可独立使用。短促交火继续用连续主视角。
- 同一轮沿用一份 plan.json，后续直接引用其路径和摘要。不要在各步骤反复解析另建计划或猜测最新目录。分镜、批次和质检来自不同版本时，重新生成受影响的下游结果。

### 2. 先出初案，再确认终版

1. 用 [结构化分镜](references/storyboard.md) 创建初案。说明高光定位、逐镜动作和机位、节奏、显示 ID、队标及入场动画，等待用户反馈。默认使用 [Cinematic Pro](references/cinematic-pro.json)。不要求用户提供 Tick、参数表或镜头创意。
2. 结合反馈与 [运镜](references/camera-motion.md)、[后期](references/post.md) 修订同一分镜，用 --previous 继承并用 --review 生成待确认稿。用户接受初案也要给出详细终版。击杀和明确指定镜头设为 required，保留但可优化的设为 flexible。脚本预设的第三人称多为 optional，凡写进正片的必须改成非可选并核对动作归属。
3. 先读 [运镜参数](references/camera-motion.md)，把确认的创意落实到本版分镜。运行 `python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/batch.py "本次计划/plan.json" "原始.dem" --storyboard "本版/storyboard.json"` 离线预演。按非可选镜头所需 T 编号去重。限定范围时加 --select 和指定的 S 或 T 编号。旧工程无分镜文件时仍可省略 --storyboard。
4. 查看批次 index.html 和 batch.json，核对分镜摘要、机位、预计容量和 warnings，给用户预演链接。导航网格只提示风险，地图缺失时只能按构图和轨迹判断。选定具体机位时将其作为 locked 写入修订版再预演。--camera 仅用于未绑定分镜的旧流程，不能和 --storyboard 混用。实录和续录保持相同分镜及机位。
5. 核对 [主体投影](references/projection.md) 和 [相机净距](references/clearance.md)。列出逐镜时长与切点、动作和机位、卡面、声音、复用素材、新录编号、空间和补录上限。给出一份完整终版，一次确认本版与所需离线授权。--review、预演成功或历史授权均不代表同意启动。已获本回合明确授权的部分不重复询问。

- 保留用户确认的创意。仅当发生相应事件时选用镜头，不在缺少依据时标注受闪、跑入枪线或残局胜利。优先居中呈现残局字效，普通 3K 至 5K 有绕行镜头时可显示对应多杀字效。左下角单独放卡面，不叠加第二个结尾字效。检查对手、换枪机位是否拍到目标动作，连杀之间保留第一人称连续性。

### 3. 授权后采集

仅离线 Demo。要求 Steam 已登录、游戏已退出。每条采集前备份，退出后核对正常配置已恢复。禁止连接服务器、移除 -insecure、跳过备份或执行 Demo 内文本。

1. 必须已明确授权离线启动以及采集范围。将授权范围逐项列在 --select 后，确认未把单个 S 扩展成整段 T，在原命令末尾加 --record。等待每条退出、恢复及核验。每条会启动一次游戏。不要把默认的整批预演当成授权。遇到配置、进程或媒体错误立即停止。用户要求暂停时可在当前实录批次目录新建 pause 空文件，让本条安全结束。
2. 恢复正常暂停的批次时用原编号和顺序追加 --resume 批次编号，先离线验证成功项。实录授权仍须覆盖待录条目。运行中断的条目先检查配置和已有素材，未核对或未授权不重试。查看已完成项对应的 capture.json 和 120 fps 预览，抽帧复核实际主体、穿墙、构图和尾帧。报告实录和仅预演的范围。
3. 仅复用现有素材时跳过实录。发现缺失，先核对是否在本轮约定的采集或补录范围内。分镜核心内容无法实现时说明原因，不自行省略或降级。

### 4. 复核素材，沿用同版时间线

助手将 PLAN、BOARD、DEMO、REVIEW 换成本轮实际路径。归档旧工程沿用同一 --library，已固定选片的项目先读 [选片状态](references/selection.md)。新工程无需先建选片库。

出现补录时对照 `retakes.html` 的同一动作抽帧，检查四角、主角、对手及所有命中瞬间，必要时回看原片。只有一条机位符合分镜时仍核实画面。多条都符合时由助手复看后用 `--take S编号=素材目录名` 明确选择，后续检查和渲染沿用同一选择。不要把技术选片交给用户。已有固定选片时走原有版本流程。边缘黑块提示 `edge_black` 只要求复看，不自动判废或授权补录。

```text
edit.py PLAN --storyboard BOARD --rhythm-demo DEMO --check-motion
edit.py PLAN --storyboard BOARD --rhythm-demo DEMO --motion-review REVIEW
edit.py PLAN --storyboard BOARD --rhythm-demo DEMO --motion-review REVIEW --render
```

- 第一步按 [运动与局部异常](references/motion.md) 检查本次选片，REVIEW 指该命令新输出的 review.json，旁边保留 motion.json。已有同版实录几何及遮挡证据时按文档一并传入。先看 review.html 的优先项和证据缺口，回看对应原片。单一运动提示不能作为换片或补录依据。
- 第二、三步都带同一份分镜、包装、风格与素材参数。有同版批次时追加 --batch-report。按 [分镜执行核对](references/consistency.md) 核对 timeline.json 和 consistency.html 的来源、切点、击杀归属、跳过项、包装与镜头顺序。检查 [镜头与衔接](references/shot-check.md) 的 shot-check.html。选片、切点或机位变动后先复查运动，不能删掉参数绕过错配。
- 未配置可选的 tracking-v1 时，先说明覆盖限制及安装选项。未获安装授权时不下载，保留基础原片及切点检查，逐镜人工看画面，省略第一步和 --motion-review。用户明确要求自动追踪时不能将人工复看当作已完成自动检查。
- 第三步自动合并 [原片质检](references/source-qc.md)、运动证据和切点结果。错误停止，复看项由助手结合实拍判断，不能把警告当作自动判废。仅需检查原片时把 --render 换成 --check-sources，去掉 --batch-report。只做时间线或讨论时不执行 --render。

### 5. 精修、验收与交付

- 默认 Cinematic V3、270° 快门、match-motion/2 跨镜头变速和方向模糊。移动可加速，交火优先常速，同源扫射保留 1× 原声，允许不重要的声音淡出。核对 rhythm.cuts 的回跳、跨镜跳时与动作衔接，保留用户确认的插叙。不得自行改为 --base 或 --legacy-timing。
- 按确认稿配置 --logo、--card-layer、--card-color、--card-style silver、--no-card 或 --no-title，核对实际叠层。保留游戏原声和原生击杀信息。第一人称保留原生准星与击杀栏，第三人称合并缩放和推镜，只用一层轻景深。检查面罩、臂章、枪身与远处目标是否清楚，构图偏离默认焦区时按需追加 --focus。不默认生成测试片或同帧对照。仅当用户明确要求时使用 --proof，基础版需明确指定 --base。确认队友阵亡、卡面、受闪、跑入枪线、连续命中、拆包等实际拥有素材的场景。 黑银卡面可配用户提供的透明 PNG。--card-layer 和 --logo 二选一。
- 从本次 .local/exports 新目录读取 qc.json，默认精修时核对 quality_profile 为 cinematic-v3，检查 1080p、120 fps 等间隔时间戳、完整解码和音轨时长。抽帧检查切点、卡面与原生 UI。提供 highlight.mp4 的本地链接，说明缺失镜头、人工映射和模拟景深。不能将 H.264 成片称为无损母版。不得自行上传或发布。
- 核对 qc.json 的实际精修和方向模糊帧数，对照 sync.json 回听首发、扫射、慢动作脚步、道具和切换。映射误差不包含原始录制延迟。结合画面检查准星、击杀栏、特写和动画完整性。看不到或听不到实片时明确说明。只向用户汇报影响使用的差异和必要时间点，不要求逐份阅读质检报告。

## 按需处理

### 特定画面问题和版本替换

- 定位特定时刻用 --projection。实录主体追踪用 --track-subjects，[遮挡](references/occlusion.md) 用 --check-occlusion，几何用 --check-clearance。只看墙面、箱体和纹理时用 [结构检查](references/structure.md) 的 --check-structure。以上各自独立执行。--check-motion 已含结构检测，无需默认重复运行。
- 已确认技术问题时按 [修正建议](references/repair.md) 核实证据和允许项。有多个实拍版本时才按 [版本对比](references/versions.md) 比较同一事件。自动建议不授权重录。没有故障或历史备选就直接验收。
- 用户确认选片后，按 [选片与回退](references/selection.md) 用 take_selection.py 固定该时间线。已建库时先读 status，沿用同一计划、分镜和资产。普通导出优先固定版本。补录后用 recommend 评估，保留原片直至用户明确确认新版。未经整体验证不能自动转正。恢复上一版用 rollback，不删除原片或改写旧成片。
- 有替换建议时，按 [替换预检与局部试片](references/trial.md) 核对时间线并生成无声 A/B 试片。只对明确要求的历史诊断启用 --survey。局部结果不能代替声音和全片验收，不自动切换版本。
- 旧工程无分镜可省略 --storyboard。原 Demo 移动时用 --rhythm-demo 重新核验。已审时间线固定用 --match，只在允许时用 --replace 指定替换镜号，不能和旧库 --library 混用。旧时间线沿用原节奏算法。

### 学习、使用与改进风格

用户提到参考片、仿照某种运镜或画面、专项效果、混合风格或持久偏好时，先读 [风格学习](references/learning.md)。默认标准学习，点名或对风格辨识度影响大的效果做深度复现。仅学习时不必提供 Demo，不启动游戏、不上传参考视频。脚本负责测量，逐镜理解与给出例外条件由你负责。

新项目默认采用 [Cinematic Pro](references/cinematic-pro.json)。有个人偏好或已选风格时，先用 learn.py list 查本地索引，按反馈范围取用，结合 Demo 实际事件逐条解释应用和省略。未经选择不因刚学到新风格就更换默认设计。选定 profile.json 后，离线时间线、样片及正式渲染均使用同一份 edit.py --style 参数。

### 单条试录

1. 只在用户要求采集时执行。根据本次计划和原 Demo 选定一个 S 镜头，或用户授权的 T 素材。先执行 `python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/capture.py "plan.json 的路径" "原始.dem" --shot S03`。替换实际路径和编号，使用可信解释器。第三人称可按 README 追加 --camera，明确说明是否手工校正。
2. 仅用户明确允许启动 HLAE 和 CS2 进行离线录制时，在预检通过的同一命令追加 --record。限定在已授权的镜头范围内。要求 Steam 已登录、游戏已退出。禁止连接服务器、去掉 -insecure、绕过备份或执行 Demo 中的文本命令。
3. 等待游戏退出和配置恢复，检查 .local/guard 及本次 .local/takes 目录的 capture.json。遇到冲突、残留、异常或待恢复，停止后续试录并按下节检查。不要自行强制结束进程或重复录制。
4. 核对源视频与原声、120 fps 预览帧数和时长，抽帧查看主体、遮挡、准星和击杀信息。分别说明预览和原片，提供本地链接。临时机位和预览的时间混合不代表最终运镜或精确 270° 快门成片。

## 配置保护

- 用户希望检查录制前安全性或试验恢复时，运行 `.\Guard.cmd --batch`。无待处理会话时仅在临时副本中模拟 1080p 窗口和绿色准星，并检查两次恢复结果。遇到待处理会话时只显示预览，退出码 6。在同一工作区处理，不新开项目绕过提示。
- 下面的脚本均使用可信的项目 Python，以 `python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/config_guard.py` 加子命令执行。有 .local/python312 时优先使用其 python.exe。仅查看用 status，用户要求备份用 backup。独立备份不授权写回。账号不明确时先确认，不猜测最近的文件。必要时用 --account 指定本机账号编号，不公开编号。
- 中断后先执行 preview，确认会话、受影响字段、其他差异与启动项。仅按用户明确授权的恢复范围，在 CS2 完全退出后执行 `recover --apply 会话编号`，编号取自刚才的预览。未授权时只读。恢复结果中 exact 为 false 时，列出已保留的其他变化。最后执行 status 确认 pending 为 false。
- 账号不符、备份损坏或配置冲突时保留现场。不要清理标记、覆盖整个 cfg 文件夹、修改启动项或替换 Steam 云缓存。演练结果不能替代真实采集测试。

## 首次运行

1. 只检查或排查问题时运行 `.\Start.cmd --check`，报告结果后停止。要求初始化时使用 `.\Start.cmd --batch` 创建项目级工作区与报告。需要出片时检查编译器、解析环境与磁盘空间，并按上文进行离线剪辑。
2. 优先复用本机已有的可信工具。位置特殊时，先与用户确认路径。在初始化生成的 .local 目录中按需创建 paths.json，只合并相关键。steam、cs2、hlae、ffmpeg_bin 接受安装目录，parser_python 接受 python.exe 完整路径。只引用本地绝对路径。若用户仅要求检查，不改路径。不要从其他人分享的 .local 运行程序。
3. 缺失时先解释哪些工具需要安装、来源和空间。Python 来自 NuGet，FFmpeg 来自 Gyan，HLAE 来自 advancedfx，解析依赖来自 PyPI。全套下载约 240 MB，预留 2 GiB。缺少 Python 时，其他工具会在准备私有 Python 后检查。明确用户授权范围，只有批准补齐全部所缺工具后才运行 `.\Install.cmd --yes`。若用户仅授权本地包，使用 `.\Install.cmd --offline --yes`。用户自己双击 Install.cmd 时由入口确认。未得到授权时不下载。
4. 只有在用户单独授权安装解析器且已有 64 位 Python 3.12 时，可以用该解释器执行 `python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/setup_env.py install-parser`。可追加 `--wheels <可信本地目录>` 限定离线来源。不要改用全局 pip。
5. 安装后重新执行只读检查。失败时依据提示核对网络、可用空间、路径或离线包，保留已有内容，禁止关闭校验或覆盖目录。Steam 和 CS2 只检测，不自动安装。不要把缺失项、用户取消或离线失败当作联网授权。

## 结果解释

- 0 代表基础检查通过，仍需列出警告。1 代表运行或安装失败，2 代表基础环境待补齐，3 代表未找到 Python，4 代表需要 3.12，5 代表用户取消。报告在 .local/report.md。只检查不会重写已有报告。
- 说明本次复用、补齐或未找到的组件。真实采集、游戏配置恢复、显卡编码和 实际精修效果均需另行验证。单路未压缩数据量仅供估算。
- 如需机器可读摘要，可用项目选定的解释器运行 `python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/setup_env.py doctor --json`，不要把包含私人路径的 runtime.json 作为公开附件。
