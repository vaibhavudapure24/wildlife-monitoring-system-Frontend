"""Gazebo Harmonic simulation launch for the Wildlife UAV Reserve world."""

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import ExecuteProcess


def generate_launch_description() -> LaunchDescription:
    pkg_dir = get_package_share_directory("drone_simulation")
    world_path = os.path.join(pkg_dir, "worlds", "wildlife_reserve.sdf")
    return LaunchDescription([
        ExecuteProcess(cmd=["gz", "sim", "-r", "-s", world_path], output="screen"),
    ])
