"""Run the five standard Litmus 0.18 suites on fresh loopback servers.

Use a release build and a local Litmus installation. No server URL is accepted.
The test data and Litmus debug logs live in a temporary directory per suite.
Keep the --json output when investigating failures. It includes the complete
test runner output but omits network traces.

    python3 tests/litmus_matrix.py build/blood-dav --litmus /path/to/bin/litmus

Source https://notroj.github.io/litmus/litmus-0.18.tar.gz
SHA256 efb3a1b91472760f66f2fcb4ca2b58af19c024fb0263ca725f1f1b44182fd8ca
"""

import argparse
import hashlib
import platform
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import tempfile


GROUPS = ("basic", "copymove", "props", "locks", "http")
BACKENDS = ("memory", "disk")
VERSION = "litmus 0.18"


def summarize(raw, code):
    """Read the quiet-format progress lines, including total scheduled cases."""
    raw = raw.replace("\r", "\n")
    lines = raw.splitlines()
    progress = r"(?m)^\w+\.+\s+(\d+)/\s*(\d+) "
    counts = re.findall(progress, raw)
    final = re.search(progress + "passed", raw)
    passed = int(final[1]) if final else 0
    total = int(counts[-1][1]) if counts else 0
    failures = [s.split("FAIL - ", 1)[1] for s in lines if "FAIL - " in s and "XFAIL - " not in s]
    skips = [s.split("SKIPPED - ", 1)[1] for s in lines if "SKIPPED - " in s]
    warnings = re.findall(r"\((\d+) warnings?\)", raw)
    return {
        "total": total, "passed": passed, "failed": len(failures),
        "skipped": len(skips), "unrun": max(total - passed - len(failures) - len(skips), 0),
        "warnings": int(warnings[-1]) if warnings else 0,
        "failures": failures, "skips": skips, "returncode": code, "output": raw,
    }


def invoke(litmus, group, url, base, env, timeout):
    # Isolate the Litmus wrapper and its own child in one process group so a
    # timed-out suite cannot keep running after the server has been stopped.
    cmd = [litmus, "-q", "-n", url]
    with subprocess.Popen(cmd, cwd=base, env=dict(env, TESTS=group), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as proc:
        try:
            raw, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            raw, _ = proc.communicate()
            raise RuntimeError("Litmus timed out. " + raw.decode(errors="replace")[-500:])
        return summarize(raw.decode(errors="replace"), proc.returncode)


def run(server, litmus, backend, group, timeout):
    with tempfile.TemporaryDirectory(prefix="blood-dav-") as temp:
        base = Path(temp)
        root = base / "root"
        root.mkdir()
        env = {"HOME": temp, "TMPDIR": temp, "PATH": "/usr/bin:/bin", "LC_ALL": "C",
               "BLOOD_DAV_EXPERIMENTAL_CLASSES": "1"}
        target = "--memory" if backend == "memory" else str(root)
        cmd = [server, target, "--port", "0"]
        with (base / "server.log").open("w+") as log, subprocess.Popen(
            cmd, cwd=base, env=env, stdout=subprocess.PIPE, stderr=log
        ) as proc:
            try:
                if not select.select([proc.stdout], [], [], 5)[0]:
                    raise RuntimeError("server readiness timeout")
                url = proc.stdout.readline(128).decode("ascii").strip()
                if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}/", url) or proc.poll() is not None:
                    log.seek(0)
                    raise RuntimeError("unexpected server startup. " + log.read(500))
                result = invoke(litmus, group, url, base, env, timeout)
                if proc.poll() is not None:
                    log.seek(0)
                    result["error"] = f"server exited with {proc.returncode}. {log.read(500)}"
                return result
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("server failed to exit on SIGTERM")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path)
    parser.add_argument("--litmus", default="litmus")
    parser.add_argument("--backend", choices=BACKENDS)
    parser.add_argument("--groups", nargs="+", choices=GROUPS, default=GROUPS)
    parser.add_argument("--timeout", type=int, default=120, help="seconds per group")
    parser.add_argument("--json", type=Path, help="write suite counts and raw runner output")
    args = parser.parse_args()
    executable = shutil.which(args.litmus)
    if not executable:
        parser.error("Litmus 0.18 is required")
    litmus = Path(executable).resolve()
    version = subprocess.check_output([litmus, "--version"], text=True).strip()
    if version != VERSION:
        parser.error(f"expected {VERSION}, got {version}")
    server = args.server.resolve(strict=True)
    results = []
    print("backend group pass fail skip unrun warnings")
    incomplete = False
    for backend in ([args.backend] if args.backend else BACKENDS):
        for group in args.groups:
            try:
                row = run(server, litmus, backend, group, args.timeout)
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                row = {"error": str(exc)}
            row.update(backend=backend, group=group)
            results.append(row)
            print(backend, group, *(row.get(k, "-") for k in
                  ("passed", "failed", "skipped", "unrun", "warnings")), flush=True)
            if "error" in row:
                print("  ERROR", row["error"])
            for message in row.get("failures", []):
                print("  FAIL", message)
            for message in row.get("skips", []):
                print("  SKIP", message)
            if "error" in row or row["returncode"] or not row["total"] or row["passed"] != row["total"]:
                incomplete = True
    if args.json:
        report = {
            "version": version,
            "experimental_classes": True,
            "server_sha256": hashlib.sha256(server.read_bytes()).hexdigest(),
            "platform": platform.platform(),
            "suites": results,
        }
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return int(incomplete)


if __name__ == "__main__":
    raise SystemExit(main())
