#!/usr/bin/env python3
"""Isolated tests for homelab-agent-skills (standard library only).

Runs entirely in temporary directories; touches nothing outside them.

1. Backup flow simulation (Python mirror of the service-backup ordering):
   snapshot -> archive (excluding live SQLite files) -> integrity check ->
   only then delete expired backups. Asserts that when verification fails,
   old backups are NOT deleted. This is a simulation, not the skill's Bash.
2. Bash example execution: extracts the backup script from
   skills/service-backup/SKILL.md and actually runs it in a temporary
   directory (success, corrupt snapshot, empty snapshot, archive failure).
   Asserts old managed backups survive every failure, cleanup only removes
   expired files strictly matching the timestamp naming convention, and
   manual backups (db-manual.sqlite3 etc.) and unrelated files in the
   backup directory are never deleted. Missing external dependencies
   (bash/sqlite3/tar/...) fail the run; nothing is skipped.
3. Validator self-test: scripts/validate.py passes on this repo, and its
   secret patterns catch planted IP/email/token samples.
4. Certificate example execution with a temporary self-signed certificate
   and a simulated clock, without network access.
5. Offline Compose configuration checks against the deployment example.
6. Sandboxed command and template checks for the other five skills.
"""

import importlib.util
import json
import re
import shutil
import os
import sqlite3
from contextlib import closing
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILURES = []

# External commands used by the isolated tests.
# Missing dependencies are a hard failure, never a skip: a green run must
# mean every test really executed.
REQUIRED_COMMANDS = ("bash", "sqlite3", "tar", "gzip", "sed", "find",
                     "date", "mktemp", "openssl", "docker")


def check_dependencies():
    missing = [cmd for cmd in REQUIRED_COMMANDS if not shutil.which(cmd)]
    if missing:
        print(f"[FAIL] missing test dependencies: {', '.join(missing)} "
              f"(install them; tests are not skipped)")
        return False
    print(f"[PASS] test dependencies present: {', '.join(REQUIRED_COMMANDS)}")
    return True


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
        with closing(sqlite3.connect(snap)) as conn:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
            rows = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    except sqlite3.DatabaseError:
        return False
    if result != "ok" or rows != 3:
        return False

    # 3) verification passed -> only now clean expired backups (>7 days),
    #    strictly timestamp-named managed files; manual backups survive
    managed = re.compile(r"(db|data)-\d{8}-\d{6}\.(sqlite3|tar\.gz)$")
    cutoff = time.time() - 7 * 86400
    for old in backup_dir.iterdir():
        if managed.fullmatch(old.name) and old.stat().st_mtime < cutoff:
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
        manual_backup = backup_dir / "db-manual.sqlite3"
        manual_backup.write_bytes(b"manual")
        old_time = time.time() - 30 * 86400
        os.utime(old_backup, (old_time, old_time))
        os.utime(manual_backup, (old_time, old_time))

        # failure path first: corrupt snapshot -> old backup must survive
        ok = run_backup(data_dir, backup_dir, "20990101-000000", corrupt_snapshot=True)
        check("backup: corrupt snapshot reported as failure", ok is False)
        check("backup: old backup retained when verification fails", old_backup.exists())

        # success path: verified backup -> expired old backup cleaned
        ok = run_backup(data_dir, backup_dir, "20990102-000000")
        check("backup: healthy backup succeeds", ok is True)
        check("backup: expired backup cleaned after verification", not old_backup.exists())
        check("backup: manual backup not deleted by cleanup", manual_backup.exists())
        snap = backup_dir / "db-20990102-000000.sqlite3"
        check("backup: snapshot file exists", snap.exists())
        with tarfile.open(backup_dir / "data-20990102-000000.tar.gz", "r:gz") as tar:
            names = tar.getnames()
        check("backup: archive excludes live sqlite files",
              not any(n.startswith("db.sqlite3") for n in names), str(names))
        check("backup: archive includes attachments", "attachment.txt" in names)
        conn.close()


def extract_backup_script():
    """Pull the runnable backup script out of the skill, so the test
    executes exactly what the skill tells an agent to run."""
    text = (ROOT / "skills" / "service-backup" / "SKILL.md").read_text(encoding="utf-8")
    for block in re.findall(r"```bash\n(.*?)```", text, re.S):
        if "BACKUP_DIR=" in block and ".backup" in block:
            return block
    return None


def write_shim(bin_dir, name, body):
    path = bin_dir / name
    path.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    path.chmod(0o755)


