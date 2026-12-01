from setuptools import find_packages, setup

package_name = 'nakalab_whisper_ros2'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='GAI-313',
    maintainer_email='nakatogawagai@gmail.com',
    description='TODO: Package description',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'nakalab_whisper_ros2 = nakalab_whisper_ros2.nakalab_whisper_ros2:main',
            'mic_publisher = nakalab_whisper_ros2.mic_publisher:main',
            'audio_data_publisher = nakalab_whisper_ros2.audio_data_publisher:main',
        ],
    },
)
