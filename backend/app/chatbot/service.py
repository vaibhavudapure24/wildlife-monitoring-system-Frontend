"""
DroneAI Assistant Orchestrator Service.

Gathers real-time Telemetry, 4S2P Battery, Wildlife Detection DB, ROS 2 Diagnostics,
and RAG documentation snippets, enforces strict non-fabrication & command safety rules,
and responds either via configured LLM or a deterministic grounded engineering responder.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from typing import Any, Dict, List, Tuple

from sqlalchemy.orm import Session

from .battery_context import collect_battery_context
from .conversation_memory import append_message, get_history
from .knowledge_engine import GUIDES, TECH_TOPICS, fetch_wikipedia_summary, match_guide_or_topic, match_small_talk
from .llm_provider import llm_provider
from .rag_engine import rag_engine
from .ros_context import collect_ros_context
from .telemetry_context import collect_telemetry_context
from .wildlife_context import collect_wildlife_context

SYSTEM_PROMPT = """You are DroneAI Assistant, a senior UAV operations & robotics assistant for the
"AI-Based Wildlife Monitoring System Using High-Endurance UAV with ROS 2 Ground Control Station".
CRITICAL RULES:
1. NEVER invent telemetry, battery, ROS 2, or wildlife detection values. Use ONLY the LIVE CONTEXT JSON provided below.
2. Always state the telemetry/data mode (SIMULATION vs HARDWARE) and timestamp when reporting drone or battery values.
3. Explicitly distinguish MEASURED battery readings from ESTIMATED remaining flight time, and report if per-cell telemetry is unavailable.
4. If live ROS 2 nodes or hardware are offline/unavailable, state that honestly.
5. You may suggest mission parameters, but NEVER claim to execute flight commands automatically—remind operators to use the authorized GCS Control Panel.
6. When answering from RAG_DOCS, cite the exact source document path. Do not claim to have read unindexed files."""


class ChatbotService:
    """Orchestrates grounded context gathering, RAG retrieval, and conversation persistence."""

    def gather_context(self, db: Session, query: str, include_rag: bool = True) -> Dict[str, Any]:
        telemetry = collect_telemetry_context(db)
        battery = collect_battery_context()
        wildlife = collect_wildlife_context(db)
        ros = collect_ros_context()
        rag_hits = rag_engine.query(query, top_k=3) if include_rag else []
        return {
            "telemetry": telemetry,
            "battery": battery,
            "wildlife": wildlife,
            "ros2": ros,
            "rag_docs": rag_hits,
        }

    @staticmethod
    def _extract_sources(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
        sources: List[Dict[str, Any]] = []
        t = ctx["telemetry"]
        b = ctx["battery"]
        w = ctx["wildlife"]
        r = ctx["ros2"]

        sources.append({
            "kind": "live_telemetry",
            "label": f"UAV Telemetry ({t.get('mode', 'UNKNOWN')})",
            "detail": f"Connected={t.get('connected')}, Mode={t.get('flight_mode')}",
            "timestamp": t.get("timestamp"),
        })
        if b.get("available"):
            m = b.get("measured", {})
            sources.append({
                "kind": "battery_bms",
                "label": f"4S2P BMS ({b.get('source', 'unknown')})",
                "detail": f"V={m.get('voltage_v')}V, SoC={m.get('percentage')}%",
                "timestamp": b.get("timestamp"),
            })
        sources.append({
            "kind": "wildlife_db",
            "label": "Wildlife Detection DB",
            "detail": f"Total={w.get('total_wildlife_detections')}, Today={w.get('today_wildlife_detections')}",
            "timestamp": w.get("timestamp"),
        })
        sources.append({
            "kind": "ros2_diagnostics",
            "label": "ROS 2 Bridge",
            "detail": f"rosbridge_connected={r.get('rosbridge_connected')} ({r.get('status')})",
            "timestamp": r.get("timestamp"),
        })
        for doc in ctx.get("rag_docs", []):
            sources.append({
                "kind": "rag_document",
                "label": doc["source"],
                "detail": f"score={doc['score']} (chunk #{doc['chunk_index']})",
                "timestamp": None,
            })
        return sources

    def _format_telemetry_section(self, t: Dict[str, Any], mode_tag: str, ts: str) -> str:
        if not t.get("available") or not t.get("connected"):
            return (
                f"### Live UAV Telemetry (`UNAVAILABLE` @ `{ts}`)\n"
                f"- Live drone telemetry is currently **unavailable/disconnected** (`{t.get('telemetry_status', 'DISCONNECTED')}`)."
            )
        gps = t.get("gps") or {}
        att = t.get("attitude") or {}
        return (
            f"### Live UAV Telemetry (`{mode_tag}` @ `{ts}`)\n"
            f"- **Connection / Arm:** Connected=`{t['connected']}` (`{t['telemetry_status']}`), Armed=`{t['armed']}`, Mode=`{t['flight_mode']}`\n"
            f"- **GPS Location:** `{gps.get('lat')}, {gps.get('lon')}` (`{gps.get('satellites')} sats`, `{gps.get('fix_label')}`)\n"
            f"- **Altitude / Speed:** Relative Alt `{(t.get('relative_alt_m') or 0):.1f} m`, Ground Speed `{(t.get('ground_speed_mps') or 0):.1f} m/s`, Vertical `{(t.get('vertical_speed_mps') or 0):.2f} m/s`\n"
            f"- **Heading & Attitude:** Heading `{t.get('heading_deg')}°` (Roll `{att.get('roll_deg')}°`, Pitch `{att.get('pitch_deg')}°`, Yaw `{att.get('yaw_deg')}°`)\n"
            f"- **Home & Flight Duration:** Distance from Home `{t.get('distance_from_home_m')} m`, Flight Time `{t.get('flight_duration_s')} s`"
        )

    def _format_battery_section(self, q: str, b: Dict[str, Any]) -> str:
        if not b.get("available"):
            return f"### 4S2P Battery Status\nLive battery telemetry is currently unavailable ({b.get('error', 'no BMS reading')})."
        m = b["measured"]
        est = b["estimated"]
        spec = b["spec"]
        thresh = b["thresholds"]
        warn = b.get("warnings") or {}
        health = b.get("health_status", "UNKNOWN")
        sim_note = " (SIMULATION)" if b.get("simulated") else ""

        if m.get("voltage_v") is None and m.get("percentage") is None:
            return (
                f"### 4S2P Battery Status{sim_note}\n"
                f"Battery telemetry is currently **unavailable** (BMS/flight controller hardware is disconnected; no voltage or SoC sensor reading available)."
            )

        cells_available = bool(m.get("cell_telemetry_available") and m.get("cells_v"))
        cells_str = (
            f"{m['cells_v']} V (Imbalance: `{m.get('cell_imbalance_v')} V`)"
            if cells_available
            else "Not reported by active BMS/MAVLink stream (never fabricated)"
        )
        low_cell = m.get("lowest_cell")
        low_cell_str = (
            f"Cell #{low_cell['cell']} (`{low_cell['voltage_v']} V`)"
            if low_cell
            else "Unavailable (per-cell voltages not reported)"
        )

        notes: List[str] = []
        if "lowest" in q or "cell" in q or "imbalance" in q:
            notes.append(f"**Lowest Cell & Balance:** {low_cell_str} | Spread `{m.get('cell_imbalance_v')}` V (alert threshold `>= {thresh.get('imbalance_v', 0.3)} V`).")
        if "overheat" in q or "temp" in q or "hot" in q or "safe" in q:
            temp_v = m.get("temperature_c")
            temp_txt = f"`{temp_v}°C`" if temp_v is not None else "Unavailable"
            overheat_msg = "OVERHEATING WARNING" if warn.get("high_temperature") else "Within thermal limits"
            notes.append(f"**Thermal Check:** Measured temperature {temp_txt} vs cutoff `{thresh.get('high_temp_c', 55.0)}°C` -> **{overheat_msg}**.")
        if warn.get("critical_battery"):
            notes.append(f"**CRITICAL BATTERY:** SoC `{m['percentage']}%` <= critical `{thresh['critical_battery_pct']}%`. Command **RTL/Land** immediately via GCS Control Panel.")
        elif warn.get("low_voltage_or_soc"):
            notes.append(f"**LOW BATTERY WARNING:** SoC `{m['percentage']}%` <= warning `{thresh['low_battery_pct']}%`. Plan Return-To-Launch (RTL).")
        else:
            notes.append(f"**Safety Assessment (`{health}`):** Measured `{m['voltage_v']}V` / `{m['percentage']}%` SoC is healthy above low threshold (`{thresh['low_battery_pct']}%`).")

        soh_str = f", SoH `{m['soh_pct']}%`" if m.get("soh_pct") is not None else ""
        return (
            f"### 4S2P Battery & BMS Status{sim_note} — Health: `{health}`\n"
            f"- **Pack Spec:** `{spec['configuration']} {spec['chemistry']}` (`{spec['nominal_voltage_v']}V` nominal / `{spec['max_voltage_v']}V` max, `{spec['capacity_ah']}Ah`, `{spec['energy_wh']}Wh`)\n"
            f"- **Measured Telemetry (`{b['source']}` @ `{b['timestamp']}`):** Voltage `{m['voltage_v']}V`, Current `{m['current_a']}A`, Power `{m['power_w']}W`, SoC `{m['percentage']}%`{soh_str}, Temp `{m['temperature_c']}°C`, Status `{m['charging_status']}`\n"
            f"- **Individual Cells:** {cells_str}\n"
            f"- **Estimated Values (Computed, Not Direct Sensor):** Remaining capacity `{est['remaining_capacity_ah']}Ah` (`{est['remaining_energy_wh']}Wh`), Remaining flight time ~`{est['estimated_remaining_flight_min']} min`\n"
            + "\n".join(f"- {n}" for n in notes)
        )

    def _format_wildlife_section(self, w: Dict[str, Any]) -> str:
        latest = w.get("latest_detection")
        latest_line = (
            f"`{latest['species']}` (confidence `{(latest['confidence'] * 100):.1f}%`, camera `{latest['camera_id']}`, "
            f"GPS `{latest['gps_lat']}, {latest['gps_lon']}`, at `{latest['timestamp']}`)"
            if latest
            else "No wildlife detections recorded in database yet."
        )
        area = w.get("highest_activity_area")
        area_str = f"`{area['camera_or_zone']}` ({area['count']} detections)" if area else "N/A"
        tracks = w.get("recent_tracks") or []
        track_str = ", ".join(f"`{tr['track_uid']}` ({tr['species']})" for tr in tracks[:3]) or "No active tracks logged"
        alerts = w.get("recent_alerts") or []
        alert_str = "; ".join(f"[{a['severity']}] {a['type']}: {a['message']}" for a in alerts[:2]) or "None"
        return (
            f"### Wildlife Detection Records & Tracking (Database @ `{w['timestamp']}`)\n"
            f"- **Total Wildlife Detections:** `{w['total_wildlife_detections']}` (**Today:** `{w['today_wildlife_detections']}`)\n"
            f"- **Unique Tracked Animals:** `{w['tracked_unique_animals']}` | **Unacknowledged Alerts:** `{w['unacknowledged_alerts']}`\n"
            f"- **Species Breakdown:** `{json.dumps(w['species_counts'])}`\n"
            f"- **Recent Tracks:** {track_str}\n"
            f"- **Active Alerts:** {alert_str}\n"
            f"- **Highest Activity Camera/Zone:** {area_str}\n"
            f"- **Latest Wildlife Detection:** {latest_line}"
        )

    def _format_ros_section(self, r: Dict[str, Any]) -> str:
        topics_md = "\n".join(
            f"  - `{name}`: `{info.get('hz', 0)} Hz`" for name, info in (r.get("topics") or {}).items()
        )
        px4_str = "Connected" if r.get("px4_connected") else "Disconnected"
        if not r.get("rosbridge_connected"):
            return (
                f"### ROS 2 ({r.get('distro', 'jazzy')}) & PX4 Status (`{r.get('status')}`)\n"
                f"- **PX4 / MAVLink Link:** `{px4_str}` (Mode: `{r.get('flight_mode')}`, Armed: `{r.get('armed')}`)\n"
                f"- **rosbridge (`{r.get('rosbridge_uri')}`):** Disconnected (`{r.get('last_error')}`)\n"
                f"- **Subsystems:** GPS OK=`{r.get('gps_ok')}` | Camera OK=`{r.get('camera_ok')}` | BMS OK=`{r.get('battery_ok')}` | AI Inference=`{r.get('ai_inference_ok')}`\n"
                f"- **Workspace Packages ({len(r.get('workspace_packages', []))}):** `{', '.join(r.get('workspace_packages', []))}`\n"
                f"- **Topics Snapshot:**\n{topics_md}\n\n"
                "Start `GCS/ros2_ws/docker-compose.ros2.yml` and click **Connect rosbridge (9090)** in **ROS 2 Diagnostics** for live DDS node metrics."
            )
        return (
            f"### ROS 2 ({r.get('distro', 'jazzy')}) & PX4 Status (`{r.get('status')}` @ `{r.get('timestamp')}`)\n"
            f"- **PX4 / MAVLink Link:** `{px4_str}` (Mode: `{r.get('flight_mode')}`, Armed: `{r.get('armed')}`)\n"
            f"- **DDS Active Nodes ({len(r.get('nodes', []))}):** `{', '.join(r.get('nodes', []))}`\n"
            f"- **Subsystems:** FC=`{r.get('fc_connected')}`, GPS=`{r.get('gps_ok')}`, Camera=`{r.get('camera_ok')}`, BMS=`{r.get('battery_ok')}`, AI=`{r.get('ai_inference_ok')}`\n"
            f"- **Topics:**\n{topics_md}"
        )

    def _format_mission_section(self, t: Dict[str, Any], mode_tag: str) -> str:
        lm = t.get("latest_mission")
        mp = t.get("mission_progress") or {}
        if not lm:
            return (
                "### Mission Planner\n"
                "No mission is currently uploaded in the database.\n\n"
                "**Suggested Wildlife Patrol Configuration (requires operator validation & upload in Mission Planner):**\n"
                "- Altitude: `45–60 m` AGL (balanced YOLO11 GSD vs obstacle clearance)\n"
                "- Speed: `6–8 m/s` (reduces motion blur on camera frames)\n"
                "- Enable **Return-to-Home (RTL)** on completion and verify 4S2P battery endurance (`>= 20%` RTH reserve)."
            )
        rem_wps = max(0, len(lm.get("waypoints", [])) - int(mp.get("waypoint_index", 0)))
        return (
            f"### Mission Status: `{lm['name']}` (`{lm['status']}`)\n"
            f"- **Total Waypoints:** `{len(lm.get('waypoints', []))}` (**Remaining:** `{rem_wps}`)\n"
            f"- **Distance & Estimated Duration:** `{lm['total_distance_m']} m`, ~`{round(lm['estimated_duration_s'])} s`\n"
            f"- **Default Alt / Speed:** `{lm['default_alt_m']} m` @ `{lm['default_speed_mps']} m/s` | RTL on complete: `{lm['rtl_on_complete']}`\n"
            f"- **Execution State:** Active=`{mp.get('active')}`, Paused=`{mp.get('paused')}` (`{mode_tag}`)"
        )

    def _deterministic_grounded_reply(
        self,
        question: str,
        ctx: Dict[str, Any],
        history: List[Dict[str, Any]] | None = None,
    ) -> str:
        q = question.lower()
        t = ctx["telemetry"]
        b = ctx["battery"]
        w = ctx["wildlife"]
        r = ctx["ros2"]
        rag = ctx.get("rag_docs", [])
        mode_tag = "SIMULATION MODE" if t.get("simulated") else t.get("mode", "HARDWARE")
        ts = t.get("timestamp") or dt.datetime.now(dt.timezone.utc).isoformat()

        # 0. Greetings, small talk & capabilities
        stripped_q = q.strip(" !?.,")
        if stripped_q in {"hi", "hello", "hey", "hii", "hlo", "good morning", "good evening", "help", "who are you", "what can you do", "start"}:
            llm_note = (
                f"\n- **External LLM:** `{llm_provider.provider_name}` returned an error (`{llm_provider.last_error}`), so built-in grounded Q&A, guides, and RAG are handling responses."
                if llm_provider.last_error
                else ""
            )
            return (
                f"Hello! I am **DroneAI Assistant** (`{mode_tag}` @ `{ts}`).\n\n"
                "Ask me **anything** — I can answer live operational questions or guide you step by step:\n"
                "- **Step-by-Step Guidance:** *\"Guide me\"*, *\"How to fix Gemini API key\"*, *\"Viva Q&A\"*, *\"How to deploy\"*\n"
                "- **Live UAV Telemetry & Missions:** altitude, GPS coordinates, speed, heading, waypoints\n"
                "- **4S2P Battery BMS:** pack voltage, lowest cell, imbalance, thermal safety, flight time\n"
                "- **Wildlife & ROS 2:** YOLO11 sightings, ByteTrack trails, alerts, PX4/rosbridge health\n"
                "- **General Engineering & Concepts:** YOLO11, ByteTrack, BQ76930, MAVLink, ROS 2 Jazzy, or any general topic"
                f"{llm_note}"
            )

        small = match_small_talk(question)
        if small:
            return small

        # 1. Flight command / control safety guard
        if any(k in q for k in ("arm the drone", "takeoff now", "land now", "execute command", "fly to", "rtl now")):
            return (
                f"I cannot execute flight commands automatically. Current link state is **{mode_tag}** "
                f"(connected: `{t.get('connected')}`, armed: `{t.get('armed')}`).\n\n"
                "To execute **Arm / Takeoff / Land / RTL / Mission Start**, use the authorized **GCS Control Panel** "
                "which enforces telemetry heartbeat checks, altitude/geofence validation, and operator confirmation."
            )

        # Follow-up intent augmentation using recent history
        if history and any(p in q for p in ("which cell", "is it safe", "is it overheating", "more detail", "explain that", "any alert", "how much left", "next step", "what next")):
            prev_text = " ".join(m.get("content", "").lower() for m in history[-3:])
            if "battery" in prev_text or "4s2p" in prev_text or "voltage" in prev_text:
                q = f"{q} battery"
            elif "wildlife" in prev_text or "species" in prev_text or "detection" in prev_text:
                q = f"{q} wildlife"
            elif "ros" in prev_text or "px4" in prev_text:
                q = f"{q} ros2"

        # 2. Priority domain matching (supports compound live operational queries)
        wants_battery = any(k in q for k in ("battery", "voltage", "4s2p", "soc", "soh", "mah", "capacity", "flight time", "return the drone", "discharge", "cell", "lowest", "imbalance", "overheat", "temp", "bq76930", "ina228"))
        wants_wildlife = any(k in q for k in ("animal", "wildlife", "species", "detected", "detection", "confidence", "poach", "area", "summarize today", "track", "alert"))
        wants_ros = any(k in q for k in ("ros", "px4", "mavros", "dds", "node", "topic", "diagnostics", "camera node", "detection node", "communication error", "jazzy"))
        wants_mission = any(k in q for k in ("mission", "waypoint", "route")) or ("plan" in q and "flight" in q)
        wants_telemetry = any(k in q for k in ("altitude", "gps", "location", "armed", "flight mode", "speed", "home", "flying", "connected", "heading", "yaw", "roll", "pitch", "telemetry")) or (
            "status" in q and not (wants_battery or wants_ros or wants_wildlife or wants_mission)
        )

        # Explicit step-by-step guide requests take priority when user asks "how to / guide / viva / fix gemini / deploy"
        is_howto = any(k in q for k in ("guide", "how to", "how do i", "step by step", "viva", "presentation", "fix gemini", "403", "deploy", "vercel", "render", "tutorial", "walkthrough"))
        if is_howto:
            for g in GUIDES:
                if any(k in q for k in g["keywords"]):
                    return g["body"]

        sections: List[str] = []
        if wants_telemetry:
            sections.append(self._format_telemetry_section(t, mode_tag, ts))
        if wants_battery:
            sections.append(self._format_battery_section(q, b))
        if wants_wildlife:
            sections.append(self._format_wildlife_section(w))
        if wants_ros:
            sections.append(self._format_ros_section(r))
        if wants_mission:
            sections.append(self._format_mission_section(t, mode_tag))

        if sections:
            return "\n\n".join(sections)

        # 3. Uploaded documents / RAG file inspection
        if any(k in q for k in ("uploaded", "pdf", "documents", "files indexed", "rag list")) or any(
            os.path.basename(sf).lower().split(".")[0] in q for sf in rag_engine.skipped_files if len(os.path.basename(sf)) > 4
        ):
            skipped_note = (
                f"\n- **Skipped / Image-Only Files (0 extractable text):** `{', '.join(rag_engine.skipped_files)}`"
                if rag_engine.skipped_files
                else ""
            )
            return (
                f"### RAG Knowledge Base Inventory\n"
                f"- **Indexed Chunks:** `{len(rag_engine.chunks)}` across `{len(rag_engine.documents)}` documents\n"
                f"- **Indexed Files:** `{', '.join(rag_engine.documents[:12])}`"
                f"{' ...' if len(rag_engine.documents) > 12 else ''}"
                f"{skipped_note}"
            )

        # 4. Technical encyclopedia & guides
        guide_or_topic = match_guide_or_topic(question)
        if guide_or_topic:
            return guide_or_topic

        # 5. RAG documentation lookup
        if rag and float(rag[0].get("score", 0)) >= 0.08:
            cited = "\n\n".join(
                f"**Source: `{doc['source']}` (chunk #{doc['chunk_index']}, relevance `{doc['score']}`)**\n> {doc['excerpt']}"
                for doc in rag
            )
            return f"### Project Documentation Matches\n\n{cited}"

        return ""

    async def build_grounded_reply(
        self,
        question: str,
        ctx: Dict[str, Any],
        history: List[Dict[str, Any]] | None = None,
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """Async grounded responder that adds cited open-knowledge lookup when Gemini is unavailable."""
        extra_sources: List[Dict[str, Any]] = []
        reply = self._deterministic_grounded_reply(question, ctx, history=history)
        if reply:
            return reply, extra_sources

        # Try Wikipedia summary for general knowledge questions when external LLM failed/unconfigured
        wiki = await fetch_wikipedia_summary(question)
        if wiki:
            extra_sources.append({
                "kind": "general_knowledge",
                "label": f"Wikipedia: {wiki['title']}",
                "detail": wiki["url"] or "Open knowledge reference",
                "timestamp": None,
            })
            ref_line = f"_Reference: {wiki['url']}_\n" if wiki.get("url") else ""
            reply = (
                f"### {wiki['title']}\n"
                f"{wiki['extract']}\n\n"
                f"{ref_line}"
                "Would you like me to relate this to your Wildlife Drone / BMS / ROS 2 project or guide you further?"
            ).strip()
            return reply, extra_sources

        # Conversational coaching fallback instead of dumping a raw telemetry block
        llm_err = f" *(Note: {llm_provider.last_error})*" if llm_provider.last_error else ""
        return (
            f"I want to help directly with **\"{question}\"**!{llm_err}\n\n"
            "Right now I am running in **Local Grounded Assistant** mode without an active cloud LLM key, so I answer best when you ask me about:\n"
            "1. **System Walkthrough / Guidance:** e.g., *\"Guide me step by step\"*, *\"How to fix Gemini API key\"*, *\"Prepare me for Viva Q&A\"*\n"
            "2. **Live Drone & BMS Data:** *\"Battery status & lowest cell\"*, *\"Live altitude & GPS\"*, *\"Latest wildlife detections\"*, *\"ROS 2 / PX4 link\"*\n"
            "3. **Engineering Topics:** *\"Explain YOLO11 + ByteTrack\"*, *\"How does 4S2P BQ76930 BMS work?\"*, *\"What is MAVLink / uXRCE-DDS?\"*\n"
            "4. **General Definitions:** *\"What is <topic>?\"* or upload a searchable PDF/Markdown manual via the upload icon.\n\n"
            "Tell me what you're trying to do right now and I will guide you step by step!",
            extra_sources,
        )

    def _build_llm_messages(self, db: Session, operator: str, session_id: str, question: str, ctx: Dict[str, Any]) -> List[Dict[str, str]]:
        history = get_history(db, session_id=session_id, operator=operator, limit=12)
        compact_ctx = {
            "telemetry": {k: v for k, v in ctx["telemetry"].items() if k != "recent_flights"},
            "battery": ctx["battery"],
            "wildlife": {
                "total": ctx["wildlife"].get("total_wildlife_detections"),
                "today": ctx["wildlife"].get("today_wildlife_detections"),
                "species_counts": ctx["wildlife"].get("species_counts"),
                "latest": ctx["wildlife"].get("latest_detection"),
                "alerts": ctx["wildlife"].get("unacknowledged_alerts"),
            },
            "ros2": {
                "status": ctx["ros2"].get("status"),
                "distro": ctx["ros2"].get("distro"),
                "rosbridge_connected": ctx["ros2"].get("rosbridge_connected"),
                "px4_connected": ctx["ros2"].get("px4_connected"),
                "nodes": ctx["ros2"].get("nodes"),
                "last_error": ctx["ros2"].get("last_error"),
            },
            "rag_docs": ctx.get("rag_docs", []),
        }
        msgs: List[Dict[str, str]] = [
            {"role": "system", "content": f"{SYSTEM_PROMPT}\n\nLIVE_CONTEXT_JSON:\n{json.dumps(compact_ctx, default=str)[:9500]}"}
        ]
        for h in history[-6:]:
            msgs.append({"role": h["role"], "content": h["content"]})
        msgs.append({"role": "user", "content": question})
        return msgs

    async def answer(
        self,
        db: Session,
        *,
        operator: str,
        session_id: str,
        message: str,
        include_rag: bool = True,
    ) -> Dict[str, Any]:
        prior_history = get_history(db, session_id=session_id, operator=operator, limit=8)
        ctx = self.gather_context(db, message, include_rag=include_rag)
        sources = self._extract_sources(ctx)
        data_mode = "SIMULATION" if ctx["telemetry"].get("simulated") else str(ctx["telemetry"].get("mode", "HARDWARE"))

        append_message(db, session_id=session_id, operator=operator, role="user", content=message, data_mode=data_mode)

        used_llm = False
        reply: str | None = None
        if llm_provider.is_configured:
            llm_msgs = self._build_llm_messages(db, operator, session_id, message, ctx)
            reply = await llm_provider.complete(llm_msgs)
            if reply:
                used_llm = True

        if not reply:
            reply, extra_sources = await self.build_grounded_reply(message, ctx, history=prior_history)
            sources.extend(extra_sources)

        saved = append_message(
            db,
            session_id=session_id,
            operator=operator,
            role="assistant",
            content=reply,
            sources=sources,
            data_mode=data_mode,
        )
        saved_ts = (
            (saved.timestamp if saved.timestamp.tzinfo else saved.timestamp.replace(tzinfo=dt.timezone.utc)).isoformat()
            if saved.timestamp
            else dt.datetime.now(dt.timezone.utc).isoformat()
        )
        return {
            "reply": reply,
            "session_id": session_id,
            "message_id": saved.id,
            "provider": llm_provider.provider_name if used_llm else "grounded_local_fallback",
            "model": llm_provider.model if used_llm else "system-context-rag-v1",
            "used_llm": used_llm,
            "llm_error": None if used_llm else llm_provider.last_error,
            "data_mode": data_mode,
            "telemetry_timestamp": ctx["telemetry"].get("timestamp"),
            "sources": sources,
            "timestamp": saved_ts,
        }


chatbot_service = ChatbotService()
