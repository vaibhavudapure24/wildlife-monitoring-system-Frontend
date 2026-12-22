"""Master REAL HARDWARE launch (MAVROS 2 + ESP32 BMS + USB/RTSP camera + RViz2)."""

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    mapping_dir = get_package_share_directory("drone_mapping")
    with open(os.path.join(mapping_dir, "urdf", "wildlife_uav.urdf"), "r", encoding="utf-8") as f:
        robot_desc = f.read()
    rviz_cfg = os.path.join(mapping_dir, "rviz", "drone_gcs.rviz")

    fcu_url = LaunchConfiguration("fcu_url")
    hw_enabled = LaunchConfiguration("hardware_control_enabled")
    cam_type = LaunchConfiguration("camera_type")
    cam_uri = LaunchConfiguration("camera_uri")
    use_rviz = LaunchConfiguration("use_rviz")

    return LaunchDescription([
        DeclareLaunchArgument("fcu_url", default_value="udp://:14550@"),
        DeclareLaunchArgument("hardware_control_enabled", default_value="false"),
        DeclareLaunchArgument("camera_type", default_value="rtsp"),
        DeclareLaunchArgument("camera_uri", default_value="rtsp://192.168.1.30:554/live"),
        DeclareLaunchArgument("use_rviz", default_value="false"),
        Node(package="mavros", executable="mavros_node", parameters=[{"fcu_url": fcu_url}]),
        Node(package="robot_state_publisher", executable="robot_state_publisher", parameters=[{"robot_description": robot_desc}]),
        Node(package="drone_telemetry", executable="telemetry_node", parameters=[{"simulation_mode": False}]),
        Node(package="drone_control", executable="control_node", parameters=[{"simulation_mode": False, "hardware_control_enabled": hw_enabled}]),
        Node(package="battery_monitor", executable="battery_monitor_node", parameters=[{"simulation_mode": False}]),
        Node(package="drone_navigation", executable="navigation_node"),
        Node(package="drone_mission_planner", executable="mission_planner_node", parameters=[{"simulation_mode": False}]),
        Node(package="drone_camera", executable="camera_node", parameters=[{"source_type": cam_type, "source_uri": cam_uri}]),
        Node(package="wildlife_detection", executable="wildlife_detector_node"),
        Node(package="drone_mapping", executable="mapping_node"),
        Node(package="drone_diagnostics", executable="diagnostics_node"),
        Node(package="rosbridge_server", executable="rosbridge_websocket", parameters=[{"port": 9090}]),
        Node(package="rviz2", executable="rviz2", arguments=["-d", rviz_cfg], condition=IfCondition(use_rviz)),
    ])
