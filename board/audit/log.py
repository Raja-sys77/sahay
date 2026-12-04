"""board/audit/log.py - Append-only JSONL audit log for SAHAY

Implements append-only local audit log with fsync, daily file naming
(`logs/audit_YYYYMMDD.jsonl`), size rotation, and 30-day retention pruning (§8.5, §22.4).
"""

from __future__ import annotations
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from common.schemas import AuditRecord

_DAILY_LOG_RE = re.compile(r"^audit_(\d{8})\.jsonl$")


def daily_log_path(log_dir: str = "logs", dt: Optional[datetime] = None) -> str:
    """Return daily audit log file path logs/audit_YYYYMMDD.jsonl."""
    now = dt or datetime.now(timezone.utc)
    return os.path.join(log_dir, f"audit_{now.strftime('%Y%m%d')}.jsonl")


class AuditLogger:
    def __init__(self, log_path: str, max_bytes: int = 10 * 1024 * 1024):
        self.log_path = log_path
        self.max_bytes = max_bytes
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)

    def _rotate_if_needed(self) -> None:
        if os.path.exists(self.log_path) and os.path.getsize(self.log_path) >= self.max_bytes:
            rotated_path = f"{self.log_path}.1"
            if os.path.exists(rotated_path):
                os.remove(rotated_path)
            os.rename(self.log_path, rotated_path)

    def log_record(self, record: AuditRecord) -> None:
        """Append AuditRecord to log with fsync."""
        self._rotate_if_needed()
        line = record.to_json() + "\n"
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def log_dict(self, entry: Dict[str, Any]) -> None:
        """Append an arbitrary JSON-serializable audit dictionary with fsync."""
        self._rotate_if_needed()
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def read_records(self) -> List[AuditRecord]:
        """Read all AuditRecord lines currently in the active log file."""
        if not os.path.exists(self.log_path):
            return []
        records: List[AuditRecord] = []
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                if "event_id" in data and "plan_id" in data and "tier" in data:
                    records.append(AuditRecord.from_dict(data))
        return records

    def read_raw_dicts(self, last_n: Optional[int] = None) -> List[Dict[str, Any]]:
        """Read raw JSONL entries from the active log file."""
        if not os.path.exists(self.log_path):
            return []
        entries: List[Dict[str, Any]] = []
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        if last_n is not None and last_n >= 0:
            return entries[-last_n:] if last_n > 0 else []
        return entries

    def rotate_old_logs(self, retention_days: int = 30, now: Optional[datetime] = None) -> int:
        """Delete daily audit_YYYYMMDD.jsonl files older than retention_days."""
        log_dir = os.path.dirname(os.path.abspath(self.log_path))
        if not os.path.isdir(log_dir):
            return 0
        ref = now or datetime.now(timezone.utc)
        cutoff = (ref - timedelta(days=retention_days)).date()
        removed = 0
        for fname in os.listdir(log_dir):
            m = _DAILY_LOG_RE.match(fname)
            if not m:
                continue
            try:
                file_date = datetime.strptime(m.group(1), "%Y%m%d").date()
            except ValueError:
                continue
            if file_date < cutoff:
                fpath = os.path.join(log_dir, fname)
                try:
                    os.remove(fpath)
                    removed += 1
                except OSError:
                    pass
        return removed
