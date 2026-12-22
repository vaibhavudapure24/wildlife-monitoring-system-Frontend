# drone_camera

C++ (`rclcpp`) camera ingestion node using OpenCV and `image_transport` (automatically provides raw + `compressed` transports on `/camera/image_raw`) with USB, CSI (GStreamer), RTSP, and simulation test-frame support, plus `/camera/capture_snapshot` (`std_srvs/Trigger`).
