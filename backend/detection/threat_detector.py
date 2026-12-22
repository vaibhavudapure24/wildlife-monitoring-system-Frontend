"""
AI Wildlife Threat, Human-Animal Interaction & Temporal Anomaly Analyzer.

Combines YOLO object/species detections, ByteTrack persistent IDs, bounding-box
kinematics, optional YOLO11-Pose keypoints (if `yolo11n-pose.pt` is available locally),
and multi-frame temporal persistence to classify:
  1. Person approaching or chasing a wild animal (`person_approaching_or_chasing`)
  2. Suspected weapon aiming posture (`suspected_weapon_aiming`)
  3. Suspected animal attack / contact (`suspected_animal_attack`)
  4. Physical harm / striking interaction (`physical_harm_interaction`)
  5. Suspicious hunting / stalking activity (`suspicious_hunting_activity`)
  6. Animal collapse / fall / distress (`animal_distress_or_fall`)
  7. Sudden animal fleeing response (`sudden_animal_fleeing`)
  8. Multiple people surrounding an animal (`crowd_surrounding_animal`)

Safety & Accuracy Principle:
- Requires multi-frame temporal persistence before raising `RED` critical incidents.
- Clearly distinguishes detected behavioral/kinematic indicators from confirmed harm;
  never claims a confirmed firearm discharge solely from standard COCO object weights.
"""

from __future__ import annotations

import math
import os
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np

from utils.config_loader import resolve_path
from utils.logger import get_logger

logger = get_logger(__name__)

COCO_ANIMAL_CLASSES = {
    "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe",
}

NON_ANIMAL_COCO = {
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
    "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
    "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake",
    "chair", "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop",
    "mouse", "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush", "weapon", "gun", "rifle", "pistol", "bow", "spear",
}

# Objects that may serve only as weak secondary posture cues (never standalone proof)
WEAPON_CUE_OBJECTS = {"weapon", "gun", "rifle", "pistol", "firearm", "knife", "baseball bat", "bow", "spear"}


def is_animal_label(label: str) -> bool:
    norm = (label or "").strip().lower()
    if not norm:
        return False
    if norm in COCO_ANIMAL_CLASSES:
        return True
    return norm not in NON_ANIMAL_COCO


