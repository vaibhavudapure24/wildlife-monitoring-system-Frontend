# drone_diagnostics

Tracks ROS 2 node liveness, topic publish Hz & delay across `/drone/telemetry`, `/camera/image_raw`, `/battery/status`, and `/wildlife/detections`, publishing JSON status on `/gcs/diagnostics` and `wildlife_gcs_msgs/NodeDiagnostics` on `/diagnostics`.
