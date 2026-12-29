"""Cross-build a committed revision on Apple Silicon, optionally test it in Linux."""
import argparse
import contextlib
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = ROOT / "build" / "linux"
CACHE = OUTPUT / "downloads"
TARGETS = {"arm64": "aarch64", "amd64": "x86_64"}
VFKIT = "https://github.com/crc-org/vfkit/releases/download/v0.6.4/vfkit"
VFKIT_SHA = "0ed83fc8ca7aa708598835480dba1362406aa7cd1dab3b27464eb76327d9652d"


def output(*args):
    return sp.check_output(args, text=True, cwd=ROOT).strip()


def project_version(src):
    matches = re.findall(r'^\s*version:\s*"([^"]+)"\s*$', (src / "package.blood").read_text(), re.M)
    if len(matches) != 1 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", matches[0]):
        raise ValueError("Expected one project version in package.blood")
    return matches[0]


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def fetch(url, sha):
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=CACHE) as tmp:
            sp.run(["curl", "-fsSL", "--retry", "3", "--max-time", "180",
                    "--proto", "=https", "-o", tmp.name, url], check=True)
            if digest(Path(tmp.name)) != sha:
                raise ValueError(f"Download checksum mismatch for {url}")
            shutil.copyfile(tmp.name, path)
    if digest(path) != sha:
        raise ValueError(f"Cache checksum mismatch for {path}")
    return path


def unpack(group, directory):
    directory.mkdir()
    for line in (HERE / "debian.lock").read_text().splitlines():
        target, sha, suffix, *entries = line.split()
        if target != group:
            continue
        archive = fetch("https://deb.debian.org/debian/" + suffix, sha)
        # Only extract package contents. Never run a .deb installation script.
        data = sp.check_output(["/usr/bin/tar", "-xOf", archive, "data.tar.xz"])
        if archive.name.startswith("linux-image-"):
            entries = ["./boot/vmlinuz-*"]
        elif archive.name.startswith("qemu-user_"):
            entries = ["./usr/bin/qemu-x86_64"]
        sp.run(["/usr/bin/tar", "-xJf", "-", "-C", directory, *entries],
               input=data, check=True)


def linker(tmp):
    lld = shutil.which("ld.lld")
    if not lld:
        sysroot = Path(output("rustc", "--print", "sysroot"))
        lld = sysroot / "lib/rustlib/aarch64-apple-darwin/bin/rust-lld"
    exe = tmp / "ld.lld"
    exe.symlink_to(lld)
    print(output(exe, "--version"), flush=True)
    return exe


def build(tmp, src, out):
    if not output("blood", "--version").startswith("blood 0.0.26 "):
        raise RuntimeError("Use the pinned Blood 0.0.26 toolchain")
    lld = linker(tmp)
    for arch, cpu in TARGETS.items():
        sysroot = tmp / arch
        unpack(arch, sysroot)
        lib = sysroot / "usr/lib"
        for name in ("crtbeginT.o", "crtend.o", "libgcc.a", "libgcc_eh.a"):
            (lib / f"{cpu}-linux-musl" / name).symlink_to(
                lib / f"gcc/{cpu}-linux-gnu/14" / name)
        env = dict(os.environ, BLOOD_MUSL_SYSROOT=str(sysroot), BLOOD_DIRECT_LD="0",
                   BLOOD_LD=str(lld), PATH=f"{tmp}:{os.environ['PATH']}")
        binary = out / f"blood-dav-{cpu}-linux-musl"
        sp.run(["blood", "--frozen", "build", "--offline", "--release",
                "--target", f"{cpu}-linux-musl", "-o", binary],
               cwd=src, env=env, check=True)
        description = output("file", binary)
        print(description, digest(binary), flush=True)
        if "ELF 64-bit" not in description or "statically linked" not in description:
            raise RuntimeError(f"Expected static ELF for {cpu}")


def test(tmp, src, out):
    vfkit = fetch(VFKIT, VFKIT_SHA)
    vfkit.chmod(0o755)
    sp.run(["codesign", "-v", vfkit], check=True)
    guest = tmp / "guest"
    unpack("guest", guest)
    next((guest / "boot").glob("vmlinuz-*")).rename(tmp / "kernel")
    for directory in ("dev", "proc", "sys", "tmp", "root", "tests"):
        (guest / directory).mkdir(exist_ok=True)
    for path, target in (("bin", "usr/bin"), ("lib", "usr/lib"), ("usr/bin/sh", "busybox")):
        (guest / path).symlink_to(target)
    for script in ("init", "x86"):
        shutil.copyfile(HERE / script, guest / script)
        (guest / script).chmod(0o755)
    for cpu in TARGETS.values():
        shutil.copy(out / f"blood-dav-{cpu}-linux-musl", guest)
    (guest / "expected-version").write_text(f"blood-dav {project_version(src)}\n")
    for script in (src / "tests").glob("*.py"):
        shutil.copy(script, guest / "tests")
    paths = sp.check_output(["find", ".", "-print0"], cwd=guest)
    with (tmp / "ramfs").open("wb") as ramfs:
        sp.run(["cpio", "-0", "-o", "-H", "newc"], input=paths, stdout=ramfs,
               cwd=guest, check=True)
    # No host mounts, networking devices, SSH server or persistent guest disk.
    log = out / "guest.log"
    log.write_text("")
    sp.run([vfkit, "--cpus", "2", "--memory", "768", "--bootloader",
            "linux,kernel=kernel,initrd=ramfs,cmdline=console=hvc0 panic=1 quiet",
            "--device", f"virtio-serial,logFilePath={log}", "--device", "virtio-rng"],
           cwd=tmp, env=dict(os.environ, HOME=str(tmp), TMPDIR=str(tmp)),
           timeout=180, check=True)
    report = log.read_text()
    print(report)
    if "BLOOD LINUX PASS" not in report.splitlines():
        raise RuntimeError(f"Linux test run incomplete or failed. See {log}")


@contextlib.contextmanager
def checkout(ref):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("This recipe targets Apple Silicon hosts")
    commit = output("git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    out = OUTPUT / commit
    out.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    print("Building", commit, flush=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as work:
        tmp = Path(work)
        src = tmp / "src"
        src.mkdir()
        archive = sp.check_output(["git", "archive", commit], cwd=ROOT)
        sp.run(["tar", "-xf", "-", "-C", src], input=archive, check=True)
        yield tmp, src, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD", help="committed revision to build")
    parser.add_argument("--vm", action="store_true", help="exercise both architectures in a disposable VM")
    args = parser.parse_args()
    with checkout(args.ref) as (tmp, src, out):
        build(tmp, src, out)
        if args.vm:
            test(tmp, src, out)


if __name__ == "__main__":
    main()
