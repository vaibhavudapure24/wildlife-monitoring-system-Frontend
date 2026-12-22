# ROS 2 GCS Workspace (`GCS/ros2_ws`)

Contains all 11 modular ROS 2 Jazzy packages + `wildlife_gcs_msgs`:
1. `wildlife_gcs_bringup`
2. `drone_telemetry`
3. `drone_control`
4. `drone_navigation`
5. `drone_mission_planner`
6. `drone_camera`
7. `wildlife_detection`
8. `battery_monitor`
9. `drone_mapping`
10. `drone_diagnostics`
11. `drone_simulation`

## Running on Nobara Linux via Docker (Recommended)
```bash
cd GCS/ros2_ws
docker compose -f docker-compose.ros2.yml up --build
```
This launches the ROS 2 Jazzy nodes and `rosbridge_websocket` on `ws://localhost:9090`, which connects directly to the FastAPI backend (`GCS/backend/ros2_bridge.py`) and React GCS dashboard (`/gcs`).
