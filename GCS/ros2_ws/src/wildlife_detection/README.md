# wildlife_detection

Subscribes to `/camera/image_raw` and forwards sampled frames to the existing FastAPI `/detect` YOLO service (reusing the repository's single YOLO detector rather than loading a duplicate model). Filters strictly for wildlife classes (excludes `person`, vehicles, etc.), associates UAV GPS from `/drone/gps`, and publishes:
- `/wildlife/detections` (`wildlife_gcs_msgs/WildlifeDetection`)
- `/wildlife/annotated_image` (`sensor_msgs/Image`)
- `/wildlife/detection_markers` (`visualization_msgs/MarkerArray` for RViz2)
- `/wildlife/detection_events` (`std_msgs/String` JSON log)
