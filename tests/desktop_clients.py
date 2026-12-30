"""Opt-in desktop filesystem checks. Start a new server for every case."""
import argparse
from contextlib import contextmanager, closing
import http.client
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

from digest_client import Digest

FIRST = b"initial\x00\xff"
SECOND = b"edited contents\x00\x80"


class ClientFailure(Exception):
    pass


def run(*args, data=b"", accept_failure=False, descriptors=()):
    result = subprocess.run(args, input=data, capture_output=True, pass_fds=descriptors, timeout=35)
    if result.returncode and not accept_failure:
        action = args[1] if args[0] in ("gio", "net.exe") else Path(args[2] if args[0] == "sudo" else args[0]).name
        raise ClientFailure(f"{action} exited {result.returncode}")
    return result


@contextmanager
def server(binary, root, readonly, pair, log):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}
    if pair:
        env["BLOOD_DAV_AUTH"] = pair
    cmd = [binary, root, "--port", "0", "--log-compact"]
    if readonly:
        cmd.append("--read-only")
    with subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=log) as proc:
        try:
            # Windows select() cannot read a pipe.
            ready = queue.Queue()
            threading.Thread(target=lambda: ready.put(proc.stdout.readline(256)), daemon=True).start()
            match = re.fullmatch(rb"http://127\.0\.0\.1:(\d+)/\r?\n", ready.get(timeout=10))
            if not match:
                raise RuntimeError("expected a loopback URL")
            yield int(match[1])
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise


def request(port, path, method="GET", auth=None):
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
        fields = {"Authorization": auth.sign(method, path)} if auth else {}
        conn.request(method, path, headers=fields)
        with conn.getresponse() as response:
            return response.status, response.read(), response.getheader("WWW-Authenticate")


def check(port, auth, path, expected):
    # Some clients queue uploads after close. Verify server bytes independently.
    end = time.monotonic() + 15
    while True:
        code, data, _ = request(port, path, auth=auth)
        if (code, data) == ((404, b"") if expected is None else (200, expected)):
            return
        if time.monotonic() >= end:
            raise ClientFailure(f"HTTP read-back mismatch ({code})")
        time.sleep(0.15)


@contextmanager
def local_mount(client, url, pair):
    # Never put a mount point under a recursively cleaned directory.
    target = Path(tempfile.mkdtemp(prefix="dav-desktop-")).resolve()
    try:
        if client == "davfs2":
            run("sudo", "-n", "/sbin/mount.davfs", url, target, "-o",
                f"uid={os.getuid()},gid={os.getgid()},nosuid,nodev,noexec", data=b"\n\n")
        else:
            # Apple's URLMount descriptor format. Suppress UI and bypass
            # Keychain even for the empty-credential anonymous control.
            user, _, password = pair.partition(":")
            with tempfile.TemporaryFile() as fd:
                for value in (user.encode(), password.encode(), b"", b""):
                    fd.write(struct.pack("!I", len(value)) + value)
                fd.seek(0)
                run("/sbin/mount_webdav", "-S", "-a", str(fd.fileno()), "-o",
                    "nobrowse,nodev,nosuid", url, target, descriptors=(fd.fileno(),))
        if not target.is_mount():
            raise ClientFailure("mount did not become active")
        yield target
    finally:
        if target.is_mount():
            if client == "davfs2":
                run("sudo", "-n", "/sbin/umount.davfs", target)
            else:
                run("/sbin/umount", target)
        if target.is_mount():
            raise RuntimeError("temporary filesystem still mounted")
        target.rmdir()


@contextmanager
def session(client, port, pair):
    url = f"http://127.0.0.1:{port}/"
    if client == "gvfs":
        location = f"dav://127.0.0.1:{port}/"
        run("gio", "mount", location)
        try:
            yield location
        finally:
            run("gio", "mount", "-u", location)
    elif client == "windows":
        # Deviceless, ephemeral connection via the Windows WebDAV redirector.
        unc = rf"\\127.0.0.1${port}\DavWWWRoot"
        run("net.exe", "use", unc)
        try:
            yield Path(unc)
        finally:
            run("net.exe", "use", unc, "/delete", "/y")
    else:
        with local_mount(client, url, pair) as target:
            yield target


def listing(target):
    if isinstance(target, str):
        return run("gio", "list", target).stdout.decode().splitlines()
    return [item.name for item in target.iterdir()]


def write(target, path, data):
    if isinstance(target, str):
        run("gio", "save", target + path, data=data)
    else:
        (target / path).write_bytes(data)


