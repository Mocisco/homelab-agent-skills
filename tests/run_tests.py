#!/usr/bin/env python3
"""Isolated tests for homelab-agent-skills (standard library only).

Runs entirely in temporary directories; touches nothing outside them.

1. Backup flow simulation (service-backup ordering):
   snapshot -> archive (excluding live SQLite files) -> integrity check ->
   only then delete expired backups. Asserts that when verification fails,
   old backups are NOT deleted.
2. Validator self-test: scripts/validate.py passes on this repo, and its
   secret patterns catch planted IP/email/token samples.
"""

import importlib.util
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILURES = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" -- {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(name)


def make_live_db(data_dir):
    db_path = data_dir / "db.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany("INSERT INTO items (name) VALUES (?)", [("a",), ("b",), ("c",)])
    conn.commit()
    return conn, db_path


def run_backup(data_dir, backup_dir, stamp, corrupt_snapshot=False):
    """Mirror the SKILL.md ordering. Returns True on success."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    snap = backup_dir / f"db-{stamp}.sqlite3"
    archive = backup_dir / f"data-{stamp}.tar.gz"

    # 1) consistent snapshot via SQLite backup API (never copy the live file)
    src = sqlite3.connect(data_dir / "db.sqlite3")
    dst = sqlite3.connect(snap)
    src.backup(dst)
    dst.close()
    src.close()
    if corrupt_snapshot:
        snap.write_bytes(b"not a database" * 64)

    # archive static files only, excluding live db + wal/shm
    with tarfile.open(archive, "w:gz") as tar:
        for item in sorted(data_dir.iterdir()):
            if item.name in ("db.sqlite3", "db.sqlite3-wal", "db.sqlite3-shm"):
                continue
            tar.add(item, arcname=item.name)

    # 2) integrity verification -- failure stops here, old backups retained
    if snap.stat().st_size == 0 or archive.stat().st_size == 0:
        return False
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
    if any(n.startswith("db.sqlite3") for n in names):
        return False
    try:
        conn = sqlite3.connect(snap)
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        rows = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        conn.close()
    except sqlite3.DatabaseError:
        return False
    if result != "ok" or rows != 3:
        return False

    # 3) verification passed -> only now clean expired backups (>7 days)
    cutoff = time.time() - 7 * 86400
    for old in backup_dir.iterdir():
        if old.stat().st_mtime < cutoff:
            old.unlink()
    return True


def test_backup_flow():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        data_dir, backup_dir = tmp / "data", tmp / "backups"
        data_dir.mkdir()
        backup_dir.mkdir()
        conn, _ = make_live_db(data_dir)
        (data_dir / "attachment.txt").write_text("hello", encoding="utf-8")

        old_backup = backup_dir / "db-20000101-000000.sqlite3"
        old_backup.write_bytes(b"old")
        old_time = time.time() - 30 * 86400
        os.utime(old_backup, (old_time, old_time))

        # failure path first: corrupt snapshot -> old backup must survive
        ok = run_backup(data_dir, backup_dir, "20990101-000000", corrupt_snapshot=True)
        check("backup: corrupt snapshot reported as failure", ok is False)
        check("backup: old backup retained when verification fails", old_backup.exists())

        # success path: verified backup -> expired old backup cleaned
        ok = run_backup(data_dir, backup_dir, "20990102-000000")
        check("backup: healthy backup succeeds", ok is True)
        check("backup: expired backup cleaned after verification", not old_backup.exists())
        snap = backup_dir / "db-20990102-000000.sqlite3"
        check("backup: snapshot file exists", snap.exists())
        with tarfile.open(backup_dir / "data-20990102-000000.tar.gz", "r:gz") as tar:
            names = tar.getnames()
        check("backup: archive excludes live sqlite files",
              not any(n.startswith("db.sqlite3") for n in names), str(names))
        check("backup: archive includes attachments", "attachment.txt" in names)
        conn.close()


def test_validator():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate.py")],
        capture_output=True, text=True,
    )
    check("validate.py passes on this repo", proc.returncode == 0,
          proc.stdout + proc.stderr)

    spec = importlib.util.spec_from_file_location("validate", ROOT / "scripts" / "validate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # samples assembled at runtime so this file itself stays clean
    planted_ip = ".".join(["203", "0", "113", "7"])
    planted_email = "someone" + "@" + "realmail.org"
    check("validator catches planted IPv4",
          bool(module.IP_RE.search(f"server at {planted_ip}")))
    check("validator catches planted email",
          bool(module.EMAIL_RE.search(f"contact {planted_email}")))
    check("validator catches planted token",
          any(p.search("key sk-" + "A" * 24) for p in module.TOKEN_RES))
    check("validator frontmatter parser",
          module.parse_frontmatter("---\nname: x\ndescription: y\n---\nbody")
          == {"name": "x", "description": "y"})


def main():
    test_backup_flow()
    test_validator()
    if FAILURES:
        print(f"\n{len(FAILURES)} test(s) failed: {', '.join(FAILURES)}")
        return 1
    print("\nall tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
