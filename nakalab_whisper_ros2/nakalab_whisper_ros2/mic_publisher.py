#!/usr/bin/env python3
import queue
from typing import Optional, Union

import numpy as np
import rclpy
from rclpy.node import Node
import sounddevice as sd
from std_msgs.msg import Int16, Int16MultiArray, MultiArrayDimension


class MicPublisher(Node):
    def __init__(self) -> None:
        super().__init__('mic_publisher')

        # パラメータ宣言（トピック名は --ros-args --remap で変更するため定義しない）
        self.declare_parameter('sample_rate', 16000)
        self.declare_parameter('channels', 1)
        self.declare_parameter('chunk_size', 1600)
        self.declare_parameter('device', '')
        self.declare_parameter('publish_plot_waveform', True)
        self.declare_parameter('plot_decimation', 32)

        self._sample_rate = self.get_parameter('sample_rate').get_parameter_value().integer_value
        self._channels = self.get_parameter('channels').get_parameter_value().integer_value
        self._chunk_size = self.get_parameter('chunk_size').get_parameter_value().integer_value
        device_param = self.get_parameter('device').get_parameter_value().string_value.strip()
        self._publish_plot_waveform = (
            self.get_parameter('publish_plot_waveform').get_parameter_value().bool_value
        )
        self._plot_decimation = (
            self.get_parameter('plot_decimation').get_parameter_value().integer_value
        )

        if self._sample_rate <= 0 or self._channels <= 0 or self._chunk_size <= 0:
            raise ValueError('sample_rate, channels, chunk_size は正の整数である必要があります．')
        if self._plot_decimation <= 0:
            raise ValueError('plot_decimation は正の整数である必要があります．')

        self._device: Optional[Union[int, str]] = self._parse_device(device_param)
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=100)

        self._publisher = self.create_publisher(Int16MultiArray, 'audio', 10)
        self._plot_publisher = (
            self.create_publisher(Int16, 'audio_waveform', 100)
            if self._publish_plot_waveform
            else None
        )

        # PortAudio のオーディオコールバック内で ROS パブリッシュを行わないようキュー経由で発行する
        timer_period = max(0.005, (self._chunk_size / float(self._sample_rate)) * 0.5)
        self._timer = self.create_timer(timer_period, self._timer_callback)

        self._stream = sd.InputStream(
            samplerate=self._sample_rate,
            channels=self._channels,
            dtype='int16',
            blocksize=self._chunk_size,
            device=self._device,
            callback=self._audio_callback,
        )
        self._stream.start()

        plot_rate = self._sample_rate / float(self._plot_decimation)
        self.get_logger().info(
            'Started mic audio publisher '
            '(sample_rate=%d, channels=%d, chunk_size=%d, device=%s, '
            'publish_plot_waveform=%s, plot_rate=%.1fHz)'
            % (
                self._sample_rate,
                self._channels,
                self._chunk_size,
                self._device or 'default',
                self._publish_plot_waveform,
                plot_rate,
            )
        )

    @staticmethod
    def _parse_device(device_param: str) -> Optional[Union[int, str]]:
        """デバイス指定文字列を sounddevice 用の識別子へ変換する."""
        if not device_param:
            return None
        try:
            return int(device_param)
        except ValueError:
            return device_param

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        """音声入力ストリームから音声フレームを受け取りキューへ格納する."""
        del frames, time_info
        if status:
            self.get_logger().warning('Audio input status warning: %s' % status)
        try:
            self._audio_queue.put_nowait(indata.copy())
        except queue.Full:
            self.get_logger().warning('Audio buffer queue is full. Dropped audio frame.')

    def _timer_callback(self) -> None:
        """キューに蓄積された音声フレームを Int16MultiArray と rqt_plot 用 Int16 として発行する."""
        while True:
            try:
                chunk = self._audio_queue.get_nowait()
            except queue.Empty:
                break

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
        """音声入力ストリームを停止・クローズしてノードを破棄する."""
        if hasattr(self, '_stream') and self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:  # noqa: BLE001
                self.get_logger().warning(
                    'Exception occurred while closing audio stream: %s' % exc
                )
        return super().destroy_node()


def main(args: Optional[list[str]] = None) -> None:
    """ノードの初期化とスピン処理を実行するエントリポイント."""
    rclpy.init(args=args)
    node = MicPublisher()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
