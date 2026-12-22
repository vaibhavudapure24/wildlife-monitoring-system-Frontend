# drone_telemetry

Subscribes to MAVROS 2 topics (`/mavros/state`, `/mavros/global_position/global`, `/mavros/imu/data`, `/mavros/battery`, `/mavros/vfr_hud`, `/mavros/home_position/home`) or simulated UAV state when `simulation_mode:=true`, and publishes standardized telemetry on:
- `/drone/telemetry` (`wildlife_gcs_msgs/DroneTelemetry`)
- `/drone/gps` (`sensor_msgs/NavSatFix`)
- `/drone/attitude` (`geometry_msgs/Vector3Stamped`, roll/pitch/yaw deg)
- `/drone/battery` (`sensor_msgs/BatteryState`)
- `/drone/flight_mode` (`std_msgs/String`)
- `/drone/connection_status` (`std_msgs/Bool`)
