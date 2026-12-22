# wildlife_gcs_bringup

Master launch package for the 11-package ROS 2 Wildlife UAV GCS:
- `ros2 launch wildlife_gcs_bringup gcs_sim.launch.py` (`SIMULATION MODE`, Gazebo Harmonic optional, `rosbridge` on port `9090`)
- `ros2 launch wildlife_gcs_bringup gcs_hardware.launch.py fcu_url:=serial:///dev/ttyACM0:57600` (`REAL HARDWARE MODE`, MAVROS 2)