def controls(port, pair, readonly):
    auth = None
    expected = [b"OPTIONS 200"]
    if pair:
        code, _, challenge = request(port, "/", "OPTIONS")
        if code != 401:
            raise RuntimeError("missing Digest challenge")
        auth = Digest(challenge, pair)
        expected.append(b"OPTIONS 401")
    if request(port, "/", "OPTIONS", auth)[0] != 200:
        raise RuntimeError("HTTP control failed")
    if readonly and (request(port, "/", "PROPFIND", auth)[0] != 207 or
                     request(port, "/denied", "PUT", auth)[0] != 403):
        raise RuntimeError("read-only HTTP control failed")
    if readonly:
        expected.extend([b"PROPFIND 207", b"PUT 403"])
    return auth, expected


def client_rows(data, expected):
    # The server may finish writing stderr after the HTTP response reaches
    # the driver. Wait for server shutdown, then subtract exactly one line
    # per verified control. Never truncate a file the server is still using.
    rows = re.findall(rb"^([A-Z]+ [0-9]{3})\r?$", data, re.M)
    for row in expected:
        if row not in rows:
            raise RuntimeError("missing HTTP control log")
        rows.remove(row)
    return rows


def exercise(client, port, pair, readonly, auth):
    with session(client, port, pair) as target:
        listing(target)
        if readonly:
            try:
                write(target, "denied", FIRST)
            except (OSError, ClientFailure):
                check(port, auth, "/denied", None)
                return
            raise ClientFailure("read-only write appeared to succeed")
        write(target, "note", FIRST)
        check(port, auth, "/note", FIRST)
        write(target, "note", SECOND)
        check(port, auth, "/note", SECOND)
        if isinstance(target, str):
            run("gio", "rename", target + "note", "after")
        else:
            (target / "note").rename(target / "after")
        check(port, auth, "/note", None)
        check(port, auth, "/after", SECOND)
    with session(client, port, pair) as target:
        if "after" not in listing(target):
            raise ClientFailure("missing renamed file after reconnect")
        data = (run("gio", "cat", target + "after").stdout if isinstance(target, str)
                else (target / "after").read_bytes())
        if data != SECOND:
            raise ClientFailure("client byte mismatch after reconnect")
        if isinstance(target, str):
            run("gio", "remove", target + "after")
        else:
            (target / "after").unlink()
        check(port, auth, "/after", None)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("client", choices=["webdavfs", "gvfs", "davfs2", "windows"])
    p.add_argument("--digest", action="store_true", help="synthetic WebDAVFS account")
    p.add_argument("--disposable", action="store_true", help="confirm an isolated test VM")
    p.add_argument("--read-only", action="store_true")
    args = p.parse_args()
    if args.digest and args.client != "webdavfs":
        p.error("--digest is specific to WebDAVFS")
    if args.client != "webdavfs" and not args.disposable:
        p.error("use a fresh VM and --disposable")
    required = {"webdavfs": "/sbin/mount_webdav", "gvfs": "gio",
                "davfs2": "/sbin/mount.davfs", "windows": "net.exe"}
    if args.client == "windows" and (os.name != "nt" or run("sc.exe", "query", "WebClient", accept_failure=True).returncode):
        print("UNAVAILABLE Windows WebClient")
        return 77
    if not shutil.which(required[args.client]):
        print("UNAVAILABLE", args.client)
        return 77
    failures = 0
    refusals = 0
    for mode in ("disk", "memory"):
        label = (args.client, mode, "Digest" if args.digest else "anonymous",
                 "read-only" if args.read_only else "writable")
        pair = "fixture:" + secrets.token_hex(16) if args.digest else ""
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryFile() as log:
            root = temp if mode == "disk" else "--memory"
            failure = ""
            with server(args.binary.resolve(), root, args.read_only, pair, log) as port:
                auth, expected_rows = controls(port, pair, args.read_only)
                try:
                    exercise(args.client, port, pair, args.read_only, auth)
                except (ClientFailure, OSError) as error:
                    failure = str(error) if isinstance(error, ClientFailure) else f"OS error {error.errno}"
            log.seek(0)
            rows = client_rows(log.read(), expected_rows)
            # Classify only the observed discovery refusal. A failed read,
            # a successful write or a cleanup error must still fail the job.
            expected = {"webdavfs": "mount_webdav exited 19", "gvfs": "mount exited 2",
                        "davfs2": "mount.davfs exited 1"}
            if not failure:
                print("PASS", *label)
            elif (args.read_only and not pair and rows == [b"OPTIONS 200"]
                  and failure == expected.get(args.client)):
                print("REFUSED", *label, failure, "after OPTIONS only")
                refusals += 1
            else:
                print("FAIL", *label, failure)
                failures += 1
            print("  HTTP", ", ".join(row.decode() for row in dict.fromkeys(rows)))
    if failures:
        return 1
    return 78 if refusals else 0


if __name__ == "__main__":
    sys.exit(main())
