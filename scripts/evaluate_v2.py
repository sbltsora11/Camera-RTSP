"""Score labeled V2 replay events against timeline.md; never sends notifications."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

import numpy as np


KINDS = ("suspected_fall", "suspected_inactivity")


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("Expected a finite nonnegative number")
    return float(value)


def intervals(values, duration):
    result = sorted((number(start), number(end)) for start, end in values)
    previous = 0.
    for start, end in result:
        if end <= start or end > duration or start < previous:
            raise ValueError("Intervals must be positive, nonoverlapping and inside the clip")
        previous = end
    return result


def intersect(a, b):
    return max(0., min(a[1], b[1]) - max(a[0], b[0]))


def runtime_metrics(directory: Path):
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    minutes, worst_latency, worst_telegram, window = [], None, None, None
    previous_time, previous_frames = -1., 0
    first_time, worst_poll_gap = None, 0.
    errors = 0
    telegram_samples = 0
    telegram_tracked, telegram_acked = 0, 0
    with (directory / "status.jsonl").open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            elapsed, v2 = number(row["elapsed_seconds"]), row["status"].get("v2", {})
            frames = number(v2.get("processed_frames", 0))
            if elapsed <= previous_time or frames < previous_frames:
                raise ValueError("Runtime counters or clock went backwards")
            if first_time is None:
                first_time = elapsed
            if previous_time >= 0:
                worst_poll_gap = max(worst_poll_gap, elapsed - previous_time)
            previous_time, previous_frames = elapsed, frames
            errors += bool(v2.get("error") or row["status"].get("model_error"))
            if frames and window is None:
                window = elapsed, frames
            if window is not None and elapsed - window[0] >= 60:
                minutes.append((frames - window[1]) / (elapsed - window[0]))
                window = elapsed, frames
            for key in ("receive_to_result_p95_ms", "telegram_confirmation_p95_ms"):
                if v2.get(key) is not None:
                    value = number(v2[key])
                    if key == "receive_to_result_p95_ms":
                        worst_latency = max(worst_latency or 0., value)
                    else:
                        worst_telegram = max(worst_telegram or 0., value)
            telegram_samples = max(telegram_samples, int(number(v2.get("telegram_confirmation_samples", 0))))
            telegram_tracked = max(telegram_tracked, int(number(v2.get("telegram_confirmations_tracked", 0))))
            telegram_acked = max(telegram_acked, int(number(v2.get("telegram_confirmations_acked", 0))))
    duration = number(summary["elapsed_seconds"])
    logging_complete = first_time is not None and first_time <= 5 and 0 <= duration - previous_time <= 30 and worst_poll_gap <= 5
    return {"duration_seconds": duration, "completed": summary["status"] == "completed", "logging_complete": logging_complete,
            "minute_fps": minutes, "worst_window_p95_ms": worst_latency, "model_error_polls": errors,
            "telegram_worst_window_p95_ms": worst_telegram, "telegram_samples": telegram_samples,
            "telegram_tracked": telegram_tracked, "telegram_acked": telegram_acked,
            "delivery_simulated": summary.get("delivery_simulated", True)}


def evaluate(labels: dict, replay: Path, runtime: Path | None = None):
    summary = json.loads((replay / "summary.json").read_text(encoding="utf-8"))
    reports = {Path(r["video"]).stem: r for r in summary["reports"]}
    if len(reports) != len(summary["reports"]):
        raise ValueError("Replay clip names must be unique")
    expected, predicted = [], []
    monitored, present, valid = 0., 0., 0.
    provenance = labels.get("rule_version") == summary["rule_version"]
    clip_ids, event_ids = set(), set()
    for clip in labels["clips"]:
        name, duration = clip["id"], number(clip["duration_seconds"])
        if not duration or not isinstance(name, str) or not re.fullmatch(r"[\w -]{1,100}", name) or name in clip_ids or name not in reports:
            raise ValueError("Invalid, duplicate or missing replay clip")
        clip_ids.add(name)
        mapping = clip["track_people"]
        if not isinstance(mapping, dict) or any(not isinstance(k, str) or not k or not isinstance(v, str) or not v for k, v in mapping.items()):
            raise ValueError("Track to person mapping must be explicit")
        provenance &= bool(clip.get("source_sha256")) and clip.get("source_sha256") == reports[name].get("video_sha256")
        eligible = intervals(clip["monitoring"], duration)
        observations = []
        people = {row["person_id"] for row in clip["observations"]}
        for person in people:
            if not isinstance(person, str) or not person:
                raise ValueError("Person IDs are required")
            for interval in intervals([(r["start"], r["end"]) for r in clip["observations"] if r["person_id"] == person], duration):
                if sum(intersect(interval, x) for x in eligible) < interval[1] - interval[0] - 1e-6:
                    raise ValueError("Person observations must lie inside monitoring intervals")
                observations.append((person, interval))
                present += interval[1] - interval[0]
        local_events = []
        for event in clip["events"]:
            if (not isinstance(event["id"], str) or not event["id"] or event["id"] in event_ids
                    or event["kind"] not in KINDS or not isinstance(event["person_id"], str) or not event["person_id"]):
                raise ValueError("Invalid event identity or kind")
            event_ids.add(event["id"])
            start, end = number(event["start"]), number(event["end"])
            due = start if event["kind"] == KINDS[0] else start + 30
            if end < due or end > duration or not any(a <= start and end <= b for a, b in eligible):
                raise ValueError("Event episode must be observable within the clip and monitoring interval")
            local_events.append(event | {"clip": name, "due": due})
        for event in local_events:
            if event["kind"] == KINDS[1]:
                parent = next((e for e in local_events if e["id"] == event.get("fall_event_id")), None)
                if parent is None or parent["kind"] != KINDS[0] or parent["person_id"] != event["person_id"] or parent["start"] > event["start"]:
                    raise ValueError("Inactivity must reference a fall of the same person in this clip")
                observed = sum(intersect((event["start"], event["due"]), interval) for person, interval in observations if person == event["person_id"])
                if observed < 30 - 1e-6:
                    raise ValueError("Inactivity needs 30 seconds of labeled continuous person observation")
        for i, event in enumerate(local_events):
            for other in local_events[i + 1:]:
                if event["kind"] == other["kind"] and event["person_id"] == other["person_id"] and intersect((event["start"], event["end"]), (other["start"], other["end"])):
                    raise ValueError("Same-kind event episodes must not overlap")
        expected.extend(local_events)
        rows = [json.loads(line) for line in (replay / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        times = [number(row["sample_time"]) for row in rows]
        if not times or times[-1] > duration or duration - times[-1] > 1 or any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError("Replay timestamps must increase within the labeled duration")
        for i, row in enumerate(rows):
            at = times[i]
            until = min(duration, times[i + 1] if i + 1 < len(times) else at + .2, at + 1)
            monitored += sum(intersect((at, until), interval) for interval in eligible)
            valid_people = {mapping.get(t["track_ref"]) for t in row["tracks"] if t.get("quality") == "VALID" and t["state"] != "UNKNOWN"}
            valid += sum(intersect((at, until), interval) for person, interval in observations if person in valid_people)
            for track in row["tracks"]:
                for kind in track["events"]:
                    if kind not in KINDS or not any(a <= at < b for a, b in eligible):
                        raise ValueError("Alert kind or monitoring eligibility is invalid")
                    predicted.append({"clip": name, "person_id": mapping.get(track["track_ref"]), "kind": kind, "time": at})
    if clip_ids != set(reports):
        raise ValueError("Every replay clip must be labeled; do not silently exclude failed clips")
    matched, used, early, duplicates = {}, set(), [], []
    for kind in KINDS:
        for event in sorted((e for e in expected if e["kind"] == kind), key=lambda e: e["due"]):
            candidates = [i for i, p in enumerate(predicted) if p["clip"] == event["clip"] and p["person_id"] == event["person_id"]
                          and p["kind"] == kind and event["start"] <= p["time"] < event["end"]]
            early.extend(i for i in candidates if kind == KINDS[1] and predicted[i]["time"] < event["due"])
            duplicates.extend(sorted(candidates, key=lambda i: predicted[i]["time"])[1:])
            allowed = [i for i in candidates if i not in used and event["due"] <= predicted[i]["time"] <= event["due"] + 5]
            if allowed:
                index = min(allowed, key=lambda i: predicted[i]["time"])
                matched[event["id"]] = predicted[index]["time"] - event["due"]
                used.add(index)
    result, checks = {}, {}

    def check(name, passed, enough=True):
        checks[name] = "PASS" if enough and passed else "FAIL" if enough else "NEEDS_WORK"

    for kind, threshold in zip(KINDS, (.95, .75)):
        events = [e for e in expected if e["kind"] == kind]
        delays = [matched[e["id"]] for e in events if e["id"] in matched]
        recall = len(delays) / len(events) if events else None
        p95 = float(np.percentile(delays, 95)) if delays else None
        result[kind] = {"expected": len(events), "matched": len(delays), "recall": recall, "delay_p95_seconds": p95,
                        "missed_ids": [e["id"] for e in events if e["id"] not in matched]}
        check(kind + "_recall", recall is not None and recall >= threshold, bool(events) and (len(events) >= 20 or recall < threshold))
        check(kind + "_delay", p95 is not None and p95 <= (3 if kind == KINDS[0] else 5), bool(delays))
    false_alarms = len(predicted) - len(used)
    rate = false_alarms * 86400 / monitored if monitored else None
    unknown = 1 - min(valid / present, 1) if present else None
    check("false_alarms", rate is not None and rate <= 1, monitored >= 72 * 3600)
    check("duplicates", not duplicates, bool(expected))
    check("inactivity_not_early", not early, result[KINDS[1]]["expected"] >= 20 or bool(early))
    check("unknown_fraction", unknown is not None and unknown <= .1, bool(present))
    check("independent_locked_test", True, labels.get("split") == "test" and labels.get("independent") is True and labels.get("labels_locked") is True and provenance)
    runtime_result = runtime_metrics(runtime) if runtime else None
    check("runtime_log_integrity", runtime_result is not None and runtime_result["logging_complete"], runtime_result is not None)
    check("fps", runtime_result is not None and min(runtime_result["minute_fps"], default=0) >= 5,
          runtime_result is not None and bool(runtime_result["minute_fps"]))
    check("processing_delay", runtime_result is not None and runtime_result["worst_window_p95_ms"] is not None and runtime_result["worst_window_p95_ms"] <= 200,
          runtime_result is not None and runtime_result["worst_window_p95_ms"] is not None)
    check("telegram", runtime_result is not None and runtime_result["telegram_worst_window_p95_ms"] is not None and runtime_result["telegram_worst_window_p95_ms"] <= 5000
          and runtime_result["telegram_acked"] == runtime_result["telegram_tracked"] and runtime_result["telegram_samples"] >= 20,
          runtime_result is not None and not runtime_result["delivery_simulated"] and runtime_result["telegram_tracked"] >= 20)
    check("72_hours", runtime_result is not None and runtime_result["completed"] and runtime_result["logging_complete"] and runtime_result["model_error_polls"] == 0,
          runtime_result is not None and runtime_result["duration_seconds"] >= 72 * 3600)
    overall = "FAIL" if "FAIL" in checks.values() else "NEEDS_WORK" if "NEEDS_WORK" in checks.values() else "PASS"
    return {"status": overall, "rule_version": summary["rule_version"], "model_sha256": summary.get("model_sha256"), "dataset_split": labels.get("split"),
            "labels_locked": labels.get("labels_locked", False), "checks": checks, "events": result,
            "false_alarms": false_alarms, "false_alarms_per_day": rate, "monitoring_seconds": monitored,
            "duplicate_alerts": len(duplicates), "early_inactivity_alerts": len(early), "unknown_fraction": unknown,
            "person_seconds": present, "runtime": runtime_result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = evaluate(json.loads(args.labels.read_text(encoding="utf-8")), args.replay, args.runtime)
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(report, target, ensure_ascii=False, indent=2)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        parser.exit(1, "Invalid labels, replay/runtime data or output path; existing files are kept.\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
