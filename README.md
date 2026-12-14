# beat-sync

> 分析音频的节拍点，导出卡点时间戳清单，照着切画面就行——不用再对着波形一帧一帧找鼓点。
>
> Detect audio beats and export cut-point timestamps (SRT/CSV/TXT/JSON) for video editing.

## 这是什么 / 适合谁

剪视频时最耗时间的活之一，是把画面切换点对齐到音乐的鼓点上（俗称「卡点」）：听一遍、暂停、拖时间轴、再听一遍……beat-sync 把这一步自动化：

1. 你给它一首歌（mp3 / wav / m4a / flac 等）；
2. 它分析出每一拍出现的时间（比如 `00:00.500`、`00:01.000`、`00:01.500`……）；
3. 它把这些时间点导出成一份清单——最推荐 **SRT 字幕文件**：把 SRT 导入剪映 / Premiere 等剪辑软件当字幕轨，时间轴上每个鼓点处都会出现一条「卡点 N」标记，你照着标记切画面、加转场、踩点换图即可。

适合谁：

- 做短视频、漫剧、混剪、舞蹈 / 旅行卡点视频的剪辑者，想省掉手动找鼓点的时间；
- 用剪映等软件、希望画面切换严格踩在节拍上的人；
- 想把「节拍时间点」喂给自己脚本 / 流水线（自动切片、自动生成字幕、批量处理）的开发者——JSON / CSV 导出就是为你准备的。

它**不是**剪辑软件本身，也不会替你切视频；它只负责把「哪里是拍子」算准、列清楚。

## 典型使用场景

**场景一：短视频卡点混剪。** BGM 是 mp3，一条命令导出 SRT，导入剪映当字幕轨，照着「卡点」标记一刀一刀切素材，画面和鼓点严丝合缝：

```bash
python -m beat_sync bgm.mp3 --format srt -o beats.srt
```

**场景二：切得太密？每小节切一次。** 一拍一切太碎时，用 `--every 4` 只保留每 4 拍一个卡点（4/4 拍正好一小节一个），节奏立刻稳重下来；`--every 2` 则是每两拍切一次：

```bash
python -m beat_sync bgm.mp3 --format srt --every 4 -o beats.srt
```

**场景三：批量 / 自动化流水线。** 导出 JSON 或 CSV，自己的脚本读进去做自动切片、生成标记、算 BPM 分组素材：

```bash
python -m beat_sync bgm.wav --format json -o beats.json
python -m beat_sync bgm.wav --format csv  -o beats.csv
```

## 快速开始

### 方式 A：零安装，先玩 WAV（内置检测器）

项目主体是**纯 Python 标准库**，克隆下来就能跑。内置的能量包络检测器可直接分析 WAV 文件，不需要装任何东西：

```bash
git clone https://github.com/123l456933/beat-sync.git
cd beat-sync

# 先生成一个 120 BPM 的演示音频（标准库生成，无需下载素材）
python examples/make_demo_wav.py demo.wav

# 分析它，导出 SRT 卡点清单
python -m beat_sync demo.wav --format srt -o beats.srt
cat beats.srt
```

输出长这样（每条字幕的开始时间就是一个鼓点）：

```text
1
00:00:00,500 --> 00:00:00,800
卡点 1

2
00:00:01,000 --> 00:00:01,300
卡点 2
```

### 方式 B：分析 mp3 等真实歌曲（装 librosa）