def _box_center(b: Tuple[float, float, float, float]) -> Tuple[float, float]:
    return (b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5


def _box_diag(b: Tuple[float, float, float, float]) -> float:
    return max(1.0, math.hypot(b[2] - b[0], b[3] - b[1]))


def _box_aspect(b: Tuple[float, float, float, float]) -> float:
    return (b[3] - b[1]) / max(1.0, b[2] - b[0])


def _box_iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (area_a + area_b - inter)


@dataclass
class ThreatFinding:
    alert_level: str  # GREEN | YELLOW | RED
    threat_type: str
    animal_species: str
    confidence_score: float
    description: str
    person_track_ids: List[int] = field(default_factory=list)
    animal_track_ids: List[int] = field(default_factory=list)
    confirmed_frames: int = 1
    is_critical: bool = False
    is_behavioral_indicator_only: bool = True


class OptionalPoseEstimator:
    """Lazy YOLO11-Pose helper (active only when `models/yolo11n-pose.pt` exists locally)."""

    def __init__(self) -> None:
        self._checked = False
        self._model: Any = None

    def _ensure_loaded(self) -> Any:
        if self._checked:
            return self._model
        self._checked = True
        pose_path = resolve_path("models/yolo11n-pose.pt")
        if os.path.exists(str(pose_path)):
            try:
                from ultralytics import YOLO

                self._model = YOLO(str(pose_path))
                logger.info(f"Loaded local YOLO11-Pose model from {pose_path}")
            except Exception as exc:
                logger.warning(f"YOLO11-Pose disabled: {exc}")
                self._model = None
        return self._model

    def detect_arm_extension_vectors(
        self, frame: np.ndarray, person_boxes: List[Tuple[int, Tuple[float, float, float, float]]]
    ) -> Dict[int, Dict[str, Any]]:
        """
        If local pose weights exist, returns per-person arm extension direction unit vector
        from shoulder -> wrist to support aiming/striking analysis.
        """
        model = self._ensure_loaded()
        if model is None or not person_boxes:
            return {}
        try:
            res = model.predict(frame, verbose=False, conf=0.35)
            if not res or res[0].keypoints is None:
                return {}
            kps_xy = res[0].keypoints.xy.cpu().numpy()
            kps_boxes = res[0].boxes.xyxy.cpu().numpy()
            out: Dict[int, Dict[str, Any]] = {}
            for pid, pbox in person_boxes:
                best_idx = -1
                best_iou = 0.3
                for idx, kbox in enumerate(kps_boxes):
                    iou = _box_iou(pbox, (float(kbox[0]), float(kbox[1]), float(kbox[2]), float(kbox[3])))
                    if iou > best_iou:
                        best_iou = iou
                        best_idx = idx
                if best_idx < 0 or len(kps_xy[best_idx]) < 11:
                    continue
                pts = kps_xy[best_idx]
                # COCO pose indices: 5/6 shoulders, 9/10 wrists
                vecs = []
                for s_i, w_i in ((5, 9), (6, 10)):
                    sx, sy = float(pts[s_i][0]), float(pts[s_i][1])
                    wx, wy = float(pts[w_i][0]), float(pts[w_i][1])
                    if sx > 0 and wx > 0:
                        length = math.hypot(wx - sx, wy - sy)
                        if length > max(12.0, 0.25 * (pbox[2] - pbox[0])):
                            vecs.append(((wx - sx) / length, (wy - sy) / length, length))
                if vecs:
                    # Pick most extended arm
                    vx, vy, vlen = max(vecs, key=lambda x: x[2])
                    out[pid] = {"dir": (vx, vy), "length": vlen}
            return out
        except Exception as exc:
            logger.debug(f"Pose keypoint evaluation skipped: {exc}")
            return {}


class ThreatAnalyzer:
    """
    Stateful multi-frame human-animal interaction & animal distress classifier per camera/video.
    """

    def __init__(self, history_len: int = 20) -> None:
        self._history_len = history_len
        self._pose = OptionalPoseEstimator()
        self._animal_hist: Dict[int, Deque[Dict[str, Any]]] = defaultdict(lambda: deque(maxlen=history_len))
        self._person_hist: Dict[int, Deque[Dict[str, Any]]] = defaultdict(lambda: deque(maxlen=history_len))
        self._pair_hist: Dict[Tuple[int, int], Deque[Dict[str, Any]]] = defaultdict(lambda: deque(maxlen=history_len))
        self._streak_counts: Dict[Tuple[str, str], int] = defaultdict(int)

    def _bump_streak(self, threat_type: str, entity_key: str, active: bool) -> int:
        key = (threat_type, entity_key)
        if active:
            self._streak_counts[key] += 1
        else:
            self._streak_counts[key] = max(0, self._streak_counts[key] - 1)
        return self._streak_counts[key]

    def evaluate_frame(
        self,
        *,
        frame: np.ndarray,
        tracked_objects: List[Any],
        raw_detections: List[Any],
        frame_number: int = 0,
    ) -> Dict[str, Any]:
        """
        Evaluate a single processed frame using tracked ByteTrack entities and raw YOLO boxes.

        Returns:
          {
            "alert_level": "GREEN" | "YELLOW" | "RED",
            "findings": [ThreatFinding, ...],
            "primary": ThreatFinding | None,
          }
        """
        h, w = frame.shape[:2] if frame is not None else (480, 640)
        frame_diag = max(100.0, math.hypot(w, h))

        persons: List[Any] = []
        animals: List[Any] = []
        weapon_cues: List[Any] = []

        # Partition tracked objects into humans vs animals
        for obj in tracked_objects:
            sp = str(getattr(obj, "species", "")).strip().lower()
            if sp == "person":
                persons.append(obj)
            elif is_animal_label(sp):
                animals.append(obj)

        # Secondary weapon/object cues from raw detections (never standalone proof)
        for det in raw_detections:
            sp = str(getattr(det, "species", "")).strip().lower()
            if sp in WEAPON_CUE_OBJECTS:
                weapon_cues.append(det)

        # Record single-track baselines
        for a in animals:
            tid = int(a.tracking_id)
            box = tuple(float(v) for v in a.bbox)
            cx, cy = _box_center(box)  # type: ignore[arg-type]
            self._animal_hist[tid].append({
                "frame": frame_number,
                "center": (cx, cy),
                "bbox": box,
                "ar": _box_aspect(box),  # type: ignore[arg-type]
                "diag": _box_diag(box),  # type: ignore[arg-type]
                "speed": float(getattr(a, "speed", 0.0) or 0.0),
            })

        for p in persons:
            tid = int(p.tracking_id)
            box = tuple(float(v) for v in p.bbox)
            cx, cy = _box_center(box)  # type: ignore[arg-type]
            self._person_hist[tid].append({
                "frame": frame_number,
                "center": (cx, cy),
                "bbox": box,
                "ar": _box_aspect(box),  # type: ignore[arg-type]
                "diag": _box_diag(box),  # type: ignore[arg-type]
                "speed": float(getattr(p, "speed", 0.0) or 0.0),
            })

        pose_vectors = (
            self._pose.detect_arm_extension_vectors(
                frame, [(int(p.tracking_id), tuple(float(v) for v in p.bbox)) for p in persons]  # type: ignore[misc]
            )
            if (persons and animals)
            else {}
        )

        findings: List[ThreatFinding] = []

        # ------------------------------------------------------------------
        # 1 & 2. Human-Animal Pairwise Interaction Rules (Rules 1-5, 8)
        # ------------------------------------------------------------------
        for a in animals:
            atid = int(a.tracking_id)
            abox = tuple(float(v) for v in a.bbox)
            acx, acy = _box_center(abox)  # type: ignore[arg-type]
            adiag = _box_diag(abox)  # type: ignore[arg-type]
            ahist = self._animal_hist[atid]
            a_disp = (
                math.hypot(acx - ahist[0]["center"][0], acy - ahist[0]["center"][1]) / max(1, len(ahist) - 1)
                if len(ahist) >= 2
                else 0.0
            )
            a_fleeing_fast = float(getattr(a, "speed", 0.0) or 0.0) > 2.6 or a_disp > (0.015 * frame_diag)

            nearby_persons: List[int] = []
            closing_persons: List[int] = []

            for p in persons:
                ptid = int(p.tracking_id)
                pbox = tuple(float(v) for v in p.bbox)
                pcx, pcy = _box_center(pbox)  # type: ignore[arg-type]
                pdiag = _box_diag(pbox)  # type: ignore[arg-type]
                phist = self._person_hist[ptid]
                dist = math.hypot(pcx - acx, pcy - acy)
                norm_dist = dist / max(adiag, pdiag, 40.0)
                iou = _box_iou(pbox, abox)  # type: ignore[arg-type]

                pair_q = self._pair_hist[(ptid, atid)]
                pair_q.append({"frame": frame_number, "dist": dist, "iou": iou, "norm_dist": norm_dist})

                closing_delta = 0.0
                if len(pair_q) >= 3:
                    closing_delta = pair_q[0]["dist"] - dist

                p_disp = (
                    math.hypot(pcx - phist[0]["center"][0], pcy - phist[0]["center"][1]) / max(1, len(phist) - 1)
                    if len(phist) >= 2
                    else 0.0
                )
                p_moving = float(getattr(p, "speed", 0.0) or 0.0) > 0.8 or p_disp > (0.008 * frame_diag)

                # Vector alignment from person toward animal
                ux, uy = (acx - pcx) / max(1.0, dist), (acy - pcy) / max(1.0, dist)

                if norm_dist <= 2.3:
                    nearby_persons.append(ptid)
                if norm_dist <= 2.8 and closing_delta > 0.03 * frame_diag and p_moving:
                    closing_persons.append(ptid)

                # Check secondary weapon cue overlapping this person's box
                person_has_cue = False
                cue_name = ""
                for wc in weapon_cues:
                    wbox = tuple(float(v) for v in wc.bbox)
                    wcx, wcy = _box_center(wbox)  # type: ignore[arg-type]
                    expanded_pbox = (pbox[0] - 0.25 * pdiag, pbox[1] - 0.25 * pdiag, pbox[2] + 0.25 * pdiag, pbox[3] + 0.25 * pdiag)
                    if expanded_pbox[0] <= wcx <= expanded_pbox[2] and expanded_pbox[1] <= wcy <= expanded_pbox[3]:
                        person_has_cue = True
                        cue_name = str(wc.species)
                        break

                # Pose aiming alignment check
                pose_aiming = False
                if ptid in pose_vectors:
                    vx, vy = pose_vectors[ptid]["dir"]
                    dot = vx * ux + vy * uy
                    if dot >= 0.78 and norm_dist <= 3.5:
                        pose_aiming = True

                # Rule 3 & 4: Physical Contact / Attack / Striking Harm
                harm_raw = iou >= 0.05 or (norm_dist < 0.75 and p_moving)
                harm_frames = self._bump_streak("suspected_animal_attack", f"p{ptid}_a{atid}", harm_raw)
                if harm_frames >= 2:
                    ar_drop = len(ahist) >= 3 and (ahist[-1]["ar"] < 0.65 * max(0.2, ahist[0]["ar"]))
                    ttype = "physical_harm_interaction" if (ar_drop or iou >= 0.12) else "suspected_animal_attack"
                    conf = min(0.96, 0.68 + 0.05 * min(5, harm_frames) + min(0.15, iou))
                    is_crit = harm_frames >= 3 and conf >= 0.72
                    findings.append(
                        ThreatFinding(
                            alert_level="RED" if is_crit else "YELLOW",
                            threat_type=ttype,
                            animal_species=a.species,
                            confidence_score=round(conf, 4),
                            description=(
                                f"Close human-animal physical contact/overlap detected across {harm_frames} frames "
                                f"(Person #{ptid} interacting aggressively with {a.species} #{atid}; behavioral indicator requiring verification)."
                            ),
                            person_track_ids=[ptid],
                            animal_track_ids=[atid],
                            confirmed_frames=harm_frames,
                            is_critical=is_crit,
                        )
                    )

                # Rule 2: Suspected Weapon Pointing / Aiming Posture
                # Guard: never confirm firearm shooting solely from a held object without sustained aiming posture toward animal
                aim_raw = (pose_aiming and person_has_cue and norm_dist <= 3.8) or (
                    person_has_cue and cue_name in {"weapon", "gun", "rifle", "pistol", "firearm", "bow", "spear"} and norm_dist <= 3.5
                ) or (pose_aiming and norm_dist <= 2.6 and p_moving)
                aim_frames = self._bump_streak("suspected_weapon_aiming", f"p{ptid}_a{atid}", aim_raw)
                if aim_frames >= 3:
                    conf = min(0.93, 0.62 + 0.06 * min(5, aim_frames) + (0.10 if person_has_cue else 0.0))
                    is_crit = aim_frames >= 4 and conf >= 0.74
                    cue_txt = f" with secondary object cue '{cue_name}'" if person_has_cue else " (extended-arm aiming posture)"
                    findings.append(
                        ThreatFinding(
                            alert_level="RED" if is_crit else "YELLOW",
                            threat_type="suspected_weapon_aiming",
                            animal_species=a.species,
                            confidence_score=round(conf, 4),
                            description=(
                                f"Suspected aiming/threatening posture{cue_txt} directed toward {a.species} #{atid} "
                                f"across {aim_frames} frames (behavioral threat indicator, not confirmed firearm discharge)."
                            ),
                            person_track_ids=[ptid],
                            animal_track_ids=[atid],
                            confirmed_frames=aim_frames,
                            is_critical=is_crit,
                        )
                    )

                # Rule 1 & 5: Person Approaching / Chasing / Suspicious Hunting
                chase_raw = norm_dist <= 2.8 and closing_delta > (0.025 * frame_diag) and (p_moving or a_fleeing_fast)
                chase_frames = self._bump_streak("person_approaching_or_chasing", f"p{ptid}_a{atid}", chase_raw)
                if chase_frames >= 2:
                    if chase_frames >= 3 and (a_fleeing_fast or closing_delta > 0.05 * frame_diag):
                        ttype = "person_approaching_or_chasing"
                        conf = min(0.94, 0.68 + 0.05 * min(5, chase_frames))
                        is_crit = chase_frames >= 3 and conf >= 0.74
                    else:
                        ttype = "suspicious_hunting_activity" if person_has_cue or p_moving else "person_approaching_or_chasing"
                        conf = min(0.76, 0.52 + 0.04 * min(5, chase_frames))
                        is_crit = False
                    findings.append(
                        ThreatFinding(
                            alert_level="RED" if is_crit else "YELLOW",
                            threat_type=ttype,
                            animal_species=a.species,
                            confidence_score=round(conf, 4),
                            description=(
                                f"Person #{ptid} consistently closing distance toward {a.species} #{atid} "
                                f"over {chase_frames} frames{' while animal flees' if a_fleeing_fast else ''}."
                            ),
                            person_track_ids=[ptid],
                            animal_track_ids=[atid],
                            confirmed_frames=chase_frames,
                            is_critical=is_crit,
                        )
                    )

            # Rule 8: Multiple People Surrounding or Chasing Same Animal
            crowd_pids = sorted(set(nearby_persons) | set(closing_persons))
            crowd_raw = len(crowd_pids) >= 2
            crowd_frames = self._bump_streak("crowd_surrounding_animal", f"a{atid}", crowd_raw)
            if crowd_frames >= 2:
                conf = min(0.95, 0.66 + 0.06 * min(4, crowd_frames) + 0.04 * min(3, len(crowd_pids)))
                is_crit = crowd_frames >= 3 and conf >= 0.75
                findings.append(
                    ThreatFinding(
                        alert_level="RED" if is_crit else "YELLOW",
                        threat_type="crowd_surrounding_animal",
                        animal_species=a.species,
                        confidence_score=round(conf, 4),
                        description=(
                            f"Multiple humans ({len(crowd_pids)} tracked persons: {crowd_pids}) surrounding/approaching "
                            f"{a.species} #{atid} across {crowd_frames} frames."
                        ),
                        person_track_ids=crowd_pids,
                        animal_track_ids=[atid],
                        confirmed_frames=crowd_frames,
                        is_critical=is_crit,
                    )
                )

            # ------------------------------------------------------------------
            # 3. Single-Animal Distress Rules (Rules 6 & 7)
            # ------------------------------------------------------------------
            # Rule 6: Animal Collapse / Fall / Distress
            fall_raw = False
            if len(ahist) >= 4:
                init_ar = float(ahist[0]["ar"])
                curr_ar = float(ahist[-1]["ar"])
                low_vel = float(ahist[-1]["speed"]) < 0.25 and a_disp < 0.005 * frame_diag
                if init_ar > 0.35 and curr_ar < (0.55 * init_ar) and low_vel:
                    fall_raw = True
            fall_frames = self._bump_streak("animal_distress_or_fall", f"a{atid}", fall_raw)
            if fall_frames >= 2:
                conf = min(0.90, 0.64 + 0.06 * min(4, fall_frames))
                is_crit = fall_frames >= 3 and conf >= 0.74
                findings.append(
                    ThreatFinding(
                        alert_level="RED" if is_crit else "YELLOW",
                        threat_type="animal_distress_or_fall",
                        animal_species=a.species,
                        confidence_score=round(conf, 4),
                        description=(
                            f"{a.species} #{atid} bounding-box posture collapsed abruptly (>45% height-ratio drop) "
                            f"with near-zero velocity over {fall_frames} frames (possible fall/distress)."
                        ),
                        person_track_ids=nearby_persons,
                        animal_track_ids=[atid],
                        confirmed_frames=fall_frames,
                        is_critical=is_crit,
                    )
                )

            # Rule 7: Sudden Animal Fleeing
            flee_raw = False
            if len(ahist) >= 4:
                early_speeds = [float(x["speed"]) for x in list(ahist)[:2]]
                base_speed = max(0.3, sum(early_speeds) / len(early_speeds))
                curr_speed = float(ahist[-1]["speed"])
                if (curr_speed > 3.2 * base_speed and curr_speed > 2.8) or (a_disp > 0.025 * frame_diag and bool(nearby_persons)):
                    flee_raw = True
            flee_frames = self._bump_streak("sudden_animal_fleeing", f"a{atid}", flee_raw)
            if flee_frames >= 2:
                conf = min(0.88, 0.56 + 0.06 * min(4, flee_frames) + (0.12 if nearby_persons else 0.0))
                is_crit = bool(nearby_persons) and flee_frames >= 3 and conf >= 0.74
                findings.append(
                    ThreatFinding(
                        alert_level="RED" if is_crit else "YELLOW",
                        threat_type="sudden_animal_fleeing",
                        animal_species=a.species,
                        confidence_score=round(conf, 4),
                        description=(
                            f"{a.species} #{atid} exhibited a sudden high-velocity flight response over {flee_frames} frames"
                            f"{' with nearby human presence' if nearby_persons else ''}."
                        ),
                        person_track_ids=nearby_persons,
                        animal_track_ids=[atid],
                        confirmed_frames=flee_frames,
                        is_critical=is_crit,
                    )
                )

        if not findings:
            return {"alert_level": "GREEN", "findings": [], "primary": None}

        # Pick highest severity / confidence primary finding
        rank = {"RED": 3, "YELLOW": 2, "GREEN": 1}
        findings.sort(key=lambda f: (rank.get(f.alert_level, 0), f.confidence_score), reverse=True)
        primary = findings[0]
        return {
            "alert_level": primary.alert_level,
            "findings": findings,
            "primary": primary,
        }
