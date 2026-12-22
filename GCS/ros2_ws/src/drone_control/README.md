# drone_control

Provides `/drone/command` (`wildlife_gcs_msgs/srv/DroneCommand`) supporting `ARM`, `DISARM`, `TAKEOFF`, `LAND`, `RTL`, `HOLD`, `SET_MODE`, `MISSION_START`, `MISSION_PAUSE`, and `MISSION_CANCEL`.

Safety guarantees:
- Requires operator confirmation for critical actions.
- Verifies telemetry connection and home-radius/altitude safety bounds.
- Never sends real MAVROS flight commands when `simulation_mode:=true`.
- Requires explicit `hardware_control_enabled:=true` in real hardware mode.
