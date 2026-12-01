# nakalab_whisper_ros2 ノードリファレンス

`nakalab_whisper_ros2` パッケージに含まれる各 ROS 2 ノードの起動コマンドおよびパラメータリファレンスです．

---

## nakalab_whisper_ros2 <a id="nakalab-whisper-ros2"></a>

Silero VAD と faster-whisper（CTranslate2）を用いて，音声トピック（`audio`）からリアルタイムに文字起こしを行い，Action（`/voice_recognition`）を提供するサーバーノードです．

### 起動コマンド

既定パラメータで起動する場合：

```bash
ros2 run nakalab_whisper_ros2 nakalab_whisper_ros2
```

CPU スレッド数や対象言語を明示して起動する場合：

```bash
ros2 run nakalab_whisper_ros2 nakalab_whisper_ros2 --ros-args -p device:=cpu -p model:=/tmp/whisper -p cpu_threads:=12 -p default_language:=ja
```

### パラメータ一覧

| パラメータ名 | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `device` | `string` | `'cpu'` | 推論デバイス（`'cpu'` または `'cuda'`）． |
| `model` | `string` | `'/tmp/whisper'` | CTranslate2 変換済み Whisper モデルディレクトリのパス． |
| `default_language` | `string` | `''` | Goal の `lang` が空の場合に適用する既定言語コード（`'ja'`，`'en'` 等．空なら自動検出）． |
| `sample_rate` | `int` | `16000` | 入力音声のサンプリングレート（Hz）． |
| `vad_threshold` | `double` | `0.5` | Silero VAD が発話と判定する確率閾値（0.0〜1.0）． |
| `silence_duration` | `double` | `0.6` | 発話終了とみなす無音継続時間（秒）． |
| `pre_roll_duration` | `double` | `0.3` | 発話開始検出時に遡ってバッファに含める先頭音声時間（秒）． |
| `interim_interval` | `double` | `-1.0` | 中間文字起こしの実行間隔（秒．負値の場合は `cuda` 時 `1.0`，`cpu` 時 `0.0` で無効）． |
| `max_utterance_duration` | `double` | `15.0` | 1 回の連続発話バッファの最大長（秒）． |
| `beam_size` | `int` | `0` | 確定推論時のビーム幅（`0` 以下で `cuda` 時 `5`，`cpu` 時 `1` を自動設定）． |
| `interim_beam_size` | `int` | `1` | 中間推論時のビーム幅． |
| `cpu_threads` | `int` | `0` | CPU 推論スレッド数（`0` 以下で `cpu` 時は P-core 相当数 `min(8, max(4, nproc // 2))` を自動選択）． |
| `timer_period` | `double` | `0.03` | VAD および推論ポーリングを行うタイマー周期（秒）． |

---

## mic_publisher <a id="mic-publisher"></a>

PC のマイクデバイスから 16-bit PCM 音声を取得し，トピック（`audio` および `audio_waveform`）へ配信するノードです．

### 起動コマンド

既定パラメータで起動する場合：

```bash
ros2 run nakalab_whisper_ros2 mic_publisher
```

デバイスやサンプリングレートを指定して起動する場合：

```bash
ros2 run nakalab_whisper_ros2 mic_publisher --ros-args -p sample_rate:=16000 -p channels:=1 -p chunk_size:=1600
```

### パラメータ一覧

| パラメータ名 | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `sample_rate` | `int` | `16000` | 録音サンプリングレート（Hz）． |
| `channels` | `int` | `1` | 録音チャンネル数． |
| `chunk_size` | `int` | `1600` | 1 メッセージあたりに格納するサンプル数． |
| `device` | `string` | `''` | 入力オーディオデバイスのインデックスまたは名前（空文字でシステム既定デバイス）． |
| `publish_plot_waveform` | `bool` | `True` | `rqt_plot` 可視化用のスカラー波形トピック（`audio_waveform`）を発行するか否か． |
| `plot_decimation` | `int` | `32` | `audio_waveform` 発行時のサンプル間引き率． |

---

## audio_data_publisher <a id="audio-data-publisher"></a>

指定された音声ファイル（`.wav`，`.m4a`，`.mp3`，`.flac` 等）を元の音量レベルを維持したまま読み込み，マイク入力と同一のトピック形式で配信するノードです．

### 起動コマンド

音声ファイルを指定して起動する場合：

```bash
ros2 run nakalab_whisper_ros2 audio_data_publisher --ros-args -p audio_file:=/path/to/your_audio.wav
```

再生速度やループ再生を指定して起動する場合：

```bash
ros2 run nakalab_whisper_ros2 audio_data_publisher --ros-args -p audio_file:=/path/to/your_audio.wav -p loop:=true -p playback_rate:=1.0
```

### パラメータ一覧

| パラメータ名 | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `audio_file` | `string` | `''` | 再生する音声ファイルのパス（**必須**．空文字または不存在時は起動エラー）． |
| `sample_rate` | `int` | `16000` | 出力サンプリングレート（Hz．入力と異なる場合は自動リサンプリング）． |
| `channels` | `int` | `1` | 出力チャンネル数． |
| `chunk_size` | `int` | `1600` | 1 メッセージあたりに格納するサンプル数． |
| `loop` | `bool` | `False` | ファイル末尾到達後に先頭からループ再生するか否か． |
| `playback_rate` | `double` | `1.0` | 再生速度倍率（`1.0` で実時間再生）． |
| `leading_silence_sec` | `double` | `5.0` | 再生開始前に挿入する無音時間（秒）． |
| `trailing_silence_sec` | `double` | `1.0` | 再生終了後に挿入する無音時間（秒）． |
| `publish_plot_waveform` | `bool` | `True` | `rqt_plot` 可視化用のスカラー波形トピック（`audio_waveform`）を発行するか否か． |
| `plot_decimation` | `int` | `32` | `audio_waveform` 発行時のサンプル間引き率． |
