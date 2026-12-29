"""Record the guest resources seen by a hosted Linux benchmark."""

import json
import os
import platform
import subprocess
import sys
from pathlib import Path


def describe(label, directory):
    text = subprocess.check_output(["lscpu", "--json"], text=True, env=dict(os.environ, LC_ALL="C"))
    cpu = {row["field"].strip(" :"): row["data"] for row in json.loads(text)["lscpu"]}
    fields = Path("/proc/cpuinfo").read_text().split("\n\n")[0].splitlines()
    arm = {k.strip(): v.strip() for k, _, v in (s.partition(":") for s in fields)}
    memory = next(s for s in Path("/proc/meminfo").read_text().splitlines() if s.startswith("MemTotal:"))
    fs = subprocess.check_output(["findmnt", "-no", "FSTYPE", "-T", directory], text=True).strip()
    return dict(run=os.getenv("GITHUB_RUN_ID"), commit=os.getenv("GITHUB_SHA"), runner=label,
                os=platform.freedesktop_os_release()["PRETTY_NAME"], architecture=platform.machine(),
                cpus=len(os.sched_getaffinity(0)), model=cpu.get("Model name") or arm.get("model name"),
                implementer=arm.get("CPU implementer"), part=arm.get("CPU part"),
                mem_total_kib=int(memory.split()[1]), filesystem=fs)


if __name__ == "__main__":
    label, output = sys.argv[1:]
    path = Path(output).resolve()
    report = describe(label, path.parent)
    path.write_text(json.dumps(report, indent=2) + "\n")
    model = report["model"] or report["architecture"]
    print(f"**{label}** · {report['os']} · {model} · {report['cpus']} vCPUs · "
          f"{report['mem_total_kib'] / 2**20:.2f} GiB RAM · {report['filesystem']}\n")
