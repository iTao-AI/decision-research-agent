"""Bind a dedicated public research deployment to its application database."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
from uuid import uuid4


STORE_HEADER = "X-DRA-Research-Store"
_TABLE = "public_research_store"


def _affinity(db_path: Path, store_id: str) -> str:
    # A copy may carry the same marker while missing a recently accepted key.
    file = db_path.stat()
    identity = f"{store_id}:{file.st_dev}:{file.st_ino}:{db_path.as_uri()}"
    return sha256(identity.encode()).hexdigest()[:32]


def load_public_research_store(db_path: Path, *, enabled: bool) -> str | None:
    # The startup writer lock serializes this check with other service boots.
    db_path = db_path.resolve()
    if not enabled and not db_path.exists():
        return None
    uri = db_path.as_uri() + ("?mode=rwc" if enabled else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if _TABLE not in tables:
            if not enabled:
                return None
            if tables:
                raise RuntimeError("public_research_store_not_isolated")
            store_id = uuid4().hex
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE public_research_store ("
                "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), store_id TEXT NOT NULL)"
            )
            db.execute("INSERT INTO public_research_store VALUES (1, ?)", (store_id,))
            return _affinity(db_path, store_id)
        if not enabled:
            raise RuntimeError("public_research_store_requires_isolated_mode")
        rows = db.execute("SELECT store_id FROM public_research_store").fetchall()
        if len(rows) != 1 or not re.fullmatch(r"[0-9a-f]{32}", str(rows[0][0])):
            raise RuntimeError("public_research_store_not_isolated")
        return _affinity(db_path, rows[0][0])