def run_bash_backup(tmp, shim=None):
    """Run the skill's Bash example once in tmp. shim: None|'corrupt'|'empty'|'tar-fail'."""
    data_dir, backup_dir = tmp / "data", tmp / "backups"
    data_dir.mkdir(parents=True)
    backup_dir.mkdir(parents=True)
    conn, _ = make_live_db(data_dir)
    conn.close()
    (data_dir / "attachment.txt").write_text("hello", encoding="utf-8")

    old_time = time.time() - 30 * 86400
    recent_time = time.time() - 86400
    fixtures = {
        "db-20000101-000000.sqlite3": old_time,      # expired, managed
        "data-20000101-000000.tar.gz": old_time,     # expired, managed
        "notes.txt": old_time,                       # expired, NOT managed
        "db-manual.sqlite3": old_time,               # manual backup, must survive
        "data-manual.tar.gz": old_time,              # manual backup, must survive
        "db-20000101.sqlite3": old_time,             # no time part, must survive
        "data-20000101-0000.tar.gz": old_time,       # short time part, must survive
        "db-20990101-000000.sqlite3": recent_time,   # managed, within retention
    }
    for name, mtime in fixtures.items():
        f = backup_dir / name
        f.write_bytes(b"old")
        os.utime(f, (mtime, mtime))

    env = dict(os.environ)
    env.update({"BACKUP_DIR": str(backup_dir), "DATA_DIR": str(data_dir),
                "RETENTION_DAYS": "7"})
    env["EXPECTED_TABLE"] = "items"
    db = data_dir / "db.sqlite3"
    if shim == "missing-source":
        db.unlink()
    elif shim == "empty-source":
        db.write_bytes(b"")
    elif shim == "wrong-schema":
        env["EXPECTED_TABLE"] = "users"
    elif shim == "unset-table":
        del env["EXPECTED_TABLE"]
    elif shim:
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        real_sqlite3 = shutil.which("sqlite3")
        real_tar = shutil.which("tar")
        if shim in ("corrupt", "empty"):
            payload = "printf 'not a database%.0s' {1..64}" if shim == "corrupt" else ":"
            write_shim(bin_dir, "sqlite3", f"""
for arg in "$@"; do
  case "$arg" in
    .backup*)
      target=$(printf '%s' "$arg" | sed "s/^\\.backup '//; s/'$//")
      {payload} > "$target"
      exit 0 ;;
  esac
done
exec "{real_sqlite3}" "$@"
""")
        elif shim == "tar-fail":
            write_shim(bin_dir, "tar", f"""
case " $* " in
  *" -czf "*) echo "simulated archive failure" >&2; exit 1 ;;
esac
exec "{real_tar}" "$@"
""")
        env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]

    script = tmp / "backup.sh"
    script.write_text(extract_backup_script(), encoding="utf-8")
    proc = subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env)
    return proc, backup_dir


