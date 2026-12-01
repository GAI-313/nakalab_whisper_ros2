# nakalab_whisper_ros2

faster-whisper（CTranslate2）および Silero VAD を活用した，リアルタイムストリーミング音声認識と ROS 2 アクション通信，および SMACH ステートマシン連携を提供する ROS 2 パッケージ群です．

> [!NOTE]
> 本ドキュメントに記載の手順は，Ubuntu 22.04 LTS および ROS 2 Humble が稼働する **ホスト環境** を前提としています．

---

## 1. Install <a id="install"></a>

本パッケージ群を実行するために必要なシステム依存ライブラリ，Python パッケージ，および Whisper モデルをセットアップします．

1. **パッケージリストの更新**<br>
   システムパッケージの情報を最新化します．

   ```bash
   sudo apt-get update
   ```

1. **システム依存パッケージのインストール**<br>
   音声入出力（PortAudio, ALSA）および高速線形代数ライブラリ（OpenBLAS）をインストールします．

   ```bash
   sudo apt-get install -y \
       libportaudio2 \
       libasound2-plugins \
       alsa-utils \
       pulseaudio-utils \
       libopenblas0 \
       libopenblas-dev \
       ffmpeg
   ```

1. **pip の更新**<br>
   Python パッケージインストーラを最新化します．

   ```bash
   pip install --upgrade pip
   ```

1. **Python 依存パッケージのインストール**<br>
   リポジトリルートに配置されている `requirements.txt` を使用して Python パッケージをインストールします．

   ```bash
   pip install -r ~/ros2_ws/src/nakalab_whisper_ros2/requirements.txt
   ```

1. **Whisper モデルのダウンロード**<br>
   CTranslate2 変換済みモデル（例: `faster-whisper-base`）をローカルディレクトリ（`/tmp/whisper` など）に準備します．

   ```bash
   git clone --depth 1 https://huggingface.co/Systran/faster-whisper-base /tmp/whisper
   ```

---

## 2. Build <a id="build"></a>

ROS 2 ワークスペースを作成し，各パッケージをビルドします．

1. **ワークスペースディレクトリの作成**<br>
   ワークスペースの `src` ディレクトリを作成し，本リポジトリ一式を `~/ros2_ws/src/nakalab_whisper_ros2` 配下に配置します．

   ```bash
   mkdir -p ~/ros2_ws/src
   ```

1. **ワークスペース直下への移動**<br>
   ビルドを実行するためワークスペースのルートへ移動します．

   ```bash
   cd ~/ros2_ws
   ```

1. **ROS 2 アンダーレイ環境の読み込み**<br>
   ROS 2 の基本環境変数を設定します．

   ```bash
   source /opt/ros/humble/setup.bash
   ```

1. **パッケージのコンパイル**<br>
   `colcon` を用いてシンボリックリンク形式で対象パッケージをビルドします．

   ```bash
   colcon build --symlink-install --packages-u=up-to nakalab_whisper_ros2
   ```

1. **ワークスペース環境の反映**<br>
   ビルド完了後，生成されたセットアップスクリプトを読み込みます．

   ```bash
   source ~/ros2_ws/install/setup.bash
   ```

---

## 3. Usage <a id="usage"></a>

### 3.1 実マイクを用いた音声認識の実行 <a id="usage-mic"></a>

PC のマイクからリアルタイムに音声を入力し，ストリーミング文字起こしを行う手順です．各ターミナルで `source ~/ros2_ws/install/setup.bash` を事前に実行してください．

