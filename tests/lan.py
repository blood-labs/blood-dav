"""Opt-in test for a disposable Linux runner. No host IP, route or bridge is used."""
import contextlib
import os
from pathlib import Path
import secrets
import select
import socket
import ssl
import subprocess
import sys
import tempfile

from private_vm import AUTH, ORIGIN, Exchange
from tls import CERT, KEY, TIMEOUT, certificate, server

# Server and client are the two usable addresses on each isolated /30.
PAIRS = (("192.168.43.2", "192.168.43.1"), ("100.80.42.1", "100.80.42.2"))
IP = ["sudo", "-n", "ip"]


def ip(*args):
    return subprocess.run([*IP, *args], check=True, text=True, stdout=subprocess.PIPE,
                          timeout=TIMEOUT).stdout


@contextlib.contextmanager
def network():
    suffix = secrets.token_hex(5)
    srv, cli = "dav-s-" + suffix, "dav-c-" + suffix
    with contextlib.ExitStack() as cleanup:
        for ns in (srv, cli):
            ip("netns", "add", ns)
            cleanup.callback(ip, "netns", "del", ns)
        # Both ends are born in the disposable namespaces. Neither touches
        # an existing interface. Removing the namespaces removes the pair.
        ip("link", "add", "dav-s", "netns", srv, "type", "veth",
           "peer", "name", "dav-c", "netns", cli)
        for side, (ns, device) in enumerate(((srv, "dav-s"), (cli, "dav-c"))):
            for pair in PAIRS:
                ip("-n", ns, "addr", "add", pair[side] + "/30", "dev", device)
            ip("-n", ns, "link", "set", device, "up")
            if ip("-n", ns, "route", "show", "default").strip():
                raise RuntimeError("unexpected default route")
        yield srv, cli
        for ns in (srv, cli):
            if ip("netns", "pids", ns).strip():
                raise RuntimeError("namespace still has running processes")


def child(ns, *args):
    # Enter the namespace, then drop privileges before running any project
    # code. Pass the parent namespace ID so neither worker needs to read
    # another process's namespace through /proc.
    return [*IP, "netns", "exec", ns, "/usr/bin/setpriv",
            "--reuid", str(os.getuid()), "--regid", str(os.getgid()),
            "--clear-groups", "--no-new-privs", "/usr/bin/env", "-i", "PATH=/usr/bin:/bin",
            f"DAV_TEST_PARENT_NETNS={os.stat('/proc/self/ns/net').st_ino}",
            "/usr/bin/python3", "-B", str(Path(__file__).resolve()), *args]


def check_namespace(device):
    parent = os.environ.get("DAV_TEST_PARENT_NETNS")
    if not parent or str(os.stat("/proc/self/ns/net").st_ino) == parent:
        raise RuntimeError("refusing to use the host network")
    if {name for _, name in socket.if_nameindex()} != {"lo", device}:
        raise RuntimeError("unexpected network interfaces")


def serve(binary, address, root, cert, key):
    check_namespace("dav-s")
    config = {**AUTH, CERT: cert, KEY: key, "BLOOD_DAV_CORS_ORIGINS": ORIGIN}
    with server(binary, config, root, bind_ip=address) as (_, port):
        print(port, flush=True)
        # The parent closes this pipe when the client exits, even on failure.
        if not select.select([sys.stdin], [], [], 6 * TIMEOUT)[0]:
            raise TimeoutError("client did not finish")
        sys.stdin.read(1)


def client(address, source, port, cert):
    check_namespace("dav-c")
    ctx = ssl.create_default_context(cafile=cert)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    Exchange().exercise(address, int(port), ctx, source_ip=source)


def run(binary):
    with network() as (srv, cli):
        for address, source in PAIRS:
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp).resolve()
                cert, key = certificate(folder, "server", ip=address)
                disk = folder / "root"
                disk.mkdir()
                for root in (disk, "--memory"):
                    cmd = child(srv, "serve", binary, address, root, cert, key)
                    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          text=True) as worker:
                        if not select.select([worker.stdout], [], [], 2 * TIMEOUT)[0]:
                            raise TimeoutError("server namespace startup")
                        port = worker.stdout.readline().strip()
                        if not port.isdecimal() or not 0 < int(port) < 65536:
                            raise RuntimeError("expected an ephemeral HTTPS port")
                        subprocess.run(child(cli, "client", address, source, port, cert),
                                       check=True, timeout=4 * TIMEOUT)
                    if worker.returncode:
                        raise RuntimeError("server namespace exit failed")
                    store = "disk" if root == disk else "memory"
                    print(f"PASS {source} -> {address} verified HTTPS, {store}", flush=True)


if __name__ == "__main__":
    if sys.platform != "linux" or os.geteuid() == 0:
        sys.exit("requires an unprivileged user on a disposable Linux runner")
    if len(sys.argv) == 3 and sys.argv[1] == "--disposable":
        run(Path(sys.argv[2]).resolve(strict=True))
    elif len(sys.argv) == 7 and sys.argv[1] == "serve":
        serve(*sys.argv[2:])
    elif len(sys.argv) == 6 and sys.argv[1] == "client":
        client(*sys.argv[2:])
    else:
        sys.exit("usage: python3 tests/lan.py --disposable ./build/blood-dav")
