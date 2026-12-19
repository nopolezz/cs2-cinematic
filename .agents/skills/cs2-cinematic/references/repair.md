# 离线修正决策与候选机位 · 03-1 / 03-2

本阶段只提出计划，不调用录制、渲染或素材替换。使用当前工程剪辑解释器及 scripts 下的 repair.py。输入同一份 plan.json、review 阶段的 storyboard.json 以及 [视觉质检](motion.md) 输出的 review.json，旁边须有同批 motion.json。没有 Demo 路径参数，不打开游戏。导航面只读本地地图文件。

```text
python -I -B -X utf8 repair.py PLAN --storyboard BOARD --review REVIEW
python -I -B -X utf8 repair.py PLAN --storyboard BOARD --review REVIEW --observations NOTES
```

可选 --survey 会在常规决策外对每个第三人称设计做机位演练。未触发修正的镜头不因演练而产生补录任务。每次输出新目录，保留原报告和所有旧素材。

## 复核意见由助手整理

1. 先打开 repair.html 和 review.html。核对原片、D1/D2、运动、主体投影、实录几何和分镜意图。逐段回看片段前后。证据不足保持复看，不要根据角色名称、检测框大小或最高分猜测病因。
2. 将输出的 observations-template.json 另存为本地 NOTES，保留 review_digest。在 observations 列表内追加对象。index 为从 1 开始的入剪片段序号，同一镜头可能有多段。source 必须逐字复制本次报告的来源，first 和 last 是该原片从 0 开始的帧号，含首尾。证据必须描述真实看到的动作。不要要求初学者手写 JSON。
3. 每条意见只覆盖看过的区间。可追加多条，彼此独立，不自动合并相互冲突的后期或机位提案。处理后回读新计划。优先窗口不会因普通“正常”意见被静默删除。任何级别都不能触发录制。以下示例仅示意字段，需换成本次真实数据。

```json
{"index":3,"source":"原片标签","first":521,"last":548,"issue":"obstruction","evidence":"镜头上移前，前景箱体挡住人物上半身。"}
```

## 可用判断

- L0 保留。normal、weapon、hud、actor、light、parallax 对应正常动作、枪械、界面、人物、光照、视差。仅表示当前未提出改动。
- L1 后期预案。dark / bright 的 factor 是曝光调整绝对值，默认 0.2 EV，最大 0.3。focus / framing 的 offset 为目标焦区或取景中心的横纵偏移量，按画面宽高归一化，右和下为正。单轴最多 0.04，裁切余量不足会转为机位评估。small 的 factor 是额外放大倍率，叠加原推镜限 1.08。hold 提供 edge（start 或 end）与 factor（秒数，最多 0.15）。pace 提供 0.85 至 1.15 的倍率。曝光和重构图为操作建议，不是现有渲染器的命令。post_patch 仍需复核变速、切点、焦区和上下文，不得直接覆盖既有分镜。
- L2 需要复看、受保护或提出机位候选。obstruction、wall、ground、close、small、framing 对应阻挡、疑似穿墙、贴地、主体过大、主体过小、构图偏移。audio 仅建议核对可见开火和原速音频锚点。第一人称不改机位，不移动准星和 UI。连续原片、关键动作和明确衔接不自动调整时钟。
- L3 原片故障。damaged、wrong_player、missing_action 需先检查同工程其他版本及动作覆盖。仅在复核确有此问题时使用，不能据此直接补录。

## 阅读机位预检

repair.json 中 clips 为片段决策，tasks 为各条意见和未解决窗口，ref 与 survey 指向 library。候选依据分镜计算的基准轨迹产生，每次只改 allow 允许且没有明确赋值的高度、距离和视场角，保持运动类型、相机侧别、作用点和 Tick。锁定轨迹不生成备选。自由文本锁定须逐项人工或 AI 对照，无法由关键词证明满足创意。

查看 baseline.same_recorded。false 说明原实录与分镜设计不同，null 表示无实录轨迹依据。此时只描述相对分镜设计的变化。selected 是优先预览轨迹摘要，不是入选素材。查看 blocked、notes、目标与道具参考点同框、转速和近裁面风险。没有导航数据时只列可能方案。导航面不能判断全部墙体、箱体或实际道具轨迹。需结合实拍才可确认修正成效。不得凭预检评分宣称修复成功、替换原片或自动调整锁定创意。
