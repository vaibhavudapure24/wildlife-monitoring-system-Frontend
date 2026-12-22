# drone_mission_planner

Exposes `/drone/mission/upload` (`wildlife_gcs_msgs/srv/MissionUpload`), validates waypoint count, altitude bounds, distance from home, and 4S2P battery endurance before pushing waypoints to `/mavros/mission/push` (or storing for simulation).
