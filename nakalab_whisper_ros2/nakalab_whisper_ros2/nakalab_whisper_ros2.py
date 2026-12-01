#!/usr/bin/env python3
from collections import deque
from concurrent.futures import Future as ThreadFuture
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import os
import queue
import time
from typing import Optional

import ctranslate2
from faster_whisper import WhisperModel
from faster_whisper.vad import SileroVADModel, get_vad_model
from nakalab_whisper_interfaces.action import VoiceRecognition
import numpy as np
import rclpy
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.action.server import ServerGoalHandle
from rclpy.node import Node
from rclpy.task import Future as RosFuture
from std_msgs.msg import Int16MultiArray


class _StreamingSileroVAD:
    """隠れ状態とコンテキストを保持しながら 512 サンプル単位で Silero VAD を推論するクラス."""

    NUM_SAMPLES = 512
    CONTEXT_SIZE = 64

    def __init__(self, vad_model: SileroVADModel) -> None:
        """ロード済み SileroVADModel の推論セッションを受け取り初期化する."""
        self._session = vad_model.session
        self.reset()

    def reset(self) -> None:
        """VAD の隠れ状態と未処理サンプルバッファを初期化する."""
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, self.CONTEXT_SIZE), dtype=np.float32)
        self._pending = np.empty(0, dtype=np.float32)

    def process_chunk(self, audio: np.ndarray) -> list[tuple[np.ndarray, float]]:
        """任意長の float32 音声配列を 512 サンプル単位へ分割し発話確率を順次算出する."""
        if audio.size == 0:
            return []

        combined = np.concatenate([self._pending, audio])
        num_frames = combined.size // self.NUM_SAMPLES
        usable = num_frames * self.NUM_SAMPLES
        self._pending = combined[usable:]

        results: list[tuple[np.ndarray, float]] = []
        for idx in range(num_frames):
            start = idx * self.NUM_SAMPLES
            frame = combined[start:start + self.NUM_SAMPLES]
            frame_2d = frame.reshape(1, self.NUM_SAMPLES)
            model_input = np.concatenate([self._context, frame_2d], axis=1)
            output, self._h, self._c = self._session.run(
                None,
                {'input': model_input, 'h': self._h, 'c': self._c},
            )
            self._context = frame_2d[:, -self.CONTEXT_SIZE:]
            prob = float(np.squeeze(output))
            results.append((frame, prob))
        return results


@dataclass
class _RecognitionSession:
    """実行中の VoiceRecognition ゴール状態を管理するデータクラス."""

    goal_handle: ServerGoalHandle
    done_future: RosFuture
    lang: Optional[str]
    max_duration: float
    timeout: float
    single_utterance: bool
    start_time: float
    last_speech_time: float
    pre_roll: deque[np.ndarray]
    in_speech: bool = False
    silence_frames: int = 0
    utterance_frames: list[np.ndarray] = field(default_factory=list)
    utterance_sample_count: int = 0
    confirmed_texts: list[str] = field(default_factory=list)
    interim_text: str = ''
    last_interim_time: float = 0.0
    interim_future: Optional[ThreadFuture[tuple[str, float, float]]] = None
    final_future: Optional[ThreadFuture[tuple[str, float, float]]] = None
    pending_finish: bool = False


