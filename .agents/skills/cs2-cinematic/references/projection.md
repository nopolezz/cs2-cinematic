# 02-B1 · 主体投影与时间映射

全程可离线执行。读取本地计划、分镜与已采集原片，保留游戏配置和已有成片。和 01-B 预演、01-C 变速以及 02-A 原片检查配合使用。

## 操作

1. 只有计划和分镜时，按 [机位预演](camera-motion.md) 执行带 --storyboard 的离线批次，不加 --record。新目录的 projection-design.json 记录第三人称设计机位逐 Tick 统计和入点、事件、出点的投影。未渲染画面。
2. 已有素材时，以默认剪辑流程重新解析原片来源及时间线。运行下方命令。可附加同版 --batch-report、--rhythm-demo、--library。未指定批次时，按当前导航数据重新生成设计候选，已录机位仍从 capture.json 读取。无需包装素材，不混用 --match、--legacy-timing、--audit、--render、--check-sources 或 --proof。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py "计划/plan.json" --storyboard "本版/storyboard.json" --projection
```

3. 查看新导出目录里的 projection.html。输入 Demo Tick、120 fps 帧号或当前片段内的原片绝对帧号。回放可能多次使用同一 Tick。点击命中项定位片段，核实下方标明的抽帧号，页面展示最近的代表画面。给用户返回报告链接、覆盖范围和需复看的特殊镜头。
4. projection.json 保存详细数据。录制日志的 START 用于原片时间起点，旧工程取已核实的映射表。每个片段的时间区间左闭右开。frames 中 interval 是未裁快门的原片时间区间，exposure 是按采样器的快门角及 256 级权重取整后实际混入的首尾原片帧，含两端。raw 和 tick 对应代表原片帧，center_tick 是时间区间中点。查击杀以 kills、events 和变速边界为准。原片帧中心归属由 frame_for_source 计算，实际贡献帧用 exposures_for_source 查询，可能跨两帧，也可能未被采样。
5. 仅对录制证据相符的第三人称计算 raw_projection。数组按原片帧号减 first 索引。target 是指定人物，focus 是关联人物，event_point 仅表示已知事件的固定世界位置，不能充当道具飞行轨迹。box 为未裁剪的估算外框，clipped 为与 1920×1080 原片的交集，均为左上及右下坐标。marks 是人体近似参考点。需要成片像素坐标时还要应用后期变焦、位移等变换。
6. 设计端和原片端分别使用自己的机位。以 eye、look_at、roll 和 fov 插值，按项目样本的 4:3 基准估算镜头，再投影到 16:9。人体范围使用足底位置、朝向及蹲伏插值，缺失朝向时扩大水平范围。无游戏骨骼、深度缓冲或逐帧实录相机回读。近距离前倾、受击及道具姿态会产生明显偏差。镜头关键帧之外标注 camera_held，人物轨迹外、死亡过渡、样本缺口不延伸估算。第一人称和缺少结构化实录机位的历史段只提供时间映射。
7. partial 表示估算框跨过边缘，特写和越肩镜头可能符合设计。inside 也不能证明画面中确实可见。机位、原片与旧成片来源的严格一致性须另看 [01-D](consistency.md)。未经用户确认，不因框偏移替换原片或调整已确认的机位。