def test_bash_backup_example():
    missing = [cmd for cmd in REQUIRED_COMMANDS if not shutil.which(cmd)]
    if missing:
        check("bash example: dependencies present", False,
              f"missing: {', '.join(missing)}")
        return
    check("bash example: script found in SKILL.md", extract_backup_script() is not None)

    # success path
    with tempfile.TemporaryDirectory() as tmp:
        proc, backup_dir = run_bash_backup(Path(tmp))
        check("bash example: healthy run exits 0", proc.returncode == 0,
              proc.stdout + proc.stderr)
        stamp_re = re.compile(r"(db|data)-\d{8}-\d{6}\.(sqlite3|tar\.gz)$")
        new_snaps = [f for f in backup_dir.glob("db-*.sqlite3")
                     if stamp_re.fullmatch(f.name)
                     and f.name != "db-20990101-000000.sqlite3"]
        new_archives = [f for f in backup_dir.glob("data-*.tar.gz")
                        if stamp_re.fullmatch(f.name)]
        check("bash example: new snapshot and archive created",
              len(new_snaps) == 1 and len(new_archives) == 1,
              str(sorted(f.name for f in backup_dir.iterdir())))
        check("bash example: expired managed backups cleaned",
              not (backup_dir / "db-20000101-000000.sqlite3").exists()
              and not (backup_dir / "data-20000101-000000.tar.gz").exists())
        check("bash example: unrelated old file not deleted",
              (backup_dir / "notes.txt").exists())
        check("bash example: manual backups not deleted by cleanup",
              (backup_dir / "db-manual.sqlite3").exists()
              and (backup_dir / "data-manual.tar.gz").exists())
        check("bash example: non-timestamp names not deleted by cleanup",
              (backup_dir / "db-20000101.sqlite3").exists()
              and (backup_dir / "data-20000101-0000.tar.gz").exists())
        check("bash example: recent managed backup kept",
              (backup_dir / "db-20990101-000000.sqlite3").exists())
        if new_archives:
            with tarfile.open(new_archives[0], "r:gz") as tar:
                names = tar.getnames()
            check("bash example: archive excludes live sqlite files",
                  not any("db.sqlite3" in n for n in names), str(names))

    # failure paths: old managed backups must survive
    for shim, label in (("missing-source", "missing source"),
                        ("empty-source", "empty source"),
                        ("wrong-schema", "missing business table"),
                        ("unset-table", "missing table setting"),
                        ("corrupt", "corrupt snapshot"),
                        ("empty", "empty snapshot"),
                        ("tar-fail", "archive failure")):
        with tempfile.TemporaryDirectory() as tmp:
            proc, backup_dir = run_bash_backup(Path(tmp), shim=shim)
            if shim == "missing-source":
                check("missing source was not created", not (Path(tmp) / "data/db.sqlite3").exists())
            check(f"bash example: {label} exits nonzero", proc.returncode != 0,
                  proc.stdout + proc.stderr)
            check(f"bash example: old backups retained on {label}",
                  (backup_dir / "db-20000101-000000.sqlite3").exists()
                  and (backup_dir / "data-20000101-000000.tar.gz").exists()
                  and (backup_dir / "notes.txt").exists())


def test_cert_expiry_example():
    text = (ROOT / "skills" / "cert-expiry-check" / "SKILL.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
    script = next((block for block in blocks if "check_cert()" in block), None)
    check("cert: check_cert found in SKILL.md", script is not None)
    if script is None:
        return

    with tempfile.TemporaryDirectory() as tmp:
        cert = Path(tmp) / "leaf.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-nodes", "-keyout", os.devnull, "-out", str(cert), "-days", "60",
            "-subj", "/CN=Test Issuer", "-addext", "subjectAltName=DNS:app.example.com",
        ], cwd=tmp, check=True, capture_output=True)
        end = subprocess.check_output(
            ["openssl", "x509", "-in", str(cert), "-noout", "-enddate"], text=True
        ).strip()
        expiry = ssl.cert_time_to_seconds(end.split("=", 1)[1])
        # Only substitute the current time. GNU date still parses notAfter.
        write_shim(Path(tmp), "date", f"""
if [[ "$*" == "-u +%s" ]]; then
  echo "$TEST_NOW"
  exit 0
fi
exec "{shutil.which('date')}" "$@"
""")

        def run(seconds_left, host="app.example.com"):
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                       TEST_NOW=str(expiry - seconds_left))
            return subprocess.run(
                ["bash", "-c", script + '\ncheck_cert "$1" < leaf.pem', "bash", host],
                cwd=tmp, env=env, capture_output=True, text=True,
            )

        day = 86400
        for seconds, days, level in (
            (-1, 0, "已过期"), (0, 0, "已过期"), (1, 0, "紧急"),
            (day, 1, "紧急"), (day + 1, 1, "临期"), (7 * day, 7, "临期"),
            (7 * day + 1, 7, "预警"), (30 * day, 30, "预警"),
            (30 * day + 1, 30, "正常"),
        ):
            proc = run(seconds)
            check(f"cert: {seconds}s left, {level}", proc.returncode == 0
                  and f"{end} 剩余整天={days} 到期分级={level}" in proc.stdout
                  and "Test Issuer" in proc.stdout and "does match" in proc.stdout,
                  proc.stdout + proc.stderr)

        proc = run(day, "other.example.com")
        check("cert: hostname mismatch reported", proc.returncode == 0
              and "does NOT match" in proc.stdout
              and "到期分级=紧急" in proc.stdout, proc.stdout + proc.stderr)
        cert.write_text("invalid certificate", encoding="utf-8")
        proc = run(day)
        check("cert: invalid PEM fails without a rating",
              proc.returncode != 0 and "到期分级" not in proc.stdout)


