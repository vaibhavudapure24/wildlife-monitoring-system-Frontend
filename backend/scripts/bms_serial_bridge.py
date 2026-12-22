#!/usr/bin/env python3
"""
ESP32-S3 BMS Serial Bridge (115200 baud JSON -> FastAPI POST /battery/telemetry).

Reads newline-delimited JSON packets emitted by the ESP32-S3 BMS firmware
(TI BQ76930 AFE + TI INA228 current/power monitor) over USB/UART serial
and forwards them to the FastAPI backend.

Usage:
    python3 scripts/bms_serial_bridge.py --port /dev/ttyACM0 --baud 115200 \
        --api-url http://localhost:8000 --api-key "$API_SECRET_KEY"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import httpx
import serial


def run_bridge(port: str, baud: int, api_url: str, api_key: str) -> None:
    endpoint = f"{api_url.rstrip('/')}/battery/telemetry"
    headers = {"X-API-Key": api_key, "Content-Type": "application/json"}

    print(f"[BMS-SERIAL] Opening {port} @ {baud} baud -> {endpoint}")
    with serial.Serial(port, baudrate=baud, timeout=2.0) as ser, httpx.Client(timeout=5.0) as client:
        while True:
            try:
                raw = ser.readline().decode("utf-8", errors="ignore").strip()
                if not raw:
                    continue
                payload = json.loads(raw)
                resp = client.post(endpoint, json=payload, headers=headers)
                if resp.status_code >= 400:
                    print(f"[BMS-SERIAL] HTTP {resp.status_code}: {resp.text}", file=sys.stderr)
                else:
                    data = resp.json()
                    pack = data.get("pack", {})
                    print(
                        f"[BMS-SERIAL] Forwarded OK | V={pack.get('voltage_v')}V "
                        f"I={pack.get('current_a')}A SoC={pack.get('soc_pct')}%"
                    )
            except json.JSONDecodeError:
                continue
            except KeyboardInterrupt:
                print("\n[BMS-SERIAL] Bridge stopped cleanly.")
                break
            except Exception as exc:
                print(f"[BMS-SERIAL] Bridge error: {exc}", file=sys.stderr)
                time.sleep(1.0)


def main() -> None:
    parser = argparse.ArgumentParser(description="ESP32-S3 BMS Serial-to-HTTP Bridge")
    parser.add_argument("--port", default=os.getenv("BMS_SERIAL_PORT", "/dev/ttyACM0"))
    parser.add_argument("--baud", type=int, default=int(os.getenv("BMS_SERIAL_BAUD", "115200")))
    parser.add_argument("--api-url", default=os.getenv("WILDLIFE_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--api-key", default=os.getenv("API_SECRET_KEY", ""))
    args = parser.parse_args()
    run_bridge(args.port, args.baud, args.api_url, args.api_key)


if __name__ == "__main__":
    main()
