#!/usr/bin/env python3
"""SMACH ステートマシンから音声認識アクションを呼び出すステートを提供するモジュール."""

from typing import Optional

from nakalab_whisper_interfaces.action import VoiceRecognition
from rclpy.action import ActionClient
from rclpy.action.client import ClientGoalHandle
from rclpy.node import Node
from rclpy.task import Future
import rclpy
import smach


class VoiceRecognitionState(smach.State):
    """
    音声認識アクションクライアントおよびステートマシン要素を初期化する.

    Parameters
    ----------
    node : Node
        ROS 2 ノードインスタンス．
    language : str, default 'en'
        認識対象言語コード（'ja', 'en' 等）．
    server_timeout_sec : float, default 3.0
        アクションサーバー接続待機のタイムアウト秒数．
    max_duration : float, default 60.0
        音声認識の最大許容時間（秒）．
    action_name : str, default 'voice_recognition'
        接続先のアクション名．

    UserData
    --------
    input_keys : list of str
        - success_keywards : list of str
            成功判定として認識テキストに含まれるべきキーワード文字列のリスト．
            指定されたいずれかのキーワードが認識結果に含まれている場合に success と判定する．
            キーワードが含まれない場合は timeout に遷移する．
            空リストまたは未指定の場合はテキストが存在すれば success とする．
    output_keys : list of str
        - recong_text : str
            確定した音声認識結果の文字列．

    Transitions / Outcomes
    ----------------------
    success : str
        音声認識に成功し，かつ必要なキーワード条件を満たした場合の遷移先．
    timeout : str
        無音によるタイムアウト，発話なし（認識テキストが空），
        または success_keywards に合致するキーワードが含まれなかった場合の遷移先．
    failure : str
        サーバー接続失敗，またはゴール要求が拒否された場合の遷移先．

    Raises
    ------
    TimeoutError
        アクションサーバーへの接続がタイムアウトした場合に送出される．

    """

    def __init__(
        self,
        node: Node,
        language: str = 'en',
        server_timeout_sec: float = 3.0,
        max_duration: float = 60.0,
        action_name: str = 'voice_recognition',
    ) -> None:
        """
        音声認識アクションクライアントおよびステートマシン要素を初期化する.
        """
        smach.State.__init__(
            self,
            outcomes=['success', 'timeout', 'failure'],
            input_keys=['success_keywards'],
            output_keys=['recong_text'],
        )
        self.__node: Node = node
        self.__language: str = language
        self.__max_duration: float = max_duration
        self.__recong_text: str = ''
        self.__success: bool = False
        self.__action_done: bool = False
        self.__goal_rejected: bool = False
        self.__action_cli = ActionClient(
            self.__node,
            VoiceRecognition,
            action_name,
        )

        if not self.__action_cli.wait_for_server(timeout_sec=server_timeout_sec):
            raise TimeoutError('Timeout for nakalab_whisper_ros2 node.')

    def __send_goal(self, goal: VoiceRecognition.Goal) -> None:
        goal_future = self.__action_cli.send_goal_async(
            goal,
            feedback_callback=self.__fb,
        )
        goal_future.add_done_callback(self.__cb_response)

    def __fb(self, feedback_msg: VoiceRecognition.Impl.FeedbackMessage) -> None:
        feedback = feedback_msg.feedback
        if feedback.status == 0:
            self.__node.get_logger().info('Waiting ...')
        elif feedback.status == 1:
            self.__node.get_logger().info('Listening ...')
        elif feedback.status == 2:
            self.__node.get_logger().info('Recognition text...\n%s' % feedback.text)
        elif feedback.status == 3:
            self.__node.get_logger().info('Finish recognition')
        elif feedback.status == -1:
            self.__node.get_logger().warn('Recognition failure.')

    def __cb_response(self, future: Future) -> None:
        goal_handle: Optional[ClientGoalHandle] = future.result()
        if goal_handle is None or not goal_handle.accepted:
            self.__node.get_logger().error('Goal rejected')
            self.__goal_rejected = True
            self.__action_done = True
            return

        self.__node.get_logger().info('Start recognition.')
        result_future = goal_handle.get_result_async()
        result_future.add_done_callback(self.__cb_result)

    def __cb_result(self, future: Future) -> None:
        result: VoiceRecognition.Result = future.result().result
        self.__node.get_logger().info('Recognition result\n%s' % result.result)
        self.__recong_text = result.result
        self.__success = result.success
        self.__action_done = True

    def execute(self, userdata: smach.UserData) -> str:
        self.__recong_text = ''
        self.__success = False
        self.__action_done = False
        self.__goal_rejected = False

        goal = VoiceRecognition.Goal()
        goal.lang = self.__language
        goal.max_duration = self.__max_duration
        goal.single_utterance = False
        self.__send_goal(goal)

        while rclpy.ok() and not self.__action_done:
            rclpy.spin_once(self.__node, timeout_sec=0.1)

        userdata.recong_text = self.__recong_text

        if self.__goal_rejected:
            return 'failure'

        if not self.__recong_text.strip():
            self.__node.get_logger().info(
                'Recognition finished with empty text (silence timeout).'
            )
            return 'timeout'

        success_keywards = getattr(userdata, 'success_keywards', [])
        if success_keywards:
            has_keyword = any(kw in self.__recong_text for kw in success_keywards)
            if not has_keyword:
                self.__node.get_logger().info(
                    'Keywords not found in recognized text: %s' % success_keywards
                )
                return 'timeout'

        return 'success'
