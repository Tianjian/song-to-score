# 验证案例

两个真实录音，用来验证工具链在**单声部**和**复音/合唱**两种场景下的表现。
曲目只是测试素材，工具链本身与曲目无关。

## 01-solo-recording

- 素材：一首华语流行歌的现场/手机录制（王力宏《落叶归根》，3:58，AAC 92 kbps）
- 目的：验证「单声部人声 + 钢琴/弦乐」能否干净分离，歌词能否逐行对齐
- 结论：
  - 人声 ✅、伴奏 ✅；鼓/贝斯 ❌（源录音 8 kHz 以上能量仅 0.09%，没有可分离的低频与瞬态）
  - Whisper 字级时间 + 官方歌词做字符级对齐，48 行误差 ±0.1 s
  - 结构：64 BPM（半速）/ G# / 8 段 + 2 个间奏
- 产物：[INDEX](01-solo-recording/INDEX.md) · [报告](01-solo-recording/report.md) · LRC / 段落 JSON / 配器地图

## 02-choir-performance

- 素材：同一首歌的合唱现场（青岛 Xuán 了室内合唱团，国家大剧院，4:55）
- 目的：验证复音素材的歌词对齐、SATB 声部转录、谱面生成与 AI 人声合成
- 结论：
  - Whisper 在复音素材上失效（9 段、一段横跨 90 s）→ 用两版 DTW 对齐迁移歌词（首句误差 0.06 s）
  - SATB 转录为近似结果（谐波泄漏，四部重叠处有歧义），但与公开谱对照后结构一致（F 调、4/4、70 小节、第 5 小节 T/B 先入）
  - 谱面：17 页 A4，SATB + 钢琴缩编 + 歌词；音频：MuseScore 音源版与 DiffSinger 歌声版
- 产物：[INDEX](02-choir-performance/INDEX.md) · [报告](02-choir-performance/report.md) · [曲谱对照](02-choir-performance/score-comparison.md) · [转录谱 PDF](02-choir-performance/score/choir_score.pdf) · [AI 人声](02-choir-performance/audio/vocal/choir_piano_diffsinger.mp3)

## 版权说明

两案的录音、谱面与音频均为研究用途的衍生转录，不得用于演出、发行或商业用途。
原曲词曲版权归权利人所有。
