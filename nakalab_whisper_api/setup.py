#!/usr/bin/env python3
import os
from setuptools import find_packages, setup

package_name = 'nakalab_whisper_api'
data_files = []
data_files.append(
    ("share/ament_index/resource_index/packages", ["resource/" + package_name])
)
data_files.append(("share/" + package_name, ["package.xml"]))


def package_files(directory, data_files):
    for path, directories, filenames in os.walk(directory):
        directories[:] = [name for name in directories
                          if not name.startswith('.') and name != '__pycache__']
        files = [os.path.join(path, name) for name in filenames
                 if not name.startswith('.') and not name.endswith(('.pyc', '.swp'))]
        if files:
            data_files.append(
                (
                    "share/" + package_name + "/" + path,
                    files,
                )
            )
    return data_files


# Add directories
data_files = package_files("demos", data_files)

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=data_files,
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
            'api_demo = demos.api_demo:main'
        ],
    },
)
