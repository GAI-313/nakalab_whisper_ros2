#!/usr/bin/env python3
from nakalab_whisper_api.nakalab_whisper_api import VoiceRecognitionState
from rclpy.node import Node
import rclpy
import smach


def main() -> None:
    rclpy.init()
    node = Node('voice_recognition_demo')

    node.declare_parameter('language', 'en')
    language = node.get_parameter('language').get_parameter_value().string_value

    sm = smach.StateMachine(outcomes=['success', 'failure'])

    sm.userdata.success_keywards = []
    sm.userdata.recong_text = ''

    with sm:
        smach.StateMachine.add('VOICE_RECOGNITION',
                               VoiceRecognitionState(node=node, language=language),
                               transitions={
                                    'success': 'success',
                                    'timeout': 'VOICE_RECOGNITION',
                                    'failure': 'failure',
                                })

    sm.execute()

    node.get_logger().info('Recongnition Result ... \n\n  %s'%sm.userdata.recong_text)

    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