真实歌曲大多是 mp3 / m4a，节拍也比演示音频复杂得多，这时用 [librosa](https://librosa.org) 做节拍跟踪（它是**可选依赖**，不装不影响方式 A）：

```bash
pip install librosa
# 或者连同本项目一起装：
pip install ".[librosa]"

python -m beat_sync song.mp3 --format srt -o beats.srt
python -m beat_sync song.mp3 --every 2 --offset 0.1 --format csv -o beats.csv
```

没装 librosa 又喂了 mp3 时，程序不会甩你一脸报错堆栈，而是直接告诉你该装什么、或者怎么用 WAV 兜底。

### 作为库使用

```python
from beat_sync import EnergyEnvelopeDetector, filter_every, to_srt

beats = EnergyEnvelopeDetector().detect("demo.wav")  # [0.5, 1.0, 1.5, ...]
beats = filter_every(beats, every=2)                  # 每 2 拍一个卡点
print(to_srt(beats))                                  # SRT 文本
```

## 功能说明

### 命令行参数

| 参数 | 说明 | 默认 |
| --- | --- | --- |
| `audio` | 音频文件路径（位置参数，必填） | — |
| `--format {srt,csv,txt,json}` | 导出格式 | 按 `-o` 后缀推断，否则 `txt` |
| `-o, --output PATH` | 输出文件；不写则打印到终端 | 终端 |
| `--every N` | 每 N 拍保留一个卡点（`4` ≈ 一小节切一次） | `1` |
| `--offset SECONDS` | 所有卡点整体偏移的秒数，可为负（提前切） | `0` |
| `--detector {auto,librosa,energy}` | 检测器选择，见下 | `auto` |

运行结束会在终端打印一行摘要，例如：`检测器 energy，共 15 个卡点，估算 BPM ≈ 120.0，已写入 beats.srt`。

### 两种检测器（可插拔）

节拍检测被做成一个小接口（`BeatDetector` 协议：`detect(path) -> list[float]`），内置两个实现：

- **`librosa`**：基于 librosa 的 beat tracking，精度高，支持 mp3 / m4a / flac / wav 等格式，适合真实歌曲。需要 `pip install librosa`。
- **`energy`**：纯标准库兜底检测器。用 `wave` 模块读 WAV，算能量包络、找能量突增的峰值（鼓点处响度会突然跳起来），再精修到采样级时间。只支持未压缩 PCM WAV（8/16/24/32 bit、单/双声道均可），但零依赖、行为可预测，对鼓点清晰的音频效果很好。
- **`auto`**（默认）：装了 librosa 就用 librosa；没装但文件是 WAV 就自动用 `energy` 兜底；没装又是 mp3，则给出清晰的安装提示。

想接自己的检测器（aubio、madmom、云端 API……）？实现一个带 `detect()` 方法的类即可，导出 / 筛选 / 偏移逻辑都能复用。

### 导出格式

- **SRT**：字幕文件，每个卡点一条「卡点 N」字幕，导入剪辑软件当标记轨用（最推荐）。
- **CSV**：`index,time_seconds,timestamp` 三列，进 Excel / 表格软件二次加工。
- **TXT**：一行一个卡点的人读清单，如 `01  00:00.500  (0.500s)`。
- **JSON**：含来源文件名、卡点数量、估算 BPM 和每个卡点的秒数与时间戳，方便程序读取。

### 其他小工具（库 API）

- `estimate_bpm(beats)`：由相邻拍间隔的中位数估算 BPM；
- `bpm_to_interval` / `interval_to_bpm`：BPM 与每拍秒数互换；
- `bar_duration(bpm, beats_per_bar=4)`：一小节多少秒（拍号换算，如 3/4 拍传 `beats_per_bar=3`）；
- `beats_for_duration(bpm, duration, first_beat=0)`：生成理想节拍网格（做模板 / 测试用）；
- `apply_offset` / `filter_every` / `format_timestamp`：偏移、筛选、时间戳格式化。

## FAQ

**Q1：没有装 librosa，能用吗？**
能。WAV 文件用内置 `energy` 检测器直接分析，零依赖。只有 mp3 / m4a 等压缩格式、或想让复杂歌曲的检测更准时，才需要 `pip install librosa`。没装时程序会明确提示，不会崩溃。

**Q2：导出的 SRT 怎么用在剪映里？**
把 `beats.srt` 作为字幕文件导入剪映，时间轴上会出现一排「卡点 N」字幕，每条的开始位置就是一个鼓点。照着字幕的起点切分素材即可；剪完把这条字幕轨删掉或隐藏，它只是标记，不会出现在成片里。Premiere / Final Cut 等软件同理（当字幕轨或标记导入）。

**Q3：卡点太密 / 太疏，怎么调整？**
太密用 `--every N` 抽稀：`--every 2` 每两拍一个，`--every 4` 在 4/4 拍里约一小节一个。整体总是差一点点（比如画面总比鼓点慢半拍）用 `--offset` 微调：`--offset 0.05` 全部推迟 50ms，`--offset -0.03` 全部提前 30ms——提前一点点切，观众听感上往往更「跟拍」。

**Q4：检测结果不准怎么办？**
先确认用的是哪种检测器：真实歌曲请装 librosa 后用默认 `auto`（或显式 `--detector librosa`），精度远好于兜底的 `energy`。`energy` 适合鼓点清晰、编曲不密的音频；人声 / 弦乐主导、没有明显鼓点的段落，任何自动检测都可能漂移，建议配合 `--offset` 微调、或只把结果当参考标记再手动修正个别点。

**Q5：支持哪些音频格式？**
装了 librosa：mp3、wav、m4a、flac、ogg 等常见格式都可以。没装 librosa：仅未压缩 PCM WAV（把 mp3 转成 WAV 也能用兜底检测器，转换可用剪辑软件导出或 ffmpeg：`ffmpeg -i song.mp3 song.wav`）。

**Q6：需要 Python 什么版本？**
Python 3.9 及以上。核心功能零第三方依赖；librosa 为可选依赖。

## 项目结构

```text
beat-sync/
├── beat_sync/
│   ├── __init__.py    # 公共 API 导出
│   ├── __main__.py    # python -m beat_sync 入口
│   ├── cli.py         # 命令行界面（参数、摘要、友好报错）
│   ├── core.py        # 筛选/偏移/BPM 与拍号换算/时间戳格式化（纯标准库）
│   ├── detector.py    # 可插拔检测器：librosa + 纯标准库能量包络兜底
│   └── exporters.py   # SRT/CSV/TXT/JSON 导出（纯标准库）
├── examples/
│   └── make_demo_wav.py  # 生成 120 BPM 演示 WAV
├── tests/
│   └── test_beat_sync.py # unittest 测试（合成 WAV 验证检测精度等）
├── pyproject.toml
├── LICENSE            # MIT
└── README.md
```

## 运行测试

测试全部用标准库合成音频（带规律鼓点脉冲的 WAV 在测试代码里生成），不需要 librosa、不需要下载素材：

```bash
python -m unittest discover -s tests -v
```

覆盖内容：能量检测器能找到接近真实节拍的时间点（容差内）、立体声 WAV、静音返回空、非 WAV / 缺 librosa 时的友好提示、`--every` 筛选与 `--offset` 偏移、BPM 换算、四种导出格式、CLI 端到端写文件。

## License

[MIT](LICENSE)
