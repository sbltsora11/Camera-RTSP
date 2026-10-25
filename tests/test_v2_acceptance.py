import json
import subprocess
import sys
import pytest

from scripts.evaluate_v2 import evaluate, runtime_metrics


def dataset(tmp_path, falls=20, inactivity=15):
    replay = tmp_path / "replay"
    replay.mkdir()
    clip = {"id": "example", "duration_seconds": 1200, "source_sha256": "0" * 64,
            "track_people": {"track": "person"}, "monitoring": [[0, 1200]],
            "observations": [{"person_id": "person", "start": 0, "end": 1200}], "events": []}
    alerts = {}
    for i in range(20):
        start = 2 + i * 60
        clip["events"].append({"id": f"fall-{i}", "kind": "suspected_fall", "person_id": "person", "start": start, "end": start + 50})
        clip["events"].append({"id": f"still-{i}", "kind": "suspected_inactivity", "person_id": "person",
                               "start": start + 1, "end": start + 50, "fall_event_id": f"fall-{i}"})
        if i < falls:
            alerts[start + 1] = ["suspected_fall"]
        if i < inactivity:
            alerts[start + 32] = ["suspected_inactivity"]
    rows = [{"sample_time": t, "tracks": [{"track_ref": "track", "state": "NORMAL", "quality": "VALID", "events": alerts.get(t, [])}]} for t in range(1201)]
    (replay / "example.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    (replay / "summary.json").write_text(json.dumps({"rule_version": "example-version", "reports": [{"video": "example.mp4", "video_sha256": "0" * 64}]}))
    return {"rule_version": "example-version", "split": "test", "independent": True, "labels_locked": True, "clips": [clip]}, replay, rows


def save_rows(replay, rows):
    (replay / "example.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_acceptance_uses_75_percent_inactivity_and_does_not_fake_full_pass(tmp_path):
    labels, replay, _ = dataset(tmp_path)
    report = evaluate(labels, replay)
    assert report["events"]["suspected_inactivity"]["matched"] == 15
    assert report["checks"]["suspected_inactivity_recall"] == "PASS"
    assert report["checks"]["suspected_fall_recall"] == "PASS"
    assert report["status"] == "NEEDS_WORK"
    assert report["checks"]["false_alarms"] == report["checks"]["telegram"] == "NEEDS_WORK"


def test_missing_fall_and_following_inactivity_stay_in_denominators(tmp_path):
    labels, replay, _ = dataset(tmp_path, falls=14, inactivity=14)
    report = evaluate(labels, replay)
    assert report["events"]["suspected_inactivity"]["matched"] == 14
    assert report["checks"]["suspected_inactivity_recall"] == "FAIL"
    assert report["events"]["suspected_inactivity"]["expected"] == 20
    assert report["false_alarms"] == 0


def test_a_correct_inactivity_alert_is_scored_even_without_a_separate_fall_notification(tmp_path):
    labels, replay, _ = dataset(tmp_path, falls=14, inactivity=20)
    report = evaluate(labels, replay)
    assert report["events"]["suspected_inactivity"]["matched"] == 20
    assert report["checks"]["suspected_fall_recall"] == "FAIL"


def test_wrong_person_cannot_match_an_event(tmp_path):
    labels, replay, _ = dataset(tmp_path)
    labels["clips"][0]["track_people"]["track"] = "other-person"
    report = evaluate(labels, replay)
    assert report["events"]["suspected_fall"]["matched"] == 0
    assert report["events"]["suspected_inactivity"]["matched"] == 0
    assert report["unknown_fraction"] == 1


def test_duplicate_and_early_inactivity_alerts_fail(tmp_path):
    labels, replay, rows = dataset(tmp_path)
    rows[4]["tracks"][0]["events"] = ["suspected_fall"]
    rows[32]["tracks"][0]["events"] = ["suspected_inactivity"]
    save_rows(replay, rows)
    report = evaluate(labels, replay)
    assert report["duplicate_alerts"] == 2
    assert report["early_inactivity_alerts"] == 1
    assert report["checks"]["duplicates"] == report["checks"]["inactivity_not_early"] == "FAIL"


def test_unknown_is_counted_on_labeled_person_time(tmp_path):
    labels, replay, rows = dataset(tmp_path)
    for row in rows[100:400]:
        row["tracks"][0]["state"] = "UNKNOWN"
    save_rows(replay, rows)
    report = evaluate(labels, replay)
    assert report["unknown_fraction"] == pytest.approx(.25)
    assert report["checks"]["unknown_fraction"] == "FAIL"


@pytest.mark.parametrize("change", ["development", "hash", "unlocked"])
def test_development_unlocked_or_wrong_source_cannot_pass_acceptance(tmp_path, change):
    labels, replay, _ = dataset(tmp_path)
    if change == "development":
        labels["split"] = "development"
    elif change == "hash":
        labels["clips"][0]["source_sha256"] = "1" * 64
    else:
        labels["labels_locked"] = False
    assert evaluate(labels, replay)["checks"]["independent_locked_test"] == "NEEDS_WORK"


@pytest.mark.parametrize("change", ["nan", "overlap", "missing_parent", "missing_observation", "truncated"])
def test_invalid_or_incomplete_label_boundaries_are_rejected(tmp_path, change):
    labels, replay, rows = dataset(tmp_path)
    clip = labels["clips"][0]
    if change == "nan":
        clip["events"][0]["start"] = float("nan")
    elif change == "overlap":
        clip["monitoring"].append([0, 100])
    elif change == "missing_parent":
        clip["events"][1]["fall_event_id"] = "not-an-event"
    elif change == "missing_observation":
        clip["observations"] = []
    else:
        save_rows(replay, rows[:100])
    with pytest.raises(ValueError):
        evaluate(labels, replay)


def test_runtime_measures_minute_fps_and_never_accepts_simulated_telegram(tmp_path):
    labels, replay, _ = dataset(tmp_path)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "summary.json").write_text(json.dumps({"elapsed_seconds": 121, "status": "completed", "delivery_simulated": True}))
    rows = [{"elapsed_seconds": t, "status": {"v2": {"processed_frames": 1 + 6 * t, "receive_to_result_p95_ms": 50,
                                                     "telegram_confirmations_tracked": 20, "telegram_confirmations_acked": 20,
                                                     "telegram_confirmation_samples": 20, "telegram_confirmation_p95_ms": 100}}} for t in range(121)]
    (runtime / "status.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert runtime_metrics(runtime)["minute_fps"] == [6, 6]
    report = evaluate(labels, replay, runtime)
    assert report["checks"]["fps"] == report["checks"]["processing_delay"] == "PASS"
    assert report["checks"]["telegram"] == report["checks"]["72_hours"] == "NEEDS_WORK"
    (runtime / "summary.json").write_text(json.dumps({"elapsed_seconds": 121, "status": "completed", "delivery_simulated": False}))
    assert evaluate(labels, replay, runtime)["checks"]["telegram"] == "PASS"
    for row in rows:
        row["status"]["v2"]["telegram_confirmations_acked"] = 19
    (runtime / "status.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert evaluate(labels, replay, runtime)["checks"]["telegram"] == "FAIL"
    # A 72-hour summary with only two minutes of actual log cannot pass the soak gate.
    (runtime / "summary.json").write_text(json.dumps({"elapsed_seconds": 259200, "status": "completed", "delivery_simulated": False}))
    report = evaluate(labels, replay, runtime)
    assert report["checks"]["runtime_log_integrity"] == report["checks"]["72_hours"] == "FAIL"


def test_cli_reports_incomplete_acceptance_and_refuses_to_overwrite(tmp_path):
    labels, replay, _ = dataset(tmp_path)
    manifest = tmp_path / "labels.json"
    manifest.write_text(json.dumps(labels))
    output = tmp_path / "acceptance.json"
    command = [sys.executable, "-m", "scripts.evaluate_v2", str(manifest), "--replay", str(replay), "--output", str(output)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert result.returncode == 2 and json.loads(output.read_text())["status"] == "NEEDS_WORK"
    saved = output.read_bytes()
    assert subprocess.run(command, capture_output=True, timeout=15).returncode == 1
    assert output.read_bytes() == saved