def test_compose_example():
    text = (ROOT / "skills" / "docker-service-deploy" / "SKILL.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```yaml\n(.*?)```", text, re.S)
    check("compose: one YAML example found", len(blocks) == 1)
    if len(blocks) != 1:
        return

    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        (project / "compose.yaml").write_text(blocks[0], encoding="utf-8")
        # Isolate interpolation from the caller and point at a nonexistent socket.
        env = {"PATH": os.environ["PATH"], "HOME": tmp,
               "DOCKER_HOST": f"unix://{tmp}/missing.sock"}
        command = ["docker", "compose", "config", "--format", "json"]
        missing = subprocess.run(command, cwd=tmp, env=env, capture_output=True, text=True)
        check("compose: missing password rejected", missing.returncode != 0
              and "PAPERBOX_ADMIN_PASSWORD" in missing.stderr, missing.stderr)
        (project / ".env").write_text("PAPERBOX_ADMIN_PASSWORD='fixture$NAME'\n", encoding="utf-8")
        proc = subprocess.run(command, cwd=tmp, env=env, capture_output=True, text=True)
        check("compose: example parses offline", proc.returncode == 0, proc.stderr)
        if proc.returncode != 0:
            return
        services = json.loads(proc.stdout)["services"]
        check("compose: only the example service", list(services) == ["paperbox"])
        app = services.get("paperbox", {})
        check("compose: fixed image version",
              re.fullmatch(r"[^@]+:\d+\.\d+\.\d+", app.get("image", "")) is not None)
        ports = app.get("ports", [])
        check("compose: only the loopback web port", len(ports) == 1
              and ports[0].get("host_ip") == "127.0.0.1"
              and str(ports[0]["published"]) == "18080" and ports[0]["target"] == 8080)
        # Some Compose versions escape literal dollars as $$ in config output.
        password = app.get("environment", {}).get("ADMIN_PASSWORD")
        check("compose: literal dollar from .env", password in ("fixture$NAME", "fixture$$NAME"))
        mounts = {v["target"]: (v.get("source"), v.get("read_only", False))
                  for v in app.get("volumes", [])}
        check("compose: writable data and read-only config", mounts == {
            "/app/data": (str(project / "data"), False),
            "/app/config": (str(project / "config"), True),
        })
        check("compose: restart policy and resource limits", app.get("restart") == "unless-stopped"
              and float(app.get("cpus", 0)) > 0 and int(app.get("mem_limit", 0)) > 0)
        check("compose: log rotation", app.get("logging") == {
            "driver": "json-file", "options": {"max-size": "10m", "max-file": "3"},
        })


def skill_blocks(name, language):
    text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    return re.findall(rf"```{language}\n(.*?)```", text, re.S)


def example_block(name, marker):
    blocks = [block for block in skill_blocks(name, "bash") if marker in block]
    check(f"{name}: example containing {marker} found once", len(blocks) == 1)
    return blocks[0] if len(blocks) == 1 else None


def mock_commands(tmp, commands):
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    for name, body in commands.items():
        write_shim(bin_dir, name, body)
    log = tmp / "calls"
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
               TEST_CALLS=str(log), HOME=str(tmp))
    return env, log


def run_example(block, tmp, env):
    return subprocess.run(["bash", "-c", block], cwd=tmp, env=env,
                          capture_output=True, text=True)


def test_disk_cleanup_example():
    preview = example_block("disk-cleanup", "docker images -f dangling=true")
    prune = example_block("disk-cleanup", "docker image prune -a")
    blocks = skill_blocks("disk-cleanup", "json")
    check("disk-cleanup: log rotation JSON", len(blocks) == 1
          and json.loads(blocks[0]) == {"log-driver": "json-file", "log-opts": {
              "max-size": "10m", "max-file": "3"}})
    if preview is None or prune is None:
        return
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        env, log = mock_commands(tmp, {"docker": 'printf "%s\n" "$*" >> "$TEST_CALLS"\n'})
        proc = run_example(preview, tmp, env)
        calls = log.read_text().splitlines() if log.exists() else []
        check("disk-cleanup: preview is read-only", proc.returncode == 0
              and len(calls) == 5 and all("prune" not in call for call in calls), proc.stderr)
        log.unlink(missing_ok=True)
        proc = run_example(prune, tmp, env)
        check("disk-cleanup: prune only in separate block", proc.returncode == 0
              and log.read_text().splitlines() == ["image prune -a", "builder prune"], proc.stderr)


