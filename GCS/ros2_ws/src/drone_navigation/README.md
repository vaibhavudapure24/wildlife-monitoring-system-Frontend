# drone_navigation

Uses `GeographicLib` (`Geodesic.WGS84`) to convert UAV `/drone/telemetry` GPS latitude/longitude into local ENU (`map -> odom -> base_link -> camera_link`) TF2 transforms for RViz2 and local navigation.
