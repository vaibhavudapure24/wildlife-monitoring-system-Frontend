# battery_monitor

Monitors the custom **4S2P Lithium-ion pack (`14.4V` nominal / `16.8V` max, `10Ah`, `144Wh`)** over ESP32-S3 Serial/UART JSON (`/dev/ttyACM0` @ `115200`) or `/mavros/battery`, publishing `/battery/status` (`wildlife_gcs_msgs/Battery4S2P`) and `/drone/battery` (`sensor_msgs/BatteryState`).

Never fabricates individual cell voltages when hardware does not report them (`cell_telemetry_available=false`, `cell_voltages_v=[]`).