1. **音声認識サーバーノードの起動**<br>
   ターミナル 1 で `nakalab_whisper_ros2` ノードを起動します（詳細は [nakalab_whisper_ros2 パラメータリファレンス](nakalab_whisper_ros2/README.md#nakalab-whisper-ros2) を参照）．<br>
    - CPU で推論する場合
        ```bash
        ros2 run nakalab_whisper_ros2 nakalab_whisper_ros2
        ```
    - CUDA (Nvidia GPU)で推論する場合
        ```bash
        ros2 run nakalab_whisper_ros2 nakalab_whisper_ros2 --ros-args -p device:=cuda`
        ```

1. **マイク音声パブリッシャーノードの起動**<br>
   ターミナル 2 で `mic_publisher` ノードを起動し，マイクからの音声をトピック（`audio`）へ配信します．パラメータの詳細は [mic_publisher パラメータリファレンス](nakalab_whisper_ros2/README.md#mic-publisher) を参照してください．

   ```bash
   ros2 run nakalab_whisper_ros2 mic_publisher
   ```

1. **Action CLI による音声認識の呼び出し**<br>
   ターミナル 3 で `ros2 action` コマンドを実行し，ゴールを送信します．

   ```bash
   ros2 action send_goal --feedback /voice_recognition nakalab_whisper_interfaces/action/VoiceRecognition "{lang: 'ja'}"
   ```

### 3.2 audio_data_publisher を用いたマイクなし環境での動作確認 <a id="usage-file"></a>

実マイクが存在しない環境では，`audio_data_publisher` を使用して音声ファイル（`.wav`, `.m4a`, `.mp3`, `.flac`）を疑似パブリッシュできます．各ターミナルで `source ~/ros2_ws/install/setup.bash` を事前に実行してください．

1. **音声認識サーバーノードの起動**<br>
   ターミナル 1 で認識サーバーを起動します．

   ```bash
   ros2 run nakalab_whisper_ros2 nakalab_whisper_ros2
   ```

1. **音声ファイルパブリッシャーの起動**<br>
   ターミナル 2 で再生する音声ファイルを指定して `audio_data_publisher` を起動します．パラメータの詳細は [audio_data_publisher パラメータリファレンス](nakalab_whisper_ros2/README.md#audio-data-publisher) を参照してください．

   ```bash
   ros2 run nakalab_whisper_ros2 audio_data_publisher --ros-args -p audio_file:=/path/to/your_audio.wav
   ```

1. **音声認識アクションの送信**<br>
   ターミナル 3 から `ros2 action send_goal` を実行することで，再生された音声ファイルに対する文字起こし結果が得られます．

   ```bash
   ros2 action send_goal --feedback /voice_recognition nakalab_whisper_interfaces/action/VoiceRecognition "{lang: 'ja'}"
   ```

### 3.3 nakalab_whisper_api の使用方法（SMACH 連携） <a id="usage-api"></a>

`nakalab_whisper_api` は，SMACH $`\text{State Machine}`$ から音声認識アクションを簡単に組み込むための `VoiceRecognitionState` を提供します．

1. **SMACH ステートマシンへの組み込み**<br>
   ステートマシンの `userdata.success_keywards` に認識成功と判定したいキーワード一覧（リスト形式）を設定し，`VoiceRecognitionState` を組み込みます．具体的な Python スクリプトの実装コードについては，サンプルコード [api_demo.py](nakalab_whisper_api/demos/api_demo.py) を参照してください．

1. **デモスクリプトの実行**<br>
   音声認識サーバー（`nakalab_whisper_ros2`）が起動している状態で，以下のコマンドを実行します（事前に `source ~/ros2_ws/install/setup.bash` を実行してください）．認識言語を指定したい場合は `--ros-args -p language:=ja` のように `-p language:=<言語コード>` を指定します（既定値は `en`）．

   ```bash
   ros2 run nakalab_whisper_api api_demo --ros-args -p language:=ja
   ```

1. **遷移（Outcomes）の仕様**<br>
   - `success`: 音声認識が完了し，`success_keywards` で指定したキーワード（いずれか）が認識文字列に含まれていた場合に遷移します（キーワード未指定時は文字列が存在すれば成功）．
   - `timeout`: 無音検出によって発話が得られなかった場合（認識テキストが空），または認識結果に `success_keywards` のキーワードが含まれなかった場合に遷移します（ループ再試行などに利用可能）．
   - `failure`: アクションサーバーへの接続失敗やゴール要求が拒否された場合に遷移します．
