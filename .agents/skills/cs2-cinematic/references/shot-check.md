# 03-3-C/D · 镜头与衔接合理性检查

默认只检查当前选片。带分镜运行 edit.py 生成时间线时输出 shot-check.html 和 shot-check.json，合并分镜执行预检状态。明确错误返回 2 并阻止本次渲染。已有成片的音画和交付核对仍用 [执行核对](consistency.md)。

使用 --check-motion 后，把本次 review.json 通过 --motion-review 传给同版时间线和 --render。原片检查 --check-sources 也可附此参数。保留同目录的 motion.json。程序核对计划、分镜、来源、时钟、切点和可查的机位，不自动搜索历史目录。单独运行 --check-sources 或 --check-motion 不包含完整分镜执行预检。报告中的 preflight 仅表示渲染前状态，交付时再读 consistency.json 的 delivery 结果。

已有报告时可用项目剪辑环境的 Python 单独合并证据。将占位符替换为同一版文件。后两个选项均可省略，review.json 旁需有配套 motion.json。

```text
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/shot_check.py PLAN --storyboard BOARD --timeline TIMELINE --source-qc SOURCE-QC --review REVIEW
```

- **明确错误**包括录制记录与指定对象或锁定关键帧冲突、采样时钟断开、剪断连杀保护区、击杀归属错误、原片质检错误。核对对应镜号、成片帧和可用的原片帧。输入证据混版则停止，不把不相干的检测结论套入本片。
- **建议复看**包括实录投影约 0.4 秒连续出画、高优先级运动异常、持续环境遮挡线索、相邻重复片段、连续交火回跳或漏段、连续动作切点速度倍率突变。先查看上下文，不据此自动重录。时间依据为 64 Tick 与 120 fps，原片帧从零起算。投影每秒约取 24 点，缺少轨迹或短暂出画不能判定拍错人。道具、受闪表演和最终观感仍要看画面。
- **编排提示**只标注非连续动作的时间倒回。不同视角、快速转身、正常闪白、转点省略或历史机位与后来设计不同，本身不表示已经出现错误。旧库、缺少录制数据或未附画面复核时说明覆盖限制。
- 这一步不生成视频，不评价美感，不自动修改或替换素材。独立命令仅核对记录，不证明视频文件仍在或成片听感已经通过。交付初稿时仅向用户指出有必要查看的问题和时间点。
