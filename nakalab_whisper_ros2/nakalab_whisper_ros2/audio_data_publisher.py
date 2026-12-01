#!/usr/bin/env python3
import os
from typing import Optional
import wave

from faster_whisper.audio import decode_audio
import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Int16, Int16MultiArray, MultiArrayDimension


class AudioDataPublisher(Node):
    def __init__(self) -> None:
        super().__init__('audio_data_publisher')

        # パラメータ宣言（トピック名は --ros-args --remap で変更するため定義しない）
        self.declare_parameter('audio_file', '')
        self.declare_parameter('sample_rate', 16000)
        self.declare_parameter('channels', 1)
        self.declare_parameter('chunk_size', 1600)
        self.declare_parameter('loop', False)
        self.declare_parameter('playback_rate', 1.0)
        self.declare_parameter('leading_silence_sec', 5.0)
        self.declare_parameter('trailing_silence_sec', 1.0)
        self.declare_parameter('publish_plot_waveform', True)
        self.declare_parameter('plot_decimation', 32)

        audio_file = (
            self.get_parameter('audio_file').get_parameter_value().string_value.strip()
        )
        self._sample_rate = (
            self.get_parameter('sample_rate').get_parameter_value().integer_value
        )
        self._channels = (
            self.get_parameter('channels').get_parameter_value().integer_value
        )
        self._chunk_size = (
            self.get_parameter('chunk_size').get_parameter_value().integer_value
        )
        self._loop = self.get_parameter('loop').get_parameter_value().bool_value
        self._playback_rate = (
            self.get_parameter('playback_rate').get_parameter_value().double_value
        )
        self._leading_silence_sec = (
            self.get_parameter('leading_silence_sec').get_parameter_value().double_value
        )
        self._trailing_silence_sec = (
            self.get_parameter('trailing_silence_sec').get_parameter_value().double_value
        )
        self._publish_plot_waveform = (
            self.get_parameter('publish_plot_waveform').get_parameter_value().bool_value
        )
        self._plot_decimation = (
            self.get_parameter('plot_decimation').get_parameter_value().integer_value
        )

        self._validate_parameters(audio_file)
        self._audio_file = audio_file

        audio_pcm = self._load_audio_int16(
            self._audio_file,
            self._sample_rate,
            self._channels,
        )
        self._audio_duration_sec = audio_pcm.shape[0] / float(self._sample_rate)
        self._chunks = self._build_padded_chunks(audio_pcm)
        self._chunk_index = 0
        self._completed = False

        self._publisher = self.create_publisher(Int16MultiArray, 'audio', 10)
        self._plot_publisher = (
            self.create_publisher(Int16, 'audio_waveform', 100)
            if self._publish_plot_waveform
            else None
        )

        timer_period = self._chunk_size / (
            float(self._sample_rate) * self._playback_rate
        )
        self._timer = self.create_timer(timer_period, self._timer_callback)

        plot_rate = self._sample_rate / float(self._plot_decimation)
        self.get_logger().info(
            'Started audio data publisher '
            '(file=%s, audio_sec=%.2fs, sample_rate=%d, channels=%d, '
            'chunk_size=%d, total_chunks=%d, playback_rate=%.2fx, loop=%s, '
            'leading_silence=%.1fs, trailing_silence=%.1fs, '
            'publish_plot_waveform=%s, plot_rate=%.1fHz)'
            % (
                self._audio_file,
                self._audio_duration_sec,
                self._sample_rate,
                self._channels,
                self._chunk_size,
                len(self._chunks),
                self._playback_rate,
                self._loop,
                self._leading_silence_sec,
                self._trailing_silence_sec,
                self._publish_plot_waveform,
                plot_rate,
            )
        )

    def _validate_parameters(self, audio_file: str) -> None:
        """パラメータの妥当性と音声ファイル存在を検証し，不正時はエラーを出力する."""
        if not audio_file:
            msg = 'Parameter "audio_file" must not be empty.'
            self.get_logger().error(msg)
            raise ValueError(msg)
        if not os.path.isfile(audio_file):
            msg = 'Audio file does not exist: %s' % audio_file
            self.get_logger().error(msg)
            raise FileNotFoundError(msg)
        if self._sample_rate <= 0 or self._channels <= 0 or self._chunk_size <= 0:
            msg = 'sample_rate, channels, and chunk_size must be positive integers.'
            self.get_logger().error(msg)
            raise ValueError(msg)
        if self._playback_rate <= 0.0:
            msg = 'playback_rate must be positive.'
            self.get_logger().error(msg)
            raise ValueError(msg)
        if self._leading_silence_sec < 0.0 or self._trailing_silence_sec < 0.0:
            msg = 'leading_silence_sec and trailing_silence_sec must be non-negative.'
            self.get_logger().error(msg)
            raise ValueError(msg)
        if self._plot_decimation <= 0:
            msg = 'plot_decimation must be a positive integer.'
            self.get_logger().error(msg)
            raise ValueError(msg)

    def _load_audio_int16(
        self,
        audio_file: str,
        sample_rate: int,
        channels: int,
    ) -> np.ndarray:
        """元の音量レベルを維持したまま音声ファイルを int16 PCM 配列 (N, channels) へ変換する."""
        direct_pcm = self._try_load_wav_int16_direct(audio_file, sample_rate, channels)
        if direct_pcm is not None:
            return direct_pcm

        if channels == 2:
            left, right = decode_audio(
                audio_file,
                sampling_rate=sample_rate,
                split_stereo=True,
            )
            audio_float32 = np.column_stack([left, right])
        else:
            mono_float32 = decode_audio(
                audio_file,
                sampling_rate=sample_rate,
                split_stereo=False,
            )
            if channels == 1:
                audio_float32 = mono_float32.reshape(-1, 1)
            else:
                audio_float32 = np.repeat(mono_float32.reshape(-1, 1), channels, axis=1)

        if audio_float32.size == 0:
            msg = 'Decoded audio contains zero samples: %s' % audio_file
            self.get_logger().error(msg)
            raise ValueError(msg)

        pcm_int16 = np.clip(audio_float32 * 32768.0, -32768, 32767).astype(np.int16)
        return pcm_int16

    def _try_load_wav_int16_direct(
        self,
        audio_file: str,
        sample_rate: int,
        channels: int,
    ) -> Optional[np.ndarray]:
        """同一レート・16-bit PCM の wav ファイルを wave で直接読み込み生 int16 を返す."""
        if not audio_file.lower().endswith('.wav'):
            return None

        try:
            with wave.open(audio_file, 'rb') as wf:
                in_channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                num_frames = wf.getnframes()

                if sampwidth != 2 or framerate != sample_rate:
                    return None
                if num_frames <= 0:
                    msg = 'WAV file contains zero frames: %s' % audio_file
                    self.get_logger().error(msg)
                    raise ValueError(msg)

                raw_bytes = wf.readframes(num_frames)
        except wave.Error:
            return None

        pcm = np.frombuffer(raw_bytes, dtype=np.int16).reshape(-1, in_channels)
        if in_channels == channels:
            return pcm.copy()
        if in_channels > 1 and channels == 1:
            # 平均化によるモノラル変換（最大値は増幅せず原音レベルを維持）
            mono = np.floor_divide(pcm.astype(np.int32).sum(axis=1), in_channels)
            return np.clip(mono, -32768, 32767).astype(np.int16).reshape(-1, 1)
        if in_channels == 1 and channels > 1:
            return np.repeat(pcm, channels, axis=1)
        return None

    def _build_padded_chunks(self, audio_pcm: np.ndarray) -> np.ndarray:
        """前後無音区間を付与し，chunk_size の整数倍へゼロパディングしたチャンク列を生成する."""
        leading_samples = int(round(self._leading_silence_sec * self._sample_rate))
        trailing_samples = int(round(self._trailing_silence_sec * self._sample_rate))

        segments = []
        if leading_samples > 0:
            segments.append(np.zeros((leading_samples, self._channels), dtype=np.int16))
        segments.append(audio_pcm)
        if trailing_samples > 0:
            segments.append(np.zeros((trailing_samples, self._channels), dtype=np.int16))

        full_audio = np.vstack(segments)
        remainder = full_audio.shape[0] % self._chunk_size
        if remainder != 0:
            pad_samples = self._chunk_size - remainder
            padding = np.zeros((pad_samples, self._channels), dtype=np.int16)
            full_audio = np.vstack([full_audio, padding])

        return full_audio.reshape(-1, self._chunk_size, self._channels)

    def _timer_callback(self) -> None:
        """一定周期でチャンクを Int16MultiArray および波形トピックとしてパブリッシュする."""
        if self._completed:
            return

        if self._chunk_index >= len(self._chunks):
            if self._loop:
                self._chunk_index = 0
                self.get_logger().info('Looping audio playback from start.')
            else:
                self._finish_playback()
                return

        chunk = self._chunks[self._chunk_index]
        self._chunk_index += 1

        samples, channels = chunk.shape
        msg = Int16MultiArray()
        msg.layout.dim = [
            MultiArrayDimension(
                label='samples',
                size=samples,
                stride=samples * channels,
            ),
            MultiArrayDimension(
                label='channels',
                size=channels,
                stride=channels,
            ),
        ]
        msg.layout.data_offset = 0
        msg.data = chunk.reshape(-1).tolist()
        self._publisher.publish(msg)

        if self._plot_publisher is not None:
            self._publish_plot_samples(chunk[:, 0])

        if not self._loop and self._chunk_index >= len(self._chunks):
            self._finish_playback()

    def _finish_playback(self) -> None:
        """再生完了ログを出力してタイマーを停止し待機状態へ移行する."""
        if self._completed:
            return
        self._completed = True
        self._timer.cancel()
        self.get_logger().info(
            'Finished publishing audio file (file=%s, chunks=%d, audio_sec=%.2fs).'
            % (self._audio_file, len(self._chunks), self._audio_duration_sec)
        )

    def _publish_plot_samples(self, mono_samples: np.ndarray) -> None:
        """モノラルサンプル列を指定レートへ間引きつつ std_msgs/msg/Int16 として順次発行する."""
        if self._plot_publisher is None:
            return

        decimated = mono_samples[:: self._plot_decimation]
        for sample in decimated:
            scalar_msg = Int16()
            scalar_msg.data = int(sample)
            self._plot_publisher.publish(scalar_msg)

    def destroy_node(self) -> bool:
        """タイマーを停止してノードを破棄する."""
        if hasattr(self, '_timer') and self._timer is not None:
            self._timer.cancel()
        return super().destroy_node()


def main(args: Optional[list[str]] = None) -> None:
    """ノードの初期化とスピン処理を実行するエントリポイント."""
    rclpy.init(args=args)
    node = AudioDataPublisher()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
