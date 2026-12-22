std_msgs/Header header
bool simulated
string source               # esp32_serial | mavlink | simulation
float32 pack_voltage_v
float32 current_a
float32 power_w
float32 soc_percentage
float32 remaining_capacity_ah
float32 remaining_energy_wh
float32 temperature_c
float32[] cell_voltages_v   # Empty when real BMS does not report per-cell voltages (never fabricated)
bool cell_telemetry_available
float32 estimated_flight_time_min
bool low_battery_warning
bool critical_battery_warning
string charging_status