def test_docker_health_example():
    listing = example_block("docker-health-check", "docker ps -a --format")
    restarts = example_block("docker-health-check", "docker inspect -f")
    logs = example_block("docker-health-check", "docker logs --tail 100")
    if None in (listing, restarts, logs):
        return
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        env, log = mock_commands(tmp, {"docker": '''printf "%s\n" "$*" >> "$TEST_CALLS"
case "$1 $2" in
  "ps -aq") echo fixture-id ;;
  "logs --tail") printf 'normal\nERROR fixture failure\n' ;;
esac
'''})
        for block in (listing, restarts, logs.replace("<容器名>", "fixture-id")):
            proc = run_example(block, tmp, env)
            check("docker-health-check: offline example exits cleanly", proc.returncode == 0,
                  proc.stderr)
            if "logs --tail" in block:
                check("docker-health-check: error filtering", "ERROR fixture failure" in proc.stdout
                      and "normal" not in proc.stdout, proc.stdout + proc.stderr)
        calls = log.read_text()
        check("docker-health-check: bounded logs and inspect fields", "logs --tail 100 fixture-id" in calls
              and "restarts=" in calls and "inspect -f" in calls
              and not any(word in calls for word in ("restart ", " rm ", " prune")))


def test_docker_deploy_example():
    startup = example_block("docker-service-deploy", "docker compose config -q &&")
    if startup is None:
        return
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        env, log = mock_commands(tmp, {"docker": '''printf "%s\n" "$*" >> "$TEST_CALLS"
if [[ "$TEST_CONFIG_FAIL" == 1 && "$*" == "compose config -q" ]]; then exit 1; fi
'''})
        proc = run_example(startup, tmp, env)
        check("docker-service-deploy: ordered config, pull, up", proc.returncode == 0
              and log.read_text().splitlines() == ["compose config -q", "compose pull", "compose up -d"],
              proc.stderr)
        log.unlink()
        env["TEST_CONFIG_FAIL"] = "1"
        proc = run_example(startup, tmp, env)
        check("docker-service-deploy: failed validation prevents pull", proc.returncode != 0
              and log.read_text().splitlines() == ["compose config -q"], proc.stderr)


def test_nginx_example():
    blocks = skill_blocks("nginx-reverse-proxy", "nginx")
    check("nginx: one site template", len(blocks) == 1)
    if len(blocks) != 1:
        return
    template = blocks[0]
    check("nginx: loopback backend and HTTPS redirect", "proxy_pass http://127.0.0.1:8080;" in template
          and "return 301 https://$host$request_uri;" in template
          and "proxy_set_header Upgrade $http_upgrade;" in template)
    text = (ROOT / "skills" / "nginx-reverse-proxy" / "SKILL.md").read_text(encoding="utf-8")
    gate = re.findall(r"`(sudo nginx -t && sudo systemctl reload nginx)`", text)
    check("nginx: guarded reload command present", len(gate) == 1)
    if len(gate) != 1:
        return
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        env, log = mock_commands(tmp, {"sudo": '''printf "%s\n" "$*" >> "$TEST_CALLS"
if [[ "$TEST_NGINX_FAIL" == 1 && "$*" == "nginx -t" ]]; then exit 1; fi
'''})
        env["TEST_NGINX_FAIL"] = "1"
        proc = run_example(gate[0], tmp, env)
        check("nginx: config failure prevents reload", proc.returncode != 0
              and log.read_text().splitlines() == ["nginx -t"], proc.stderr)
        log.unlink()
        env["TEST_NGINX_FAIL"] = "0"
        proc = run_example(gate[0], tmp, env)
        check("nginx: reload follows valid config", proc.returncode == 0
              and log.read_text().splitlines() == ["nginx -t", "systemctl reload nginx"], proc.stderr)


def test_renewal_example():
    blocks = skill_blocks("renewal-tracker", "markdown")
    check("renewal-tracker: one table example", len(blocks) == 1)
    if len(blocks) != 1:
        return
    with tempfile.TemporaryDirectory() as directory:
        fixture = Path(directory) / "renewals.md"
        fixture.write_text(blocks[0], encoding="utf-8")
        rows = [line.strip("| ").split("|") for line in fixture.read_text().splitlines()
                if line.startswith("|")]
        check("renewal-tracker: complete dated rows", len(rows) >= 5
              and all(len(row) == 7 for row in rows)
              and rows[0][3].strip() == "到期日" and rows[0][5].strip() == "自动续费"
              and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[3].strip())
                      for row in rows[2:]))


