# 02-B2-C1 / C2 · 分镜保护与多区域遮挡线索

在用户需要检查第三人称原片中的人物遮挡、动作是否看清时使用。先按 [主体追踪](tracking.md) 核实 tracking-v1 独立环境。只使用本地素材和已有依赖。参数与 [投影](projection.md) 相同，将 --projection 或 --track-subjects 换为 --check-occlusion。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py "计划/plan.json" --storyboard "本版/storyboard.json" --check-occlusion
```

可保留同版 --rhythm-demo、--library、--batch-report。与其他输出模式互斥。重新核对原片来源、机位和分镜版本，同一新目录生成投影、追踪及 occlusion.html、occlusion.json。无需启动游戏。失败时报告失败环节，禁止将无报告视作通过。

## 分镜保护规则

- 读取已校验分镜。按 kind、camera.move 和明确的面部特写构图生成 policy。原始目的、动作、入场出场、锁定项、保护 Tick 和事件另存，不回写分镜。自定义文字不能保证自动理解，规则与已确认要求冲突时以已确认要求为准，说明需人工复核。
- 登场保护头胸，跑动保护胸躯干，受闪与换枪保护肩胸，面部特写优先头部，越肩保护肩和关联人物。focus 是关联人物的三维投影范围，有可能不在画面内，也不必然是实际交火对象。手部、枪线、面部细节和飞行道具列入 manual，不声称已识别。
- 只在 mode 为 recorded 的段落分析画面。按 index、source、keys_digest 对应同版追踪与投影。原片帧号从零开始。samples 记录实际解码取样的 raw，signals 为观测分类，coverage 是保护区域可测情况。插值不算独立观测。可测仅说明投影位置和尺寸允许取样。头部视觉候选与固定投影分开，不能平移整个人体。
- 头、肩、胸、躯干、下肢分别估计区域。裁切过多、短边不足 12 像素、投影缺失或出画时说明限制。亮度中位数抵消整体明暗变化，结合局部色度、纹理、边缘与短时前后向光流。以主体外部特征估算背景运动，和区域平移、保留特征、相邻追踪样本的外观比较。光流、背景拟合或纹理不足时允许没有该证据。

## 解读与交付

1. 打开 occlusion.html，复看提示前后原片并关闭标记确认。青色为可测保护区，橙色为视觉头部候选。每段选择一组代表图，完整线索在展开项和 JSON。events 的 start、last 是首末观测点，均包含。不要把间隔内所有帧判成遮挡。
2. entry_candidate 需要开头多区与背景运动相符、外观变化、后续稳定观测和允许揭示式入场的分镜。action_candidate 需要上身持续跟随、头部异常、前后观测及相符动作意图。两者都需要复看。去掉上下文时仍可能有 environment_candidate、local_candidate 等视觉线索。regional_change 只提示保护区外观和运动同时变化。
3. unknown、small、no_head、light_change、缺少证据或保护区不可测，分别说明原因，不换算为遮挡率。没有触发提示也不能证明完整可见。给出镜头、原片帧号、判断依据与无法确认的部分。关注关键动作和用户锁定项。
4. 这里只做分区取证。未判定穿模、身份、最终严重度、成片持续时长或自动补录。不要因单条线索拒绝交付、替换素材或修改机位。
