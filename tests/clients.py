"""Opt-in round trips with local clients. Never accepts an existing DAV URL."""
import argparse
import contextlib
import http.client
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import urllib.parse

FIRST = b"first revision\n"
SECOND = b"changed by a second client\n"


@contextlib.contextmanager
def server(binary, root, classes):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}
    if classes != "default":
        env["BLOOD_DAV_EXPERIMENTAL_CLASSES"] = "1" if classes == "enabled" else "0"
    with subprocess.Popen([binary, root, "--port", "0"], env=env, text=True,
                          stdout=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stdout], [], [], 8)[0]:
                raise RuntimeError("server startup timeout")
            endpoint = urllib.parse.urlsplit(proc.stdout.readline().strip())
            if endpoint.hostname != "127.0.0.1" or not endpoint.port:
                raise RuntimeError("invalid ready URL")
            yield endpoint
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise


def run(*cmd, env=None):
    completed = subprocess.run(cmd, env=env, capture_output=True, timeout=40,
                               stdin=subprocess.DEVNULL)
    if completed.returncode:
        raise RuntimeError(f"{cmd[0]} exited {completed.returncode}: "
                           + (completed.stdout + completed.stderr).decode(errors="replace")[-1500:])
    return completed.stdout


def check(endpoint, path, body):
    with contextlib.closing(http.client.HTTPConnection(endpoint.netloc, timeout=5)) as conn:
        conn.request("GET", path)
        reply = conn.getresponse()
        if (reply.status, reply.read()) != ((404, b"") if body is None else (200, body)):
            raise RuntimeError(f"unexpected bytes or status for {path}")


def rclone(exe, endpoint, scratch):
    env = {k: v for k, v in os.environ.items() if not k.startswith("RCLONE_")}
    env.update(RCLONE_WEBDAV_URL=endpoint.geturl(), RCLONE_WEBDAV_VENDOR="other")
    def rc(*args):
        return run(exe, "--config", os.devnull, "--retries", "1", "--low-level-retries",
                   "1", *args, env=env)
    source = scratch / "source"
    source.mkdir()
    doc = source / "note"
    doc.write_bytes(FIRST)
    remote = ":webdav:/project"
    rc("mkdir", remote)
    rc("sync", source, remote)
    listing = json.loads(rc("lsjson", remote))
    if [f["Name"] for f in listing] != ["note"]:
        raise RuntimeError("rclone listing mismatch")
    check(endpoint, "/project/note", FIRST)
    doc.write_bytes(SECOND)
    rc("sync", source, remote)
    rc("moveto", remote + "/note", remote + "/after")
    check(endpoint, "/project/note", None)
    check(endpoint, "/project/after", SECOND)
    rc("sync", remote, scratch / "replica")
    if (scratch / "replica" / "after").read_bytes() != SECOND:
        raise RuntimeError("rclone download mismatch")
    rc("deletefile", remote + "/after")
    rc("rmdir", remote)
    check(endpoint, "/project", None)


def cyberduck(exe, endpoint, scratch):
    url = endpoint._replace(scheme="dav").geturl()
    def duck(*args):
        return run(exe, "--anonymous", "--assumeyes", "--quiet", *args)
    doc = scratch / "note"
    doc.write_bytes(FIRST)
    duck("--mkdir", url + "project/")
    duck("--upload", url + "project/note", doc)
    if b"note" not in duck("--list", url + "project/"):
        raise RuntimeError("Cyberduck listing mismatch")
    check(endpoint, "/project/note", FIRST)
    doc.write_bytes(SECOND)
    duck("--existing", "overwrite", "--upload", url + "project/note", doc)
    duck("--move", url + "project/note", url + "project/after")
    check(endpoint, "/project/note", None)
    check(endpoint, "/project/after", SECOND)
    duck("--download", url + "project/after", scratch / "download")
    if (scratch / "download").read_bytes() != SECOND:
        raise RuntimeError("Cyberduck download mismatch")
    duck("--delete", url + "project/after")
    duck("--delete", url + "project/")
    check(endpoint, "/project", None)


def mount(endpoint):
    # Never include a mountpoint in a recursively removed temporary directory.
    target = Path(tempfile.mkdtemp(prefix="dav-mount-")).resolve()
    try:
        for writing in (True, False):
            try:
                run("/sbin/mount_webdav", "-S", "-o", "nobrowse,nodev,nosuid",
                    endpoint.geturl(), target)
                if not target.is_mount():
                    raise RuntimeError("mount did not become active")
                folder = target / "project"
                doc = folder / "note"
                after = folder / "after"
                if writing:
                    folder.mkdir()
                    doc.write_bytes(FIRST)
                    check(endpoint, "/project/note", FIRST)
                    doc.write_bytes(SECOND)
                    doc.rename(after)
                else:
                    if after not in folder.iterdir() or after.read_bytes() != SECOND:
                        raise RuntimeError("remount content mismatch")
                    after.unlink()
                    folder.rmdir()
            finally:
                if target.is_mount():
                    run("/sbin/umount", target)
            check(endpoint, "/project/after", SECOND if writing else None)
    finally:
        if not target.is_mount():
            target.rmdir()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--mode", choices=["disk", "memory", "both"], default="both")
    parser.add_argument("--classes", choices=["default", "enabled", "disabled"], default="default")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--rclone", type=Path)
    group.add_argument("--duck", type=Path)
    group.add_argument("--mount-webdav", action="store_true")
    args = parser.parse_args()
    for mode in (["disk", "memory"] if args.mode == "both" else [args.mode]):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as tmp:
            with server(args.binary.resolve(), root if mode == "disk" else "--memory", args.classes) as url:
                if args.rclone:
                    rclone(args.rclone.resolve(), url, Path(tmp))
                elif args.duck:
                    cyberduck(args.duck.resolve(), url, Path(tmp))
                else:
                    mount(url)
            print(mode, args.classes, "passed", flush=True)
