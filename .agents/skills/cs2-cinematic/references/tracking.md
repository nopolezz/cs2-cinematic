# 02-B2-A / B · 离线主体定位与连续追踪

先读 [02-B1](projection.md)。适用于已录制的第三人称镜头，原片 1920×1080，Demo 时钟 64 Tick/s。只处理 target 的头部候选区域。第一人称、缺实录机位的历史片段和其他无证据片段只保留时钟。不得用预演机位填补。不要据此自动改镜头、认定遮挡、认定选手身份或触发补录。

## 环境与运行

从项目根目录执行。先检查 .local 已初始化且无待恢复的录制会话，确认已装的 Python 3.12 x64。检查 .local/envs/tracking-v1/Scripts/python.exe 能否在 -I -B 下导入 cv2、numpy。已有环境可用时直接复用。缺失时向用户说明下载与隔离位置，获得安装授权后，仅当 tracking-v1 目录不存在且父目录没有链接、联接时才新建。已有目录损坏或冲突时停止并说明，勿覆盖。不要在解析器、剪辑环境或系统 Python 中安装依赖。

```powershell
python -I -B -m venv .local/envs/tracking-v1
& .local/envs/tracking-v1/Scripts/python.exe -I -B -m pip --isolated --disable-pip-version-check install --no-cache-dir --only-binary=:all: --index-url https://pypi.org/simple opencv-python-headless==4.12.0.88 numpy==2.2.6
& .local/envs/tracking-v1/Scripts/python.exe -I -B -m pip check
& .local/envs/tracking-v1/Scripts/python.exe -I -B -c "import cv2,numpy;print(cv2.__version__, numpy.__version__)"
```

沿用同版分镜、Demo 和素材选项，把 --projection 换成 --track-subjects。不要并用渲染、补录、旧版节奏、替换或其他检查开关。

```powershell
python -I -B -X utf8 .agents/skills/cs2-cinematic/scripts/edit.py "计划/plan.json" --storyboard "本版/storyboard.json" --track-subjects
```

剪辑环境生成新的 projection.json 和抽样，专用子进程按原片绝对帧顺序解码。只在新增导出目录写报告，不改原片和已确认的时间线。追踪失败时检查环境和录制来源，已完成的投影仍可查看。

## 看结果

- 返回 tracking.html。橙色十字是投影，青色椭圆是视觉候选区。关闭标记核对人物、头盔与背景。检查转身、越肩、多人、远景和抬手等易错位置。近景裁切并不表示失败。
- tracking.json 按片段 index 对应 projection.json。rows 以原片绝对帧号减 first 索引。output 是每个成片帧及代表原片帧，详细快门范围和 Tick 看投影表。head 和 roi 是原片像素坐标，roi 按投影尺度估算，不是精确分割。不要把头部偏移套到全身或已裁切变焦的成片。
- located 是单帧定位，tracked 是前后向光流和 RANSAC 支持的连续估计。两者分开统计。interpolated 只在连续关联的两个观测之间短时插值。uncertain 是画面证据不足，unsampled 是未测且未安全插值，excluded 表示没有可用的头部投影。后三者无视觉坐标，不能用 prior 假充观测。
- 按头胸间距估算搜索尺度。普通片段在 960×540 上处理，远景小目标保留原分辨率。常规 60 次/秒，事件附近约 120 次/秒，快速位移加密，极小目标逐帧分析。轮廓分数 contour 和光流内点数 inliers 只用于排查，不是正确率。低纹理、明暗突变、手臂和背景都可能造成误差或停报。长时间断开后的单帧定位不代表已找回原身份。
- 回归测试用独立解释器运行 `-I -B -m unittest discover -s tests -p test_tracking.py`。真实项目验证要分别报告有画面依据、插值、缺失的数量，并注明抽查标注的来源与局限。
