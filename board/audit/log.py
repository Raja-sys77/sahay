"""board/audit/log.py - Append-only JSONL audit log for SAHAY

Implements append-only local audit log with fsync and rotation size limit.
"""

from __future__ import annotations
import os
import json
from common.schemas import AuditRecord


class AuditLogger:
    def __init__(self, log_path: str, max_bytes: int = 10 * 1024 * 1024):
        self.log_path = log_path
        self.max_bytes = max_bytes
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)

    def _rotate_if_needed(self):
        if os.path.exists(self.log_path) and os.path.getsize(self.log_path) >= self.max_bytes:
            rotated_path = f"{self.log_path}.1"
            if os.path.exists(rotated_path):
                os.remove(rotated_path)
            os.rename(self.log_path, rotated_path)

    def log_record(self, record: AuditRecord):
        """Append record to log with fsync."""
        self._rotate_if_needed()
        line = record.to_json() + "\n"
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def read_records(self) -> list[AuditRecord]:
        """Read all records currently in the active log file."""
        if not os.path.exists(self.log_path):
            return []
        records = []
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(AuditRecord.from_json(line))
        return records
