"""Apply project policy to the pinned compiler's lint and test reports."""
import json
from pathlib import Path
import subprocess
import sys


def report(compiler, *args):
    run = subprocess.run([*compiler, "--json", *args], stdout=subprocess.PIPE)
    if run.returncode:
        subprocess.run([*compiler, *args])
        raise SystemExit(run.returncode)
    return json.loads(run.stdout)


def main(compiler):
    # Blood 0.0.26 returns success for advice-only findings.
    lint = report(compiler, "lint", "--dead")
    if lint["count"] or lint["dead"]["dead_count"]:
        subprocess.run([*compiler, "lint", "--dead"])
        raise SystemExit("Resolve all Blood findings, including advisories.")

    tests = report(compiler, "test", "--list")
    if not tests["ok"] or not tests["choices"]:
        raise SystemExit("Expected Blood to discover native tests.")
    paths = {test["path"] for test in tests["choices"]}
    suffix = "_tests.blood"
    misplaced = sorted(path for path in paths
                       if not path.endswith(suffix) or not Path(path[:-len(suffix)] + ".blood").is_file())
    if misplaced:
        raise SystemExit("Move native tests into sibling *_tests.blood files in\n" +
                         "\n".join(misplaced))
    print(f"Blood lint clean. Checked locations of {len(tests['choices'])} tests.")


if __name__ == "__main__":
    main(sys.argv[1:] or ["blood"])
