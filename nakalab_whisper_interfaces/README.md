# nakalab_whisper_interfaces リファレンス

`nakalab_whisper_ros2` で使用するカスタム Action インターフェース定義パッケージです．

---

## VoiceRecognition.action 仕様 <a id="action-spec"></a>

定義ファイル: [VoiceRecognition.action](action/VoiceRecognition.action)

### Goal（リクエスト）

| フィールド名 | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `lang` | `string` | `''` | 認識対象言語コード（`'ja'`，`'en'` 等．空文字でサーバー側の `default_language` または自動検出を使用）． |
| `max_duration` | `float32` | `30.0` | 音声認識全体の最大時間（秒）． |
| `timeout` | `float32` | `3.0` | 無音継続時にタイムアウト終了するまでの待機時間（秒）． |
| `single_utterance` | `bool` | `true` | `true` の場合は 1 発話の確定で即時終了，`false` の場合は `max_duration` または `timeout` まで連続認識． |

### Result（レスポンス）

| フィールド名 | 型 | 説明 |
| :--- | :--- | :--- |
| `success` | `bool` | 認識テキストが得られた場合は `true`，無音タイムアウトやキャンセル・失敗時は `false`． |
| `result` | `string` | 確定した認識結果の結合文字列． |

### Feedback（リアルタイム通知）

| フィールド名 | 型 | 説明 |
| :--- | :--- | :--- |
| `status` | `int8` | 現在の認識状態を示すステータスコード． |
| `text` | `string` | 現時点で確定・推定されている認識テキスト． |

### Feedback status コード値

| 値 | 定数名 | 説明 |
| :---: | :--- | :--- |
| `0` | `STATUS_WAITING` | ゴール受理後，発話開始を待機中． |
| `1` | `STATUS_SPEAKING` | 音声区間を検出し，認識・中間フィードバック中． |
| `2` | `STATUS_FINALIZING` | 発話終了を検出し，確定推論を実行・完了中． |
| `3` | `STATUS_COMPLETED` | 認識セッションが正常完了． |
| `-1` | `STATUS_FAILED` | 認識失敗（発話なし・タイムアウト・キャンセル等）． |

---

## CLI コマンドリファレンス <a id="cli-reference"></a>

インターフェース定義を確認する場合：

```bash
ros2 interface show nakalab_whisper_interfaces/action/VoiceRecognition
```

起動中のアクションサーバー一覧を確認する場合：

```bash
ros2 action list -t
```

日本語認識ゴール（必須フィールドのみ）をフィードバック付きで送信する場合：

```bash
ros2 action send_goal --feedback /voice_recognition nakalab_whisper_interfaces/action/VoiceRecognition "{lang: 'ja'}"
```

連続認識モード（`single_utterance: false`）やタイムアウト時間を指定して送信する場合：

```bash
ros2 action send_goal --feedback /voice_recognition nakalab_whisper_interfaces/action/VoiceRecognition "{lang: 'ja', max_duration: 30.0, timeout: 5.0, single_utterance: false}"
```
