from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Presence:
    confirm_frames: int = 3
    absence_seconds: float = 10
    active: bool = False
    confirmations: int = 0
    absent_since: float | None = None
    last_sequence: int = -1

    def reset(self) -> None:
        self.active = False
        self.confirmations = 0
        self.absent_since = None
        self.last_sequence = -1

    def observe(self, sequence: int, has_person: bool, now_mono: float) -> str | None:
        if sequence <= self.last_sequence:
            return None
        self.last_sequence = sequence
        if has_person:
            self.absent_since = None
            if self.active:
                return None
            self.confirmations += 1
            if self.confirmations >= self.confirm_frames:
                self.active = True
                self.confirmations = 0
                return "started"
        else:
            self.confirmations = 0
            if self.active:
                if self.absent_since is None:
                    self.absent_since = now_mono
                elif now_mono - self.absent_since >= self.absence_seconds:
                    self.active = False
                    self.absent_since = None
                    return "ended"
        return None

    def gap(self) -> None:
        self.confirmations = 0
        self.absent_since = None