class NakalabWhisperRos2(Node):
    """Silero VAD と faster-whisper を用いて音声認識アクションを提供するノード."""

    STATUS_WAITING = 0
    STATUS_SPEAKING = 1
    STATUS_FINALIZING = 2
    STATUS_COMPLETED = 3
    STATUS_FAILED = -1

    def __init__(self) -> None:
        """パラメータの初期化，Whisper モデル・VAD の構築，ROS インターフェース設定を行う."""
        super().__init__('nakalab_whisper_ros2')

        # Model parameters
        self.declare_parameter('device', 'cpu')
        self.declare_parameter('model', '/tmp/whisper')
        self.declare_parameter('default_language', '')
        # recongnition params
        self.declare_parameter('sample_rate', 16000)
        self.declare_parameter('vad_threshold', 0.5)
        self.declare_parameter('silence_duration', 0.6)
        self.declare_parameter('pre_roll_duration', 0.3)
        self.declare_parameter('interim_interval', -1.0)
        self.declare_parameter('max_utterance_duration', 15.0)
        self.declare_parameter('beam_size', 0)
        self.declare_parameter('interim_beam_size', 1)
        self.declare_parameter('cpu_threads', 0)
        self.declare_parameter('timer_period', 0.03)

        # get parameters
        self.__param_device = (
            self.get_parameter('device').get_parameter_value().string_value
        )
        self.__param_model = (
            self.get_parameter('model').get_parameter_value().string_value
        )
        self.__default_language = (
            self.get_parameter('default_language')
            .get_parameter_value()
            .string_value.strip()
            or None
        )
        self.__sample_rate = (
            self.get_parameter('sample_rate').get_parameter_value().integer_value
        )
        self.__vad_threshold = (
            self.get_parameter('vad_threshold').get_parameter_value().double_value
        )
        self.__silence_duration = (
            self.get_parameter('silence_duration').get_parameter_value().double_value
        )
        self.__pre_roll_duration = (
            self.get_parameter('pre_roll_duration').get_parameter_value().double_value
        )
        self.__interim_interval = (
            self.get_parameter('interim_interval').get_parameter_value().double_value
        )
        if self.__interim_interval < 0.0:
            self.__interim_interval = 1.0 if self.__param_device == 'cuda' else 0.0
        self.__max_utterance_duration = (
            self.get_parameter('max_utterance_duration')
            .get_parameter_value()
            .double_value
        )
        self.__beam_size = (
            self.get_parameter('beam_size').get_parameter_value().integer_value
        )
        if self.__beam_size <= 0:
            self.__beam_size = 5 if self.__param_device == 'cuda' else 1
        self.__interim_beam_size = (
            self.get_parameter('interim_beam_size').get_parameter_value().integer_value
        )
        self.__cpu_threads = (
            self.get_parameter('cpu_threads').get_parameter_value().integer_value
        )
        timer_period = (
            self.get_parameter('timer_period').get_parameter_value().double_value
        )
        if self.__sample_rate <= 0 or timer_period <= 0.0:
            raise ValueError('sample_rate と timer_period は正の値である必要があります．')

        resolved_cpu_threads = self._resolve_cpu_threads(
            self.__param_device,
            self.__cpu_threads,
        )

        # Get compute type
        supported = ctranslate2.get_supported_compute_types(self.__param_device)
        if self.__param_device == 'cuda':
            compute_type = 'float16' if 'float16' in supported else 'float32'
        else:
            compute_type = 'int8' if 'int8' in supported else 'float32'

        self.get_logger().info(
            '\n'
            '        LOADING MODEL ...\n'
            '        --------------------------\n'
            '        Model Path       : %s\n'
            '        Device           : %s\n'
            '        Computing Type   : %s\n'
            '        CPU Threads      : %d\n'
            '        Num Workers      : %d\n'
            '        Default Language : %s\n'
            '        Interim Interval : %.2fs'
            % (
                self.__param_model,
                self.__param_device,
                compute_type,
                resolved_cpu_threads,
                1,
                self.__default_language or 'auto',
                self.__interim_interval,
            )
        )
        self.whisper = WhisperModel(
            self.__param_model,
            device=self.__param_device,
            compute_type=compute_type,
            cpu_threads=resolved_cpu_threads,
            num_workers=1,
        )
        vad_model = get_vad_model()
        vad_opts = vad_model.session.get_session_options()
        if vad_opts.intra_op_num_threads != 1 or vad_opts.inter_op_num_threads != 1:
            self.get_logger().warning(
                'Silero VAD ONNX thread counts are not single-threaded '
                '(intra=%d, inter=%d).'
                % (vad_opts.intra_op_num_threads, vad_opts.inter_op_num_threads)
            )
        self._vad = _StreamingSileroVAD(vad_model)

        self.get_logger().info(
            '\n'
            '        SUCCESSFULY LOAD MODEL !\n'
            '        --------------------------\n'
            '        Model Path       : %s\n'
            '        Device           : %s\n'
            '        Computing Type   : %s\n'
            '        CPU Threads      : %d\n'
            '        Num Workers      : %d\n'
            '        VAD Threads      : intra=%d, inter=%d'
            % (
                self.__param_model,
                self.__param_device,
                compute_type,
                resolved_cpu_threads,
                1,
                vad_opts.intra_op_num_threads,
                vad_opts.inter_op_num_threads,
            )
        )

        frame_sec = _StreamingSileroVAD.NUM_SAMPLES / float(self.__sample_rate)
        self._silence_frame_limit = max(1, int(round(self.__silence_duration / frame_sec)))
        self._pre_roll_frame_limit = max(1, int(round(self.__pre_roll_duration / frame_sec)))
        self._max_utterance_samples = max(
            _StreamingSileroVAD.NUM_SAMPLES,
            int(round(self.__max_utterance_duration * self.__sample_rate)),
        )

        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=500)
        self._inference_pool = ThreadPoolExecutor(max_workers=1)
        self._active_session: Optional[_RecognitionSession] = None

        self._subscription = self.create_subscription(
            Int16MultiArray,
            'audio',
            self._audio_callback,
            100,
        )
        self._timer = self.create_timer(timer_period, self._timer_callback)
        self._action_server = ActionServer(
            self,
            VoiceRecognition,
            'voice_recognition',
            execute_callback=self.execute_callback,
            goal_callback=self.goal_callback,
            cancel_callback=self.cancel_callback,
        )

    @staticmethod
    def _resolve_cpu_threads(device: str, requested_threads: int) -> int:
        """CPU 推論時は P-core 数相当のスレッド数を自動選択し，CUDA 等では既存仕様を維持する."""
        if requested_threads > 0:
            return requested_threads
        if device == 'cpu':
            # ハイブリッド CPU における E-core ストラグラー待ちを回避するため P-core 相当へ制限する
            return min(8, max(4, (os.cpu_count() or 4) // 2))
        return 0

    def goal_callback(self, goal_request: VoiceRecognition.Goal) -> GoalResponse:
        """新規ゴール要求の受付可否を判定する."""
        if self._active_session is not None:
            self.get_logger().warning(
                'Rejected new goal request: another recognition session is already active.'
            )
            return GoalResponse.REJECT
        if goal_request.max_duration < 0.0 or goal_request.timeout < 0.0:
            self.get_logger().warning(
                'Rejected new goal request: max_duration and timeout must be non-negative.'
            )
            return GoalResponse.REJECT
        return GoalResponse.ACCEPT

    def cancel_callback(self, goal_handle: ServerGoalHandle) -> CancelResponse:
        """実行中ゴールのキャンセル要求を受け付ける."""
        del goal_handle
        self.get_logger().info('Received goal cancellation request.')
        return CancelResponse.ACCEPT

    async def execute_callback(self, goal_handle: ServerGoalHandle) -> VoiceRecognition.Result:
        """シングルスレッド実行を止めずにタイマー駆動で認識完了まで待機する."""
        while True:
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break

        self._vad.reset()
        now = time.monotonic()
        done_future = RosFuture()

        goal_lang = goal_handle.request.lang.strip()
        resolved_lang = goal_lang or self.__default_language

        session = _RecognitionSession(
            goal_handle=goal_handle,
            done_future=done_future,
            lang=resolved_lang,
            max_duration=float(goal_handle.request.max_duration),
            timeout=float(goal_handle.request.timeout),
            single_utterance=bool(goal_handle.request.single_utterance),
            start_time=now,
            last_speech_time=now,
            pre_roll=deque(maxlen=self._pre_roll_frame_limit),
        )
        self._active_session = session

        self._publish_feedback(session, self.STATUS_WAITING, '')
        self.get_logger().info(
            'Started audio recognition '
            '(lang=%s, max_duration=%.1fs, timeout=%.1fs, single_utterance=%s)'
            % (
                session.lang or 'auto',
                session.max_duration,
                session.timeout,
                session.single_utterance,
            )
        )

        return await done_future

    def _audio_callback(self, msg: Int16MultiArray) -> None:
        """マイク音声トピックを受け取り float32 モノラル配列へ変換してキューへ積む."""
        if self._active_session is None:
            return

        channels = 1
        for dim in msg.layout.dim:
            if dim.label == 'channels' and dim.size > 0:
                channels = dim.size
                break

        samples = np.asarray(msg.data, dtype=np.float32) / 32768.0
        if samples.size == 0:
            return

        if channels > 1:
            usable = (samples.size // channels) * channels
            if usable == 0:
                return
            samples = samples[:usable].reshape(-1, channels).mean(axis=1)

        try:
            self._audio_queue.put_nowait(samples)
        except queue.Full:
            self.get_logger().warning('Audio queue is full. Dropped audio chunk.')

    def _timer_callback(self) -> None:
        """キュー内の音声を VAD 処理しリアルタイム推論・フィードバック・終了判定を進める."""
        session = self._active_session
        if session is None:
            return

        now = time.monotonic()

        if session.goal_handle.is_cancel_requested:
            joined = self._join_texts(session.confirmed_texts)
            self._complete_session(
                session=session,
                status=self.STATUS_FAILED,
                success=False,
                result_text=joined,
                canceled=True,
            )
            return

        self._poll_interim_future(session)

        if self._poll_final_future(session, now):
            return

        if session.final_future is not None:
            return

        if not session.pending_finish:
            self._consume_audio_and_detect(session, now)

        if session.final_future is not None:
            return

        if (
            session.in_speech
            and session.interim_future is None
            and self.__interim_interval > 0.0
            and session.utterance_frames
            and (now - session.last_interim_time) >= self.__interim_interval
        ):
            audio = np.concatenate(session.utterance_frames)
            session.interim_future = self._inference_pool.submit(
                self._transcribe_audio,
                audio,
                session.lang,
                self.__interim_beam_size,
            )
            session.last_interim_time = now

        elapsed = now - session.start_time
        silence_elapsed = now - session.last_speech_time

        if session.max_duration > 0.0 and elapsed >= session.max_duration:
            if session.in_speech and session.utterance_frames:
                session.pending_finish = True
                self._start_final_transcription(session)
                return
            joined = self._join_texts(session.confirmed_texts)
            self._complete_session(
                session=session,
                status=self.STATUS_COMPLETED if joined else self.STATUS_FAILED,
                success=bool(joined),
                result_text=joined,
                canceled=False,
            )
            return

        if not session.in_speech and session.timeout > 0.0 and silence_elapsed >= session.timeout:
            joined = self._join_texts(session.confirmed_texts)
            self._complete_session(
                session=session,
                status=self.STATUS_COMPLETED if joined else self.STATUS_FAILED,
                success=bool(joined),
                result_text=joined,
                canceled=False,
            )

    @staticmethod
    def _append_utterance_frame(session: _RecognitionSession, frame: np.ndarray) -> None:
        """発話フレームをバッファへ追加し，O(1) で総サンプル数を加算する."""
        session.utterance_frames.append(frame)
        session.utterance_sample_count += frame.size

    def _consume_audio_and_detect(self, session: _RecognitionSession, now: float) -> None:
        """受信キューの音声に Silero VAD を適用して発話区間の切り出しを行う."""
        while True:
            try:
                chunk = self._audio_queue.get_nowait()
            except queue.Empty:
                break

            for frame, prob in self._vad.process_chunk(chunk):
                if prob >= self.__vad_threshold:
                    if not session.in_speech:
                        session.in_speech = True
                        for pre_frame in session.pre_roll:
                            self._append_utterance_frame(session, pre_frame)
                        session.pre_roll.clear()
                        session.silence_frames = 0
                        session.last_interim_time = now
                        self._publish_feedback(
                            session,
                            self.STATUS_SPEAKING,
                            self._join_texts(session.confirmed_texts),
                        )
                    self._append_utterance_frame(session, frame)
                    session.silence_frames = 0
                    session.last_speech_time = now
                elif session.in_speech:
                    self._append_utterance_frame(session, frame)
                    session.silence_frames += 1
                    if session.silence_frames >= self._silence_frame_limit:
                        self._start_final_transcription(session)
                        return
                else:
                    session.pre_roll.append(frame)

                if (
                    session.in_speech
                    and session.utterance_sample_count >= self._max_utterance_samples
                ):
                    self._start_final_transcription(session)
                    return

    def _start_final_transcription(self, session: _RecognitionSession) -> None:
        """蓄積した発話バッファを確定推論スレッドへ投入する."""
        session.in_speech = False
        session.silence_frames = 0
        session.interim_text = ''
        if not session.utterance_frames:
            session.utterance_sample_count = 0
            return
        audio = np.concatenate(session.utterance_frames)
        session.utterance_frames.clear()
        session.utterance_sample_count = 0
        duration_sec = audio.size / float(self.__sample_rate)
        self.get_logger().info(
            'Voice activity endpoint detected (%.2fs): running transcription inference...'
            % duration_sec
        )
        session.final_future = self._inference_pool.submit(
            self._transcribe_audio,
            audio,
            session.lang,
            self.__beam_size,
        )

    def _poll_final_future(self, session: _RecognitionSession, now: float) -> bool:
        """確定推論の完了を確認しフィードバック更新またはゴール終了を行う."""
        if session.final_future is None or not session.final_future.done():
            return False

        audio_sec = 0.0
        infer_sec = 0.0
        try:
            text, audio_sec, infer_sec = session.final_future.result()
        except Exception as exc:  # noqa: BLE001
            self.get_logger().error(
                'Error during final transcription inference: %s' % exc
            )
            text = ''
        finally:
            session.final_future = None

        rtf = (infer_sec / audio_sec) if audio_sec > 0.0 else 0.0
        self.get_logger().info(
            'Final transcription metrics: audio_sec=%.2fs, infer_sec=%.3fs, rtf=%.3f'
            % (audio_sec, infer_sec, rtf)
        )

        if text:
            session.confirmed_texts.append(text)
            session.last_speech_time = now
            self.get_logger().info('Final transcription result: %s' % text)

        joined = self._join_texts(session.confirmed_texts)
        self._publish_feedback(session, self.STATUS_FINALIZING, joined)

        if session.pending_finish or (session.single_utterance and bool(text)):
            self._complete_session(
                session=session,
                status=self.STATUS_COMPLETED if joined else self.STATUS_FAILED,
                success=bool(joined),
                result_text=joined,
                canceled=False,
            )
            return True
        return False

    def _poll_interim_future(self, session: _RecognitionSession) -> None:
        """中間推論の完了を確認し変化があればリアルタイムフィードバックを発行する."""
        if session.interim_future is None or not session.interim_future.done():
            return

        try:
            interim, _, _ = session.interim_future.result()
        except Exception as exc:  # noqa: BLE001
            self.get_logger().warning(
                'Exception during interim transcription inference: %s' % exc
            )
            interim = ''
        finally:
            session.interim_future = None

        if session.in_speech and interim and interim != session.interim_text:
            session.interim_text = interim
            combined = self._join_texts([*session.confirmed_texts, interim])
            self._publish_feedback(session, self.STATUS_SPEAKING, combined)

    def _transcribe_audio(
        self,
        audio: np.ndarray,
        lang: Optional[str],
        beam_size: int,
    ) -> tuple[str, float, float]:
        """指定音声配列を faster-whisper で文字起こしし，テキストと推論時間・音声長を返す."""
        start_time = time.perf_counter()
        segments, _ = self.whisper.transcribe(
            audio,
            language=lang,
            beam_size=beam_size,
            best_of=1,
            temperature=0.0,
            vad_filter=False,
            without_timestamps=True,
            condition_on_previous_text=False,
        )
        text = ''.join(segment.text for segment in segments).strip()
        infer_sec = time.perf_counter() - start_time
        audio_sec = audio.size / float(self.__sample_rate)
        return text, audio_sec, infer_sec

    @staticmethod
    def _join_texts(texts: list[str]) -> str:
        """空要素を除いて認識テキストを連結する."""
        return ' '.join(t for t in texts if t).strip()

    def _publish_feedback(
        self,
        session: _RecognitionSession,
        status: int,
        text: str,
    ) -> None:
        """フィードバックメッセージを生成して発行する."""
        feedback = VoiceRecognition.Feedback()
        feedback.status = status
        feedback.text = text
        session.goal_handle.publish_feedback(feedback)

    def _complete_session(
        self,
        session: _RecognitionSession,
        status: int,
        success: bool,
        result_text: str,
        canceled: bool,
    ) -> None:
        """ゴールの終了状態を確定し Result を返却する."""
        self._active_session = None
        self._publish_feedback(session, status, result_text)

        result = VoiceRecognition.Result()
        result.success = success
        result.result = result_text

        if canceled:
            session.goal_handle.canceled()
        elif success:
            session.goal_handle.succeed()
        else:
            session.goal_handle.abort()

        if not session.done_future.done():
            session.done_future.set_result(result)

    def destroy_node(self) -> bool:
        """推論スレッドプールとアクションサーバーを破棄してノードを終了する."""
        self._inference_pool.shutdown(wait=False)
        if hasattr(self, '_action_server'):
            self._action_server.destroy()
        return super().destroy_node()


def main(args: Optional[list[str]] = None) -> None:
    rclpy.init(args=args)
    node = NakalabWhisperRos2()

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
