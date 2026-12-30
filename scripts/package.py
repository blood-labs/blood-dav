"""Build and verify local snapshots or developer preview packages on Apple Silicon."""
import argparse
import gzip
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tarfile

from linux import build as linux

# Files from the official Blood 0.0.26 macOS arm64 archive.
BLOOD = {
    "LICENSE": "b1fe69afe2f6fe0884efc8936dab69bbdf3a319b3828a965ee1304fbd6a60021",
    "THIRD-PARTY-NOTICES.md": "0920dac6e3c806e9d752e8ce3a78fa1b67db77ad0dd921880f85cd349963d9d5",
    "UNICODE-LICENSE.txt": "e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96",
}

README = """blood-dav {label} for {target}
https://github.com/blood-labs/blood-dav/commit/{commit}

Built with Blood 0.0.26 for local WebDAV testing. Use disposable files.
Run ./blood-dav --memory --port 0 and use the printed loopback URL.
Stop with Ctrl-C. Memory mode loses all data on exit.

This is unencrypted HTTP on 127.0.0.1. Other local processes can connect.
With no options the current directory is writable. For disk tests use a
dedicated temporary directory under exclusive control of one process.
Use --read-only to reject client writes. Startup can replay the recovery
journal. Use --persist-locks on disk to keep live locks across restarts.
Use --browse for HTML listings. Add --upload to let writable accounts
create files in the browser. Request logs are off by default.
Use --log-compact for method and status only, or --log to include file
names and timing on stderr. Keep logs private.

Use --omit-etags to test a client without HTTP or WebDAV ETags. The server
still checks conditional writes. Modification dates can repeat within a
second, so use an unconditional GET and compare bytes after an edit.

Use --prefix /dav to serve files at /dav/ and --quota BYTES to limit
total file bytes per root. Temporary uploads can use extra space.
PUT accepts X-OC-Mtime in Unix seconds. See the client guide for details.
https://github.com/blood-labs/blood-dav/blob/{commit}/docs/clients.md

Accounts share a root unless you configure BLOOD_DAV_USER_ROOTS. Private
IPv4 access requires authentication and experimental HTTPS. Use isolated
test networks only. On a TLS identity error, check the certificate and key.
For P-256 on macOS use named curve parameters. See the setup guide at
https://github.com/blood-labs/blood-dav/blob/{commit}/docs/authentication.md

Check files with shasum -a 256 -c SHA256SUMS or sha256sum -c SHA256SUMS.
The notices directory contains upstream licenses for their respective components.
"""


def notices(tmp):
    root = Path(shutil.which("blood")).resolve().parent
    common = {}
    for name, sha in BLOOD.items():
        path = root / name
        if linux.digest(path) != sha:
            raise RuntimeError(f"Unexpected Blood notice {path}")
        common["notices/blood/" + name] = path.read_bytes()
    share = tmp / "notices" / "usr/share"
    linux.unpack("notices", tmp / "notices")
    static = {
        "notices/musl.txt": (tmp / "arm64/usr/share/doc/musl-dev/copyright").read_bytes(),
        "notices/gcc-runtime.txt": (share / "doc/gcc-14-base/copyright").read_bytes(),
        "notices/GPL-3.txt": (share / "common-licenses/GPL-3").read_bytes(),
    }
    return common, static


def bundle(tmp, binary, target, commit, licenses, preview):
    name = f"blood-dav-{preview or commit[:12]}-{target}"
    label = f"{preview} experimental developer preview" if preview else "development snapshot"
    archive = tmp / f"{name}.tar.gz"
    files = dict(licenses)
    files["blood-dav"] = binary.read_bytes()
    files["README.txt"] = README.format(label=label, target=target, commit=commit).encode()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {path}\n" for path, data in sorted(files.items())
    ).encode()
    # No local names, filesystem metadata, current time or gzip filename.
    with archive.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for path, data in sorted(files.items()):
                item = tarfile.TarInfo(f"{name}/{path}")
                item.mode = 0o755 if path == "blood-dav" else 0o644
                item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
    with tarfile.open(archive) as tar:
        tar.extractall(tmp, filter="data")
    for path, data in files.items():
        if (tmp / name / path).read_bytes() != data:
            raise RuntimeError(f"Unpacked file mismatch for {path}")
    return archive, tmp / name / "blood-dav"


def check_host(binary, src, tmp, version):
    print(linux.output("file", binary), flush=True)
    links = linux.output("otool", "-L", binary)
    print(links, flush=True)
    if linux.output("lipo", "-archs", binary) != "arm64":
        raise RuntimeError("Expected an Apple Silicon executable")
    if [line.split()[0] for line in links.splitlines()[1:]] != ["/usr/lib/libSystem.B.dylib"]:
        raise RuntimeError("Unexpected macOS dependencies")
    sp.run(["codesign", "--verify", binary], check=True)
    if linux.output(binary, "--version") != f"blood-dav {version}":
        raise RuntimeError("Packaged macOS version does not match package.blood")
    env = dict(os.environ, TMPDIR=str(tmp))
    env.pop("BLOOD_DAV_AUTH", None)
    for suite in ("loopback", "request_log", "browse", "browser_upload", "transport", "bodies", "files", "generated", "quota", "partial_uploads", "auth", "user_roots", "cors", "bind", "prop_client", "locks", "persistent_locks", "creation_dates", "prefer", "collection_sync", "aliases", "tls"):
        sp.run([sys.executable, "-B", src / f"tests/{suite}.py", binary],
               cwd=tmp, env=env, check=True, timeout=120)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD", help="committed revision to package")
    parser.add_argument("--preview", action="store_true", help="label packages with the project version")
    args = parser.parse_args()
    with linux.checkout(args.ref) as (tmp, src, out):
        commit = out.name
        version = linux.project_version(src)
        preview = f"v{version}" if args.preview else None
        if preview and ("-" in version or not (src / "LICENSE").is_file()):
            raise ValueError("A preview requires a numeric release version and a project LICENSE")
        linux.build(tmp, src, out)
        host = tmp / "blood-dav"
        sp.run(["blood", "--frozen", "build", "--offline", "--release", "-o", host],
               cwd=src, check=True)
        common, static = notices(tmp)
        # Older snapshots predate the project's license. Only use the selected revision.
        license_file = src / "LICENSE"
        if license_file.is_file():
            common["LICENSE"] = license_file.read_bytes()
        mac, exe = bundle(tmp, host, "macos-arm64", commit, common, preview)
        check_host(exe, src, tmp, version)
        archives = [mac]
        for cpu in linux.TARGETS.values():
            target = f"{cpu}-linux-musl"
            binary = out / f"blood-dav-{target}"
            archive, exe = bundle(tmp, binary, target, commit, common | static, preview)
            # The VM receives the exact bytes unpacked from this archive.
            shutil.copy(exe, binary)
            archives.append(archive)
        linux.test(tmp, src, out)
        destination = linux.ROOT / "build" / ("previews" if preview else "snapshots") / commit
        destination.mkdir(parents=True, exist_ok=True)
        with (destination / "SHA256SUMS").open("w") as manifest:
            for archive in sorted(archives):
                shutil.copyfile(archive, destination / archive.name)
                print(linux.digest(archive), archive.name, sep="  ", file=manifest)
                print(archive.name, archive.stat().st_size, "bytes")
        print(destination)


if __name__ == "__main__":
    main()
