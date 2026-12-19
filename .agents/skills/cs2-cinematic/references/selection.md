# 固定选片、技术建议与回退 · 03-3-E1～E3

## 新工程有多条补录时

带分镜运行 `edit.py` 时会先匹配已确认的机位。多条实录只有一条匹配时采用该条。存在歧义时先输出 `retakes.html`，用同一 Demo 时刻的画面核实主体、遮挡和关键动作。运动检查或单独原片检查也会对同镜头多版本输出此页。配对图不保证主体可见，抽帧失败时要检查原片。

助手选定后在本次各步沿用 `--take S04=S04-CINE0123456789ab`，用实际镜号和素材目录名替换示例。每个镜头最多指定一次，多镜头可重复传参。指定项不能越过锁定机位、已有固定版本或同版批次核对。它仅对本次命令生效，不修改选片库。跨会话固定、对照替换和回退使用下面的步骤。

在工程根目录，用现有剪辑环境 Python 执行。助手负责把占位符替换成实际路径和编号。无需下载、录制、渲染或用户手写文件。所有操作只在本地。旧工程的 init、approve、recommend、rollback 和后续 edit.py 需沿用原 --library 映射。

```text
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/take_selection.py status PLAN --storyboard BOARD
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/take_selection.py init PLAN --storyboard BOARD --timeline TIMELINE
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/take_selection.py recommend PLAN --storyboard BOARD --versions VERSIONS
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/take_selection.py approve PLAN --storyboard BOARD --timeline APPROVED --expect HEAD
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/take_selection.py rollback PLAN --storyboard BOARD --expect HEAD
```

1. 只对已确认、可复现的单回合精修时间线建基准。init 不用于覆盖。用户明确保留指定镜头时追加 --protect S03 S08 等镜号。后续新增保护需保留已有清单。工程与终版分镜摘要共同决定选片库。新分镜、无分镜或尚未建库时不继承旧决定。测试所有命令可追加相同 --sandbox NAME，写入 .local/selection-tests，与正式库分离。
2. 用同一分镜运行 edit.py 会固定原片，重新核对视频、原声、录制记录和工程参数。继续传原队标、卡面、风格等参数。核对失败时停止，禁止按日期回退到其他录制。明确指定 --match 和 --replace 仍可对未保护镜头生成独立试验版，须使用当前基准作为对照且满足原有替换限制。普通导出不会采纳试验版。
3. VERSIONS 是 [实录对比](versions.md) 的 versions.json，旁边须有同版 comparison.json。recommend 重算对比并校验文件。保留 keep、用户保护 locked、证据不足 check、没有配对 unpaired、需要其他素材 need_source、候选建议 propose 分开说明。单个 reject 表示淘汰该备选。没有原版硬性错误就不推荐换片。保护交火、同源多段、画面存疑或时钟变化均留待复核。只在原问题消失且没有退化时提议替换，优先同机位、边界偏差小的候选。相同机位的既有端点或轨迹范围提示不否决已消除的独立面板问题。建议不会改变正式选片。
4. 用户明确确认另一份已审时间线后才可以 approve。先核对 01-D、原片质检及镜头与切点结果，不能将 propose 当作确认。只接受相同分镜、切点、击杀时间、后期参数和包装时序。approve 与 rollback 都用最近一次 status 显示的操作编号 HEAD，操作编号不同于采用版本号。回退前核对目标素材是否可用。切换后重新导出仍需原资源，不修改现有视频。
5. .local/selections 中 selection.json 指向当前快照和可回退版本。每个操作目录保留 history.json、decision.json，固定版本另存 snapshot.json。只保存原文件引用、摘要和时间线参数，完整工程的音频文件、外部 BGM、队标等不会被复制或自动找回。未完成的提交使用旧指针，下次读取时记录恢复。指针或快照损坏时停止，不删除目录或自行重建。不要分享本地库中的私人路径或素材信息。

仅有替换建议或明确要求历史诊断时做[局部对照](trial.md)。替换后仍须按正式交付流程验收画面并回听声音。局部检查不会自动采纳备选。
