"""Local simulation of the dedicated table; use an independent SQLite file."""

import json
import re
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .bitable import BitableError, DONE_STATUS, RESULT_FIELDS, STATUS_FIELD


class SandboxBitable:
    kind = "sandbox"

    def __init__(self, root, *, drop_create_receipt=False):
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = root / "bitable-sandbox.sqlite3"
        self.target_key = "sandbox-" + sha256(str(root).encode()).hexdigest()[:12]
        self.drop = drop_create_receipt
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS records (action_id TEXT PRIMARY KEY, client_token TEXT UNIQUE,"
                       " record_id TEXT UNIQUE NOT NULL, fields TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO records VALUES (?, NULL, ?, ?)", (
                "FW-HEALTH-V1", "simulated-health", json.dumps({"动作ID": "FW-HEALTH-V1", "任务标题": "Fieldwork 合成校验行"}),
            ))

    def preflight(self):
        result = self.search("FW-HEALTH-V1")
        if len(result["records"]) != 1 or result["records"][0]["fields"].get("任务标题") != "Fieldwork 合成校验行":
            raise BitableError("health_row_mismatch", request_id="sandbox-health")
        return {"ok": True, "target_key": self.target_key, "request_id": "sandbox-health"}

    def create(self, client_token, fields):
        record_id = "simulated-" + uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO records VALUES (?, ?, ?, ?)",
                       (fields["动作ID"], client_token, record_id, json.dumps(fields, ensure_ascii=False)))
            row = db.execute("SELECT client_token, record_id FROM records WHERE action_id = ?", (fields["动作ID"],)).fetchone()
            if row is None or row[0] != client_token:
                raise BitableError("record_mismatch")
        if self.drop:
            raise BitableError("timeout", request_id="sandbox-lost-create-reply")
        return {"record_id": row[1], "request_id": "sandbox-create"}

    def search(self, action_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT record_id, fields FROM records WHERE action_id = ?", (action_id,)).fetchone()
        return {"request_id": "sandbox-search",
                "records": [] if row is None else [{"record_id": row[0], "fields": json.loads(row[1])}]}

    def complete(self, action_id, *values):
        if (len(values) != len(RESULT_FIELDS) or not re.fullmatch(r"FW-[a-f0-9]{32}", action_id)
                or any(not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", value) for value in values)):
            return False
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT fields FROM records WHERE action_id = ?", (action_id,)).fetchone()
            if row is None:
                return False
            fields = {**json.loads(row[0]), STATUS_FIELD: DONE_STATUS, **dict(zip(RESULT_FIELDS, values))}
            db.execute("UPDATE records SET fields = ? WHERE action_id = ?",
                       (json.dumps(fields, ensure_ascii=False), action_id))
            return True
