"""Prepare or publish a blood-dav developer preview on Apple Silicon."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
import tarfile
import tempfile
from pathlib import Path
import re
import subprocess as sp
import sys
from urllib.error import URLError
from urllib.request import urlopen

from linux.build import ROOT, digest, project_version

REPO = "blood-labs/blood-dav"
MARKETPLACE = "https://github.com/marketplace/actions/setup-blood-dav"
TARGETS = ("aarch64-linux-musl", "macos-arm64", "x86_64-linux-musl")


def pins(version):
    return {
        "package.blood": [f'version: "{version}"'],
        "main.blood": [f'priv const VERSION: str = "blood-dav {version}\\n"'],
        "action/README.md": [f"blood-dav v{version} developer preview"],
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
        if name == "action/README.md" and new:
            text = re.sub(r"(?<!setup-)" + re.escape("v" + old) + r"(?![0-9])", "v" + new, text)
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


def action_pins(tag, assets):
    """Hash exactly the archives and executables that the action will install."""
    pins = {"version": tag, "archives": {}, "binaries": {}}
    for target, path in zip(TARGETS, assets[:-1], strict=True):
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError(f"Archive exceeds action download limit for {target}")
        pins["archives"][target] = digest(path)
        # Derive both pins from the verified archive without unpacking paths.
        member = f"blood-dav-{tag}-{target}/blood-dav"
        with tarfile.open(path, "r:gz") as archive:
            entries = [item for item in archive if item.name == member]
            if len(entries) != 1 or not entries[0].isfile() or not 0 < entries[0].size <= 8 * 1024 * 1024:
                raise ValueError(f"Expected one executable for {target}")
            with archive.extractfile(entries[0]) as binary:
                pins["binaries"][target] = hashlib.file_digest(binary, "sha256").hexdigest()

    return json.dumps(pins, indent=2) + "\n"


def release_commit(source, tag, data):
    """Use a private index so publication never changes the maintainer's checkout."""
    import os
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))

        def git(*args, stdin=None):
            return sp.check_output(["git", *args], cwd=ROOT, text=True, env=env, input=stdin).strip()

        git("read-tree", source)
        blob = git("hash-object", "-w", "--stdin", stdin=data)
        git("update-index", "--add", "--cacheinfo", "100644", blob, "action/pins.json")
        tree = git("write-tree")
        commit = git("commit-tree", tree, "-p", source, "-m", f"Pin verified {tag} archives and executables")
        if git("diff", "--name-only", source, commit) != "action/pins.json":
            raise ValueError("Only the generated action pins may change")
        return commit


def verify_upload(release, commit, assets):
    """Refuse publication unless GitHub staged the exact files for the pin commit."""
    expected = {p.name: "sha256:" + digest(p) for p in assets}
    actual = {a["name"]: a["digest"] for a in release["assets"]}
    if (not release["draft"] or release["prerelease"] or release["target_commitish"] != commit
            or actual != expected or len(release["assets"]) != len(expected)):
        raise ValueError("Unexpected release draft or asset digests")


def output(*args):
    return sp.check_output(args, cwd=ROOT, text=True).strip()


def check_source(commit, tag):
    if output("git", "status", "--porcelain") or output("git", "rev-parse", "HEAD") != commit:
        raise ValueError("Release from a clean, unchanged checkout")
    if output("gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha") != commit:
        raise ValueError("Release only the current upstream main commit")
    if output("git", "ls-remote", "--tags", f"https://github.com/{REPO}.git", f"refs/tags/{tag}"):
        raise ValueError(f"{tag} already exists")


class Listing(HTMLParser):
    """Read the public Latest label and source link, ignoring embedded page data."""

    def __init__(self):
        super().__init__()
        self.previous = self.latest = None
        self.source = False
        self.skip = False

    def handle_starttag(self, name, attrs):
        if name in ("script", "style"):
            self.skip = True
        if name == "a" and dict(attrs).get("href") in (f"/{REPO}", f"https://github.com/{REPO}"):
            self.source = True

    def handle_endtag(self, name):
        if name in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        text = data.strip()
        if text and not self.skip:
            if text == "Latest" and self.latest is None:
                self.latest = self.previous
            self.previous = text


def marketplace(tag):
    """Safe to repeat after publication. Never recreate a release to fix a listing."""
    if not re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", tag):
        raise ValueError("Expected a release tag such as v0.7.2")
    page = Listing()
    try:
        with urlopen(MARKETPLACE, timeout=20) as response:
            page.feed(response.read().decode())
        page.close()
    except (URLError, TimeoutError) as error:
        raise SystemExit(f"Could not verify {MARKETPLACE} ({error}). Retry only the marketplace check.") from error
    if page.latest != tag or not page.source:
        raise SystemExit(f"Expected {REPO} {tag} as Latest at {MARKETPLACE}. Check the public listing.")
    print(f"Verified {REPO} {tag} as Latest at {MARKETPLACE}")


def marketplace_step(tag):
    # The release API does not expose the Marketplace checkbox.
    print(f"Release published. Marketplace verification pending for {tag}.")
    print(f"Edit https://github.com/{REPO}/releases/edit/{tag}")
    print("Select Publish this Action to the GitHub Marketplace, choose Testing and update the release.")
    print(f"Verify with python3 scripts/preview.py marketplace {tag}. Do not rerun publish.")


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
    data = action_pins(tag, assets)
    pinned = release_commit(commit, tag, data)
    # Keep the pin commit reachable for draft creation and the follow-up merge.
    check_source(commit, tag)
    branch = f"refs/heads/release/{tag}"
    sp.run(["git", "push", f"--force-with-lease={branch}:", f"https://github.com/{REPO}.git",
            f"{pinned}:{branch}"], cwd=ROOT, check=True)
    sp.run(["gh", "release", "create", tag, "--repo", REPO, "--target", pinned,
            "--draft", "--notes-file", notes, "--title", f"blood-dav {tag} · Experimental developer preview",
            *assets], cwd=ROOT, check=True)
    release_id = output("gh", "release", "view", tag, "--repo", REPO, "--json", "databaseId", "--jq", ".databaseId")
    endpoint = f"repos/{REPO}/releases/{int(release_id)}"
    draft = json.loads(output("gh", "api", endpoint))
    verify_upload(draft, pinned, assets)
    if draft["tag_name"] != tag or action_pins(tag, verified_assets(assets[0].parent, tag)) != data:
        raise ValueError("Release tag or packaged files changed")
    check_source(commit, tag)
    print(output("gh", "api", "--method", "PATCH", endpoint, "-F", "draft=false", "--jq", ".html_url"))
    marketplace_step(tag)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("check")
    commands.add_parser("bump").add_argument("version")
    commands.add_parser("publish").add_argument("tag")
    commands.add_parser("marketplace", help="verify an existing public listing").add_argument("tag")
    args = parser.parse_args()
    if args.command == "publish":
        publish(args.tag)
    elif args.command == "marketplace":
        marketplace(args.tag)
    else:
        print(versions(args.version if args.command == "bump" else None))
