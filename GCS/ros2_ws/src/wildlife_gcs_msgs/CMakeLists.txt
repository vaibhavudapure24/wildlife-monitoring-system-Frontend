cmake_minimum_required(VERSION 3.8)
project(wildlife_gcs_msgs)

find_package(ament_cmake REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/DroneTelemetry.msg"
  "msg/WildlifeDetection.msg"
  "msg/Battery4S2P.msg"
  "msg/NodeDiagnostics.msg"
  "srv/DroneCommand.srv"
  "srv/MissionUpload.srv"
  DEPENDENCIES std_msgs geometry_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
