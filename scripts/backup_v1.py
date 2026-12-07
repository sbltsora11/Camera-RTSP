"""Stopped-app V1/V2 backup and isolated restore; never overwrite an existing directory."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from camera_guard.config import ConfigStore
from camera_guard.storage.instance_lock import InstanceLock


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def copy_directory(source: Path, destination: Path, ignore=None) -> None:
    for path in source.rglob("*"):
        if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
            raise ValueError("Backup directories must not contain links outside the snapshot")
    shutil.copytree(source, destination, ignore=ignore)


def check_database(path: Path, data: Path, original_data: Path) -> None:
    db = connect(path)
    try:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity_check failed")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (1, 2):
            raise ValueError("Unsupported database schema")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("SQLite foreign_key_check failed")
        for (photo,) in db.execute("SELECT photo_path FROM events WHERE photo_path IS NOT NULL"):
            relative = Path(photo).resolve().relative_to(original_data)
            if not (data / relative).is_file():
                raise ValueError("An event photo is missing from the backup")
        if version == 2:
            for (clip,) in db.execute("SELECT clip_path FROM events WHERE clip_path IS NOT NULL"):
                relative = Path(clip).resolve().relative_to(original_data)
                if not (data / relative).is_file():
                    raise ValueError("An event clip is missing from the backup")
    finally:
        db.close()


def verify(snapshot: Path) -> dict:
    snapshot = snapshot.resolve()
    manifest = json.loads((snapshot / "backup.json").read_text(encoding="utf-8"))
    if manifest["format"] != 1 or not manifest["files"]:
        raise ValueError("Unsupported or empty backup manifest")
    files = {p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file() and p != snapshot / "backup.json"}
    if files != set(manifest["files"]):
        raise ValueError("Backup inventory does not match its manifest")
    for name, expected in manifest["files"].items():
        path = (snapshot / name).resolve()
        if not path.is_relative_to(snapshot) or not path.is_file() or digest(path) != expected:
            raise ValueError("Backup file is missing, unsafe or has a checksum mismatch")
    check_database(snapshot / "data/events.sqlite3", snapshot / "data", Path(manifest["original_data"]))
    return manifest


def backup(root: Path, config: Path, destination: Path) -> None:
    root, config, destination = root.resolve(), config.resolve(), destination.resolve()
    if not config.is_file():
        raise ValueError("The real config file is required")
    _, settings = ConfigStore(config).snapshot()
    data = (root / settings["storage"]["directory"]).resolve()
    if destination.exists() or destination.is_relative_to(root):
        raise ValueError("Backup destination must be new and outside the project directory")
    if destination.is_relative_to(data):
        raise ValueError("Backup destination must be outside the data directory")
    if not (data / "events.sqlite3").is_file():
        raise ValueError("No V1 database to back up")
    for key in ("primary", "fallback"):
        model = (root / settings["model"][key]).resolve()
        if not model.is_relative_to(root / "models") or not model.is_file():
            raise ValueError("V1 model must exist inside models/")
    lock = InstanceLock(data / ".instance.lock")
    lock.acquire()
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".camera-guard-backup-", dir=destination.parent) as temporary:
            staging = Path(temporary) / "snapshot"
            staging.mkdir()
            # The application must remain stopped: the lock protects media/config as well as SQLite.
            copy_directory(data, staging / "data", ignore=shutil.ignore_patterns(".instance.lock", "events.sqlite3", "events.sqlite3-wal", "events.sqlite3-shm"))
            source = connect(data / "events.sqlite3")
            target = sqlite3.connect(staging / "data/events.sqlite3")
            try:
                source.backup(target)
                target.execute("PRAGMA journal_mode=DELETE")
            finally:
                target.close()
                source.close()
            (staging / "config").mkdir()
            shutil.copy2(config, staging / "config/config.yaml")
            shutil.copy2(root / "config/config.example.yaml", staging / "config/config.example.yaml")
            for directory in ("src", "scripts", "deploy", "tests", "models", "docs", "plan"):
                copy_directory(root / directory, staging / directory, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for name in ("pyproject.toml", "README.md", "map.md", "hướng dẫn.md", ".env.example"):
                shutil.copy2(root / name, staging / name)
            (staging / "requirements").mkdir()
            for name in ("requirements.lock", "requirements-dev.lock", "requirements-export.lock", "requirements-pose-export.lock"):
                shutil.copy2(root / "requirements" / name, staging / "requirements" / name)
            manifest = {
                "format": 1,
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "original_data": str(data),
                "original_root": str(root),
                "files": {p.relative_to(staging).as_posix(): digest(p) for p in staging.rglob("*") if p.is_file()},
            }
            (staging / "backup.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            verify(staging)
            staging.rename(destination)
    finally:
        lock.release()


def restore(snapshot: Path, destination: Path) -> None:
    snapshot, destination = snapshot.resolve(), destination.resolve()
    if destination.exists() or destination.is_relative_to(snapshot):
        raise ValueError("Restore destination must be new and outside the backup")
    manifest = verify(snapshot)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".camera-guard-restore-", dir=destination.parent) as temporary:
        staging = Path(temporary) / "restored"
        copy_directory(snapshot, staging)
        db = sqlite3.connect(staging / "data/events.sqlite3")
        try:
            with db:
                for event_id, photo in db.execute("SELECT id,photo_path FROM events WHERE photo_path IS NOT NULL").fetchall():
                    relative = Path(photo).resolve().relative_to(Path(manifest["original_data"]))
                    db.execute("UPDATE events SET photo_path=? WHERE id=?", (str(destination / "data" / relative), event_id))
                if db.execute("PRAGMA user_version").fetchone()[0] == 2:
                    for event_id, clip in db.execute("SELECT id,clip_path FROM events WHERE clip_path IS NOT NULL").fetchall():
                        relative = Path(clip).resolve().relative_to(Path(manifest["original_data"]))
                        db.execute("UPDATE events SET clip_path=? WHERE id=?", (str(destination / "data" / relative), event_id))
        finally:
            db.close()
        config = staging / "config/config.yaml"
        settings = yaml.safe_load(config.read_text(encoding="utf-8"))
        settings["storage"]["directory"] = str(destination / "data")
        for key in ("primary", "fallback"):
            relative = (Path(manifest["original_root"]) / settings["model"][key]).resolve().relative_to(Path(manifest["original_root"]))
            settings["model"][key] = str(destination / relative)
        if "pose" in settings["model"]:
            relative = (Path(manifest["original_root"]) / settings["model"]["pose"]).resolve().relative_to(Path(manifest["original_root"]))
            settings["model"]["pose"] = str(destination / relative)
        config.write_text(yaml.safe_dump(settings, allow_unicode=True, sort_keys=False), encoding="utf-8")
        check_database(staging / "data/events.sqlite3", staging / "data", destination / "data")
        # backup.json describes the immutable snapshot, not this rebased working copy.
        (staging / "backup.json").rename(staging / "restored-from.json")
        staging.rename(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("backup")
    create.add_argument("destination", type=Path)
    create.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    check = commands.add_parser("verify")
    check.add_argument("snapshot", type=Path)
    recover = commands.add_parser("restore")
    recover.add_argument("snapshot", type=Path)
    recover.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "backup":
            backup(Path.cwd(), args.config, args.destination)
        elif args.command == "verify":
            verify(args.snapshot)
        else:
            restore(args.snapshot, args.destination)
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
        # Error messages never include configuration contents or credentials.
        parser.exit(1, f"FAILED: {type(exc).__name__}. Check stopped app, paths, files and backup integrity.\n")
    print("OK: " + args.command)


if __name__ == "__main__":
    main()
