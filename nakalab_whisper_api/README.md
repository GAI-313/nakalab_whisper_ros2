# nakalab_whisper_api リファレンス

SMACH $`\text{State Machine}`$ から `VoiceRecognition` アクションを呼び出すための Python ラッパー API パッケージです．

---

## サンプルコードの実行方法 <a id="demo-execution"></a>

音声認識サーバー（`nakalab_whisper_ros2`）が起動している状態で，デモノードを実行します．実装例は [api_demo.py](demos/api_demo.py) を参照してください．

既定言語（`en`）で実行する場合：

```bash
ros2 run nakalab_whisper_api api_demo
```

認識言語（例：`ja`）を指定して実行する場合：

```bash
ros2 run nakalab_whisper_api api_demo --ros-args -p language:=ja
```

---

## VoiceRecognitionState パラメータ <a id="state-parameters"></a>

`VoiceRecognitionState` のコンストラクタ引数一覧です．

| パラメータ名 | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `node` | `Node` | 必須 | ROS 2 ノードインスタンス． |
| `language` | `str` | `'en'` | 認識対象言語コード（`'ja'`，`'en'` 等．空文字でサーバー側設定へフォールバック）． |
| `server_timeout_sec` | `float` | `3.0` | アクションサーバー接続待機のタイムアウト秒数． |
| `max_duration` | `float` | `60.0` | 音声認識の最大許容時間（秒）． |
| `action_name` | `str` | `'voice_recognition'` | 接続先のアクション名． |

---

## UserData と Transitions（Outcomes） <a id="userdata-transitions"></a>

### UserData

| キー名 | 方向 | 型 | 説明 |
| :--- | :--- | :--- | :--- |
| `success_keywards` | 入力（`input_keys`） | `list[str]` | 成功判定として認識文字列に含まれるべきキーワード一覧（空リスト時はテキストが存在すれば `success`）． |
| `recong_text` | 出力（`output_keys`） | `str` | 確定した音声認識結果の文字列． |

### Transitions（Outcomes）

| 結果（Outcome） | 説明 |
| :--- | :--- |
| `'success'` | 音声認識に成功し，かつ `success_keywards` の条件を満たした場合． |
| `'timeout'` | 無音によるタイムアウト（認識テキストが空），または `success_keywards` に一致するキーワードが含まれなかった場合． |
| `'failure'` | サーバーへの接続タイムアウト，またはゴール要求が拒否された場合． |
