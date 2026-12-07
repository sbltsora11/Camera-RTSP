from __future__ import annotations

import sqlite3
import threading
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class Store:
    def __init__(self, path: Path):
        existing = path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.lock:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version > 2:
                raise RuntimeError("Phiên bản dữ liệu mới hơn ứng dụng")
            if version < 1:
                if existing and path.stat().st_size > 0:
                    backup = sqlite3.connect(path.with_suffix(".pre-migration.sqlite3"))
                    try:
                        self.db.backup(backup)
                    finally:
                        backup.close()
                migration = Path(__file__).with_name("migrations") / "001_initial.sql"
                self.db.executescript(migration.read_text(encoding="utf-8"))
                self.db.execute("PRAGMA user_version=1")
            if version < 2:
                if existing:
                    backup = sqlite3.connect(path.with_suffix(".pre-v2.sqlite3"))
                    try:
                        self.db.backup(backup)
                    finally:
                        backup.close()
                migration = Path(__file__).with_name("migrations") / "002_v2.sql"
                self.db.executescript(migration.read_text(encoding="utf-8"))

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def recover_clips(self):
        with self.lock:
            self.db.execute("UPDATE events SET clip_status='failed' WHERE clip_status='pending'")

    def state(self, key: str, default: str = "") -> str:
        with self.lock:
            row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
            return row[0] if row else default

    def set_state(self, key: str, value: str) -> None:
        with self.lock:
            self.db.execute("INSERT INTO state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def bind_sessions_to_password(self, password_hash: str) -> None:
        fingerprint = hashlib.sha256(password_hash.encode()).hexdigest()
        with self.lock:
            previous = self.state("password_fingerprint")
            if previous != fingerprint:
                self.db.execute("BEGIN IMMEDIATE")
                try:
                    self.db.execute("DELETE FROM sessions")
                    self.db.execute("DELETE FROM state WHERE key='web_password_hash'")
                    self.db.execute("INSERT INTO state(key,value) VALUES('password_fingerprint',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (fingerprint,))
                    self.db.execute("COMMIT")
                except Exception:
                    self.db.execute("ROLLBACK")
                    raise

    def change_web_password(self, encoded: str) -> None:
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.set_state("web_password_hash", encoded)
                self.db.execute("DELETE FROM sessions")
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def create_event(self, event_id: str, camera_id: str, captured_at: str, photo_path: str | None = None, kind: str = "person_present", *,
                     track_ref: str | None = None, rule_version: str | None = None, model_version: str | None = None,
                     clip_pending: bool = False, notify: bool = True) -> None:
        if kind not in {"person_present", "camera_offline", "suspected_fall", "suspected_inactivity"}:
            raise ValueError("Unknown event kind")
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                count = self.db.execute("SELECT count(*) FROM events WHERE send_status IN ('pending','sending')").fetchone()[0]
                pending = self.db.execute("SELECT id FROM events WHERE send_status='pending' ORDER BY created_at LIMIT ?", (max(0, count - 99),)).fetchall()
                for row in pending:
                    self.db.execute("UPDATE events SET send_status='expired',last_error='Hàng đợi đầy' WHERE id=?", (row[0],))
                now = datetime.now(timezone.utc).isoformat()
                self.db.execute("INSERT INTO events(id,camera_id,kind,captured_at,photo_path,send_status,next_attempt_at,created_at) VALUES(?,?,?,?,?,?,?,?)", (event_id, camera_id, kind, captured_at, photo_path, "pending" if notify else "demo", now, now))
                self.db.execute("UPDATE events SET track_ref=?,rule_version=?,model_version=?,clip_status=? WHERE id=?",
                                (track_ref, rule_version, model_version, "pending" if clip_pending else "none", event_id))
                if kind in {"camera_offline", "person_present"}:
                    self.set_state("camera_offline" if kind == "camera_offline" else "presence_active", "1")
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def finish_presence(self) -> None:
        self.set_state("presence_active", "0")

    def set_monitoring(self, enabled: bool) -> None:
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute("INSERT INTO state(key,value) VALUES('manual_enabled',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("1" if enabled else "0",))
                if not enabled:
                    self.db.execute("UPDATE events SET send_status='cancelled',last_error='Đã tạm dừng cảnh báo' WHERE send_status='pending' AND kind!='camera_offline'")
                    self.db.execute("INSERT INTO state(key,value) VALUES('presence_active','0') ON CONFLICT(key) DO UPDATE SET value='0'")
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def list_events(self, limit: int, offset: int, start: str | None, end: str | None, status: str | None, kind: str | None = None) -> dict[str, Any]:
        clauses, args = [], []
        if start:
            clauses.append("captured_at>=?"); args.append(start)
        if end:
            clauses.append("captured_at<?"); args.append(end)
        if status:
            clauses.append("send_status=?"); args.append(status)
        if kind:
            clauses.append("kind=?"); args.append(kind)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.lock:
            count = self.db.execute("SELECT count(*) FROM events" + where, args).fetchone()[0]
            rows = self.db.execute("SELECT id,camera_id,kind,captured_at,photo_path,send_status,attempts,last_error,track_ref,rule_version,model_version,clip_status,clip_partial,feedback,feedback_at FROM events" + where + " ORDER BY captured_at DESC LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        return {"total": count, "items": [dict(r) | {"has_photo": bool(r["photo_path"])} for r in rows]}

    def event(self, event_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        return dict(row) if row else None

    def next_outbox(self) -> dict[str, Any] | None:
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                now = datetime.now(timezone.utc).isoformat()
                self._expire_pending_locked()
                row = self.db.execute("SELECT * FROM events WHERE send_status='pending' AND next_attempt_at<=? AND (? OR kind='camera_offline') ORDER BY created_at LIMIT 1", (now, self.state("manual_enabled", "1") == "1")).fetchone()
                if row:
                    self.db.execute("UPDATE events SET send_status='sending',attempts=attempts+1 WHERE id=?", (row["id"],))
                self.db.execute("COMMIT")
                return dict(row) if row else None
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def mark_send(self, event_id: str, status: str, error: str | None = None, delay: float = 0) -> None:
        next_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat()
        with self.lock:
            self.db.execute("UPDATE events SET send_status=?,last_error=?,next_attempt_at=? WHERE id=?", (status, error, next_at, event_id))

    def recover(self) -> None:
        with self.lock:
            paused = self.state("manual_enabled", "1") == "0"
            self.db.execute("UPDATE events SET send_status='pending',last_error=NULL WHERE send_status='sending'")
            if paused:
                self.db.execute("UPDATE events SET send_status='cancelled',last_error='Đã tạm dừng cảnh báo' WHERE send_status='pending' AND kind!='camera_offline'")

    def _expire_pending_locked(self) -> None:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
        self.db.execute("UPDATE events SET send_status='expired',last_error='Quá 15 phút' WHERE send_status IN ('pending','sending') AND created_at<?", (cutoff,))

    def expire_pending(self) -> None:
        with self.lock:
            self._expire_pending_locked()

    def cancel_kind(self, kind: str):
        with self.lock:
            self.db.execute("UPDATE events SET send_status='cancelled' WHERE kind=? AND send_status='pending'", (kind,))

    def set_clip(self, event_id: str, status: str, path: str | None = None, partial: bool = False):
        if status not in {"ready", "failed", "expired", "deleted"} or (status == "ready" and (not path or not Path(path).is_file())):
            raise ValueError("Invalid clip result")
        with self.lock:
            self.db.execute("UPDATE events SET clip_status=?,clip_path=?,clip_partial=? WHERE id=?", (status, path, int(partial), event_id))

    def delete_clip(self, event_id: str, root: Path) -> str | None:
        with self.lock:
            item = self.event(event_id)
            if item is None:
                return None
            status = item["clip_status"]
            if status != "ready":
                return status
            if not item["clip_path"]:
                return "unavailable"
            path = Path(item["clip_path"])
            if path.parent.resolve() != root.resolve() or path.is_symlink():
                return "unavailable"
            path.unlink(missing_ok=True)
            self.set_clip(event_id, "deleted")
            return "deleted"

    def delete_event(self, event_id: str, data_dir: Path) -> str | None:
        with self.lock:
            item = self.event(event_id)
            if item is None:
                return None
            if item["send_status"] == "sending":
                return "sending"
            if item["clip_status"] == "pending":
                return "pending"

            self.delete_clip(event_id, data_dir / "clips")
            if item["photo_path"]:
                photo = Path(item["photo_path"])
                if not photo.is_symlink() and photo.resolve().is_relative_to((data_dir / "snapshots").resolve()):
                    photo.unlink(missing_ok=True)
            self.db.execute("DELETE FROM events WHERE id=?", (event_id,))
            return "deleted"

    def feedback(self, event_id: str, verdict: str) -> bool:
        if verdict not in {"correct", "false_alarm"}:
            raise ValueError("Invalid feedback")
        with self.lock:
            result = self.db.execute("UPDATE events SET feedback=?,feedback_at=? WHERE id=? AND kind IN ('suspected_fall','suspected_inactivity','person_present')",
                                     (verdict, datetime.now(timezone.utc).isoformat(), event_id))
            return result.rowcount == 1

    def prune_clips(self, root: Path, quota_bytes: int = 512 * 1024**2):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        with self.lock:
            rows = self.db.execute("SELECT id,clip_path,captured_at,send_status FROM events WHERE clip_path IS NOT NULL ORDER BY captured_at").fetchall()
            total = sum(Path(r["clip_path"]).stat().st_size for r in rows if Path(r["clip_path"]).is_file())
            for row in rows:
                path = Path(row["clip_path"])
                if path.resolve().is_relative_to(root.resolve()) and row["send_status"] not in ("pending", "sending") and (not path.is_file() or row["captured_at"] < cutoff or total > quota_bytes):
                    size = path.stat().st_size if path.exists() else 0
                    path.unlink(missing_ok=True)
                    self.set_clip(row["id"], "expired")
                    total -= size
            referenced = {Path(r[0]).resolve() for r in self.db.execute("SELECT clip_path FROM events WHERE clip_path IS NOT NULL")}
            if root.exists():
                for path in root.glob("*"):
                    if path.is_file() and path.resolve() not in referenced and path.stat().st_mtime < datetime.now(timezone.utc).timestamp() - 3600:
                        path.unlink(missing_ok=True)

    def prune(self, photo_days: int, quota_bytes: int, event_days: int, snapshot_root: Path | None = None) -> None:
        now = datetime.now(timezone.utc)
        photo_cutoff = (now - timedelta(days=photo_days)).isoformat()
        event_cutoff = (now - timedelta(days=event_days)).isoformat()
        with self.lock:
            self._expire_pending_locked()
            all_rows = self.db.execute("SELECT id,photo_path,captured_at,send_status FROM events WHERE photo_path IS NOT NULL ORDER BY captured_at").fetchall()
            rows = [r for r in all_rows if r["send_status"] not in ("pending", "sending")]
            total = sum(Path(r["photo_path"]).stat().st_size for r in all_rows if Path(r["photo_path"]).exists())
            for row in rows:
                path = Path(row["photo_path"])
                size = path.stat().st_size if path.exists() else 0
                if not path.exists() or row["captured_at"] < photo_cutoff or total > quota_bytes:
                    path.unlink(missing_ok=True)
                    self.db.execute("UPDATE events SET photo_path=NULL WHERE id=?", (row["id"],))
                    total -= size
            self.db.execute("DELETE FROM events WHERE captured_at<? AND send_status NOT IN ('pending','sending')", (event_cutoff,))
            if snapshot_root and snapshot_root.exists():
                referenced = {Path(r[0]).resolve() for r in self.db.execute("SELECT photo_path FROM events WHERE photo_path IS NOT NULL")}
                orphan_cutoff = now.timestamp() - 3600
                for path in snapshot_root.rglob("*.jpg"):
                    if path.resolve() not in referenced and path.stat().st_mtime < orphan_cutoff:
                        path.unlink(missing_ok=True)
