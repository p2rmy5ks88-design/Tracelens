# SPDX-License-Identifier: GPL-3.0-or-later
"""Core data model: findings, evidence items and examination results."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any


class Status(str, Enum):
    CONSISTENT = "CONSISTENT"
    NOTE = "NOTE"
    SUSPICIOUS = "SUSPICIOUS"
    MANIPULATION_INDICATED = "MANIPULATION_INDICATED"
    NO_DATA = "NO_DATA"

    @property
    def severity(self) -> int:
        return {"CONSISTENT": 0, "NO_DATA": 0, "NOTE": 1, "SUSPICIOUS": 2,
                "MANIPULATION_INDICATED": 3}[self.value]

    @property
    def label(self) -> str:
        return {"CONSISTENT": "Consistent", "NOTE": "Note", "SUSPICIOUS": "Suspicious",
                "MANIPULATION_INDICATED": "Manipulation indicated", "NO_DATA": "No data"}[self.value]


class Strength(str, Enum):
    STRONG = "STRONG"
    MODERATE = "MODERATE"
    WEAK = "WEAK"


@dataclass
class Finding:
    check_id: str
    title: str
    status: Status
    strength: Strength
    summary: str
    details: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        d["strength"] = self.strength.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Finding":
        return cls(d["check_id"], d["title"], Status(d["status"]), Strength(d["strength"]),
                   d["summary"], d.get("details", ""), dict(d.get("evidence") or {}))


@dataclass(frozen=True)
class Hashes:
    md5: str
    sha1: str
    sha256: str


@dataclass
class EvidenceItem:
    path: Path
    size: int
    hashes: Hashes
    detected_type: str
    extension: str
    mtime: datetime
    ctime: datetime
    atime: datetime
    intake_time: datetime
    origin: dict[str, str] | None = None   # {"container", "container_key", "member"} when read from an extraction

    def to_dict(self) -> dict[str, Any]:
        return {"origin": self.origin, "path": str(self.path), "size": self.size, "hashes": asdict(self.hashes),
                "detected_type": self.detected_type, "extension": self.extension,
                "mtime": self.mtime.isoformat(), "ctime": self.ctime.isoformat(),
                "atime": self.atime.isoformat(), "intake_time": self.intake_time.isoformat()}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "EvidenceItem":
        f = datetime.fromisoformat
        return cls(Path(d["path"]), d["size"], Hashes(**d["hashes"]), d["detected_type"],
                   d["extension"], f(d["mtime"]), f(d["ctime"]), f(d["atime"]), f(d["intake_time"]),
                   d.get("origin"))


@dataclass
class ExamResult:
    item: EvidenceItem
    metadata: dict[str, Any]
    findings: list[Finding]
    derived: dict[str, Path]
    tool_versions: dict[str, str]

    @property
    def attention_count(self) -> int:
        return sum(1 for f in self.findings if f.status.severity >= 2)

    def finding(self, check_id: str) -> list[Finding]:
        return [f for f in self.findings if f.check_id == check_id]
