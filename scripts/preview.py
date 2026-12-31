"""Prepare or publish a blood-dav developer preview on Apple Silicon."""
import argparse
import json
import tempfile
from pathlib import Path
import re
import subprocess as sp
import sys

from linux.build import ROOT, digest, project_version

REPO = "blood-labs/blood-dav"
TARGETS = ("aarch64-linux-musl", "macos-arm64", "x86_64-linux-musl")


def pins(version):
    return {
        "package.blood": [f'version: "{version}"'],
        "main.blood": [f'priv const VERSION: str = "blood-dav {version}\\n"'],
        "README.md": [f"[Download v{version}](https://github.com/{REPO}/releases/tag/v{version})",
                      f"version=v{version}\n"],
    }


def versions(new=None):
    """Edit only active pins. Benchmark and compatibility records keep their original versions."""
    old = project_version(ROOT)
    changes = {}
    for name, values in pins(old).items():
        path = ROOT / name
        text = path.read_text()
        for value, replacement in zip(values, pins(new or old)[name]):
            if text.count(value) != 1:
                raise ValueError(f"Expected exactly one {old} pin for {value.strip()} in {name}")
            text = text.replace(value, replacement)
        changes[path] = text
    if new:
        if not re.fullmatch(r"0\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", new):
            raise ValueError("Expected a numeric 0.x.y preview")
        _, minor, patch = map(int, old.split("."))
        if new not in (f"0.{minor}.{patch+1}", f"0.{minor+1}.0"):
            raise ValueError("Choose the next patch or minor preview")
        for path, text in changes.items():
            path.write_text(text)
    return new or old


def verified_assets(folder, tag):
    archives = [folder / f"blood-dav-{tag}-{target}.tar.gz" for target in TARGETS]
    manifest = folder / "SHA256SUMS"
    expected = "".join(f"{digest(path)}  {path.name}\n" for path in archives)
    if manifest.read_text() != expected:
        raise ValueError("Expected a matching SHA256SUMS entry for each of the three archives")
    return [*archives, manifest]


def pin_action():
    """Pin the already published server. Archive hashes only exist after packaging."""
    tag = f"v{versions()}"
    with tempfile.TemporaryDirectory() as tmp:
        sp.run(["gh", "release", "download", tag, "--repo", REPO, "--dir", tmp], check=True)
        assets = verified_assets(Path(tmp), tag)
        pins = {"version": tag, "archives": {target: digest(path)
                for target, path in zip(TARGETS, assets[:-1], strict=True)}}

    path = ROOT / "action" / "pins.json"
    guide = ROOT / "action" / "README.md"
    previous = json.loads(path.read_text())["version"]
    guide.write_text(guide.read_text().replace(previous, tag))
    path.write_text(json.dumps(pins, indent=2) + "\n")
    print(f"Review action/pins.json and action/README.md, then run the action checks for setup-{tag}.")


def output(*args):
    return sp.check_output(args, cwd=ROOT, text=True).strip()


def check_source(commit, tag):
    if output("git", "status", "--porcelain") or output("git", "rev-parse", "HEAD") != commit:
        raise ValueError("Release from a clean, unchanged checkout")
    if output("gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha") != commit:
        raise ValueError("Release only the current upstream main commit")
    if output("git", "ls-remote", "--tags", f"https://github.com/{REPO}.git", f"refs/tags/{tag}"):
        raise ValueError(f"{tag} already exists")


def publish(tag):
    if tag != f"v{versions()}":
        raise ValueError("Requested tag does not match the source version")
    commit = output("git", "rev-parse", "HEAD")
    notes = ROOT / "docs" / "releases" / f"{tag}.md"
    if not notes.read_text().strip():
        raise ValueError("Missing release notes")
    check_source(commit, tag)
    sp.run(["blood", "pkg", "fetch"], cwd=ROOT, check=True)
    check_source(commit, tag)
    for target in ("check", "check-release"):
        sp.run(["make", "BLOOD=blood --frozen", "BLOOD_OFFLINE=1", target], cwd=ROOT, check=True)
    sp.run([sys.executable, "scripts/package.py", "--preview", "--ref", commit], cwd=ROOT, check=True)
    assets = verified_assets(ROOT / "build" / "previews" / commit, tag)
    # Builds take minutes. Refuse a moved main or a competing tag before the first GitHub write.
    check_source(commit, tag)
    sp.run(["gh", "release", "create", tag, "--repo", REPO, "--target", commit,
            "--prerelease", "--latest=false", "--notes-file", notes,
            "--title", f"blood-dav {tag} · Experimental developer preview", *assets], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("check")
    commands.add_parser("pin-action")
    commands.add_parser("bump").add_argument("version")
    commands.add_parser("publish").add_argument("tag")
    args = parser.parse_args()
    if args.command == "publish":
        publish(args.tag)
    elif args.command == "pin-action":
        pin_action()
    else:
        print(versions(args.version if args.command == "bump" else None))
