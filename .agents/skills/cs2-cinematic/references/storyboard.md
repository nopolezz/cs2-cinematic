# 结构化离线分镜

旧数据中的 `mode: B` 表示结构化分镜格式，三种工作流都能使用。工作流由工程清单单独记录。默认加 `--json-only`，只保存 storyboard.json。下文的网页链接仅适用于明确要求网页时。

用本次 plan.json 和自然语言反馈生成分镜。由助手根据事件编写修改文件，用户无需编辑 JSON。命令中的路径均指本次项目。脚本仅用 Python 标准库。只做索引、只讨论或播放旧片无需写入。

## 初案和修订

在项目根目录运行，Python 选用项目已有的解释器。

```powershell
$script = '.agents/skills/cs2-cinematic/scripts/storyboard.py'
$plan = '本次计划目录/plan.json'
python -I -B -X utf8 $script $plan --brief '初案.json' --note '说明这段戏最值得看的动作'
python -I -B -X utf8 $script $plan --previous '上一版目录/storyboard.json' --brief '本轮修改.json' --note '列出反馈对应的镜头和处理' --review
python -I -B -X utf8 $script $plan --check '新版本目录/storyboard.json'
```

无修改的起点可以省略 --brief。通用初始值只是候选，先结合事件补齐真实构图、动作、切换和强弱关系，不能把占位建议直接当终版。每次都从上一份文件修订。仅改一镜时保留其他决定并检查相邻镜头。返回新目录中的 index.html，告知版本和摘要。默认存放在计划目录的 storyboards 下，可用 --out 选择独立目录。修订继承决策，数组整体替换，新增锁定要求时保留旧条目。用户没有撤销的要求不能擅自删除。摘要用于检测意外错配，不能证明授权。

## 修改文件

仅填写变化字段。下面编号只作示例，需先查当次计划。S14 的对象应与后一名对手一致，S15 应覆盖完整连杀。

```json
{
  "shots": {
    "S14": {
      "level": "required",
      "purpose": "交代第四名对手如何进入枪线",
      "action": "拍到对手从掩体跑出",
      "framing": "侧前方中近景",
      "movement": "低机位横移",
      "entry": "第二杀之后",
      "exit": "第三杀保护区开始前",
      "after": ["S13"],
      "direct_next": "S15",
      "locks": ["保留跑动方向", "直接切回第一人称"],
      "allow": ["distance", "height", "focus"]
    }
  },
  "graphics": {"title": "1v5", "card": "展示名", "style": "沿用已确认的队标与配色"}
}
```

- required 必须保留，明确创意写入 locks。flexible 仍保留动作，仅优化允许的细节。optional 可省略，适合备选。各级仅在 allow 中调整，空数组表示不自主调整。height、distance、fov 仅第三人称可用，另有 cut、pace、focus、grade。允许项不能覆盖锁定的条件。
- 文字字段另有 speed、audio、look、fallback。estimate_frames 是预计入剪帧数，按 120 fps 表示，不确定时为 null。window 是原始候选区间，含首尾 Tick。没有实录时不要视为成片时长。
- order 重排时提供全部候选编号，不能漏项。after 和 before 约束先后，direct_next 要求下一镜直接衔接，next_candidate 只是候选顺序。保护区来自计划，连杀整组不可拆。仅在创意明确时，用 owners 将原主视角组映射到同一交火且完整覆盖保护区的越肩镜头，并标记新承担方 required。原第一人称可以保留作备用。
- graphics 下的 title 取本次检测到的残局或多杀文案，null 表示不显示。card 是展示名，null 表示不显示，style 和 placement 记录视觉要求。身份始终沿用 plan.player。无对应镜头、人物或动作不符时，先修正候选计划并重新对照，不把其他镜头改名冒充。
- --review 只表示终版待确认。核对通过仅代表分镜结构、计划关联和字段约束一致。文字语义、画面可行性仍需人工或助手复核。按 direction.md 补充完整终版、技术细节与本次授权范围。只有用户明确确认后才能在授权范围内执行。batch.py 保留 plan.json 并追加 --storyboard，详见 [运镜参数](camera-motion.md)。edit.py 同时读取 plan.json 和本版分镜，见 [后期参数](post.md)。
