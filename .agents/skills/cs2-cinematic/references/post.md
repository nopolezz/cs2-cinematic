# B 模式 · 01-C 后期参数

连续回放和转点运镜按 [多杀回放与穿梭运镜](coverage.md) 约定配置。普通变速用 `pace`，已按成片秒数设计的穿梭镜头用 `flight`。同一镜头只使用一种时间映射。

用户说“绕后再快点，开枪时回到原速，卡面留到下一镜”，助手先核对镜号、交火区间和相邻动作，在 [分镜](storyboard.md) 的修改文件写入参数，给用户看自然语言说明和版本页。按 locks 和 allow 限定自主调整范围。未获确认的改动标为提案。禁止用文字字段自动推断数值或把结构通过视为录制授权。

## 修改示例

示例假设首镜绕行，第二镜展示选手，标题和 ID 沿用上一版。按实际镜号和有效长度改写。

```json
{
  "shots": {
    "S01": {
      "speed": "绕行中段提速，接近交火时回落",
      "post": {
        "pace": [[0, 1], [0.4, 1.65], [0.8, 1.55], [1, 1]],
        "shutter": 270, "motion": 1,
        "focus": {"lift": 0.18}, "gain_db": -3, "fade_ms": 180
      }
    }
  },
  "graphics": {"design": {
    "title": {"shot": "S01", "anchor": "end", "offset": -190, "frames": 174},
    "card": {"shot": "S02", "anchor": "start", "offset": 3, "frames": 192},
    "card_style": "silver", "color": "#CAD1DC"
  }}
}
```

## 口头意见怎样落实

- **取舍与切点**　按分镜顺序入剪，required 和 flexible 都要有素材。optional 本轮跳过，需使用时先修订级别。默认沿用自动切点。精确剪裁用 post.trim 数组，填原 Demo 的起止 Tick，包含起点、不含终点。不得截断连杀保护区。越肩切回用 camera.match_tick，前镜出点与后镜入点一致。
- **节奏**　省略 pace 时继续使用跨镜头节奏。自定义时用 2 至 32 对 [原片进度, 目标倍率]，进度从 0 严格递增到 1，倍率 0.6 至 2.2。按同一镜头实际使用的各段源时长累计进度。快速画面自动限制提速，交火等保护窗口回到原速。以时间线 edges 为准，estimate_frames 仅作预估。
- **动感与清晰度**　shutter 为 180 至 360 的整数角度，默认 270。motion 为额外方向模糊强度，默认 1，范围 0 至 1.5。设 0 仍保留快门采样。仅在支持的镜头和有效运动帧生效。保持默认精修，第一人称 focus 仅可设 push（0 至 0.085）。第三人称另可设 start、end（归一化中心 x、y 及宽高半径，半径至少 0.04）、blur（0 至 8）、lift（0 至 0.45）和 rack（布尔值）。
- **声音**　原生游戏声保持原速，按事件映射处理衔接。gain_db 为 −24 至 0，fade_ms 为 0 至 2000 的整数。整镜只淡出一次，片尾给已识别事件留 120 毫秒，空间不足时缩短或取消淡出。复核 sync.json 及实际听感，逐处听慢镜头中的枪声、脚步、道具和切点。未识别的声音需另行试听。此处不调整 BGM。
- **字效与卡面**　graphics.title 与 graphics.card 设为 null 可分别关闭。design 中两项各自指定非备用镜头、120 fps 下的偏移 offset（±1200 帧）及 frames（12 至 1200）。起点可取 start、end 或用 tick 替代 anchor，将事件映射到变速后的帧。两层不得重叠或越出全片。未设时沿用自动窗口，找不到窗口须修订。card_style 支持 classic、silver、custom，color 用 #RRGGBB。需要固定素材时把本地队标或透明卡面的 SHA-256 小写摘要填入 asset，执行时用 --logo 或 --card-layer。custom 要求后者，已烘焙的文字与颜色需人工核对。
- **修订**　用 --previous 继承上一版。post、focus 和 design 可只改一个字段，传空对象重置该组。数组、单个入场锚点整项替换。复核原有锁定要求和未变化的镜头。

## 离线核对

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py "本次计划/plan.json" --storyboard "本版/storyboard.json"
```

缺少路径时按需追加 --rhythm-demo、--library 和已核实的包装资源。不得搭配 --base 或 --legacy-timing。检查 timeline.json 的 storyboard.digest、clips、kills、overlays、rhythm.cuts、焦区和剪接帧，逐项解释自动保护导致的变化。局部替换且原时间线要求锁定时才使用 --match。缺素材、参数冲突或与旧素材机位不符时明确报告。时间线不证明历史素材由新机位录出。按授权范围决定是否追加 --proof 或 --render，始终保留同版分镜和相同资源参数。