def test_ssh_example():
    text = (ROOT / "skills" / "ssh-hardening" / "SKILL.md").read_text(encoding="utf-8")
    gate = [line.split("   #", 1)[0] for block in skill_blocks("ssh-hardening", "bash")
            for line in block.splitlines() if line.startswith("sudo sshd -t && sudo systemctl reload ssh")]
    check("ssh: guarded reload example present", bool(gate))
    if not gate:
        return
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        env, log = mock_commands(tmp, {"sudo": '''printf "%s\n" "$*" >> "$TEST_CALLS"
if [[ "$TEST_SSHD_FAIL" == 1 && "$*" == "sshd -t" ]]; then exit 1; fi
'''})
        env["TEST_SSHD_FAIL"] = "1"
        proc = run_example(gate[0], tmp, env)
        check("ssh: invalid config prevents reload", proc.returncode != 0
              and log.read_text().splitlines() == ["sshd -t"], proc.stderr)
        log.unlink()
        env["TEST_SSHD_FAIL"] = "0"
        proc = run_example(gate[0], tmp, env)
        check("ssh: valid config reloads", proc.returncode == 0
              and log.read_text().splitlines() == ["sshd -t", "systemctl reload ssh"], proc.stderr)


def test_missing_dependency_fails():
    with tempfile.TemporaryDirectory() as directory:
        proc = subprocess.run([sys.executable, str(ROOT / "tests" / "run_tests.py")],
                              env=dict(os.environ, PATH=directory), capture_output=True, text=True)
        check("missing dependencies fail, never skip", proc.returncode != 0
              and "missing test dependencies" in proc.stdout
              and "SKIP" not in proc.stdout and "all tests passed" not in proc.stdout)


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

    headings = "## Risk（风险）\n这是足够长的真实风险说明。\n\n## Approval（审批）\n这里说明何时必须获得用户明确批准。\n\n## Rollback（回滚）\n失败时按备份恢复，并重新检查服务状态。\n"
    for label, text, expected in (
        ("valid", headings, False),
        ("empty risk", headings.replace("这是足够长的真实风险说明。", "  "), True),
        ("short approval", headings.replace("这里说明何时必须获得用户明确批准。", "批准"), True),
        ("missing rollback", headings.replace("## Rollback（回滚）", "## Other"), True),
        ("title in prose", headings.replace("## Risk（风险）", "参考 ## Risk（风险）"), True),
        ("duplicate risk", headings + "\n## Risk（风险）\n重复风险说明足够长。", True),
        ("fenced heading", headings.replace("这是足够长的真实风险说明。",
             "这是足够长的真实风险说明。\n```bash\n## Risk\n```"), False),
        ("fenced comment cannot end body", headings.replace("这是足够长的真实风险说明。",
             "```bash\n## Other\n```\n这是足够长的真实风险说明。"), False),
        ("closed ATX", headings.replace("## Risk（风险）", "  ## Risk（风险） ##"), False),
        ("indented next heading cuts off short body", headings.replace(
             "这是足够长的真实风险说明。", "短\n   ## Other\n后续内容不能计入风险小节的长度。"), True),
        ("setext next heading cuts off short body", headings.replace(
             "这是足够长的真实风险说明。", "短\n\n下一节\n------\n后续内容不能计入风险小节的长度。"), True),
        ("setext risk heading", headings.replace("## Risk（风险）", "Risk（风险）\n------------"), False),
        ("subheading content belongs to Risk", headings.replace(
             "这是足够长的真实风险说明。", "\n### 数据丢失\n这是足够长的真实风险说明。"), False),
        ("wrapped setext is not Risk", headings.replace("## Risk（风险）",
             "Other\nRisk（风险）\n------------"), True),
        ("bullet followed by divider stays in Risk", headings.replace(
             "这是足够长的真实风险说明。", "- 这是足够长的真实风险说明。\n---"), False),
    ):
        problems = []
        module.check_safety_sections(text, "fixture", problems)
        check(f"validator: {label} section", bool(problems) == expected, str(problems))



def main():
    if not check_dependencies():
        return 1
    test_backup_flow()
    test_bash_backup_example()
    test_cert_expiry_example()
    test_compose_example()
    test_disk_cleanup_example()
    test_docker_health_example()
    test_docker_deploy_example()
    test_nginx_example()
    test_renewal_example()
    test_ssh_example()
    test_validator()
    test_missing_dependency_fails()
    if FAILURES:
        print(f"\n{len(FAILURES)} test(s) failed: {', '.join(FAILURES)}")
        return 1
    print("\nall tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
