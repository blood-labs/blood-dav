"""Compare one file on disk with zero and 1,000 neighboring property records."""
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

import ci
import paired


SIBLINGS = 1000
TARGET = "/target"
FIRST, SECOND = b"a" * 4096, b"b" * 4096
METRICS = ("create_ms", "read_ms", "edit_ms", "stale_ms", "restart_ms", "delete_ms", "cpu_ms")
DATE = b'<propfind xmlns="DAV:"><prop><creationdate/></prop></propfind>'


def check_process(row, count):
    ci.require(row["requests"] == count and row["exit"] == 0 and not row["forced_stop"]
               and row["port_released"], "incomplete process or unexpected request count")
    row["result"] = "ok"


def populate(binary, root, row):
    # Typed PUTs create stored properties even on v0.5.0. Never time this as CRUD.
    with paired.server(binary, root, row) as client:
        for i in range(SIBLINGS):
            client.request("PUT", f"/seed-{i}", str(i).encode(), (201,),
                           **{"Content-Type": "text/plain"})
    check_process(row, SIBLINGS + 1)


def created(client, required):
    _, body, _ = client.request("PROPFIND", TARGET, DATE, (207,), Depth="0",
                                **{"Content-Type": "application/xml"})
    tree = ET.fromstring(body)
    ci.require(tree.findtext(ci.DAV + "response/" + ci.DAV + "href") == TARGET, "wrong PROPFIND target")
    if required:
        for group in tree.iter(ci.DAV + "propstat"):
            if group.findtext(ci.DAV + "status", "").split()[1:2] == ["200"]:
                stamp = group.findtext(ci.DAV + "prop/" + ci.DAV + "creationdate")
                if stamp:
                    return stamp
        raise ValueError("missing creation date")


def read(client, expected):
    _, contents, tag = client.request("GET", TARGET, expected=(200,))
    ci.require(contents == expected, "target bytes differ")
    ci.require(tag and tag.startswith('"') and tag.endswith('"'), "missing strong ETag")
    return tag


def trial(binary, root, row, dates):
    first = row["first"] = {}
    second = row["second"] = {}
    with paired.server(binary, root, first) as client:
        start = ci.CLOCK()
        client.request("PUT", TARGET, FIRST, (201,), **{"If-None-Match": "*"})
        row["create_ms"] = ci.ms(start)
        start = ci.CLOCK()
        old = read(client, FIRST)
        row["read_ms"] = ci.ms(start)
        stamp = created(client, dates)
        start = ci.CLOCK()
        client.request("PUT", TARGET, SECOND, (204,), **{"If-Match": old})
        row["edit_ms"] = ci.ms(start)
        current = read(client, SECOND)
        ci.require(current != old, "same-size overwrite retained stale validator")
        start = ci.CLOCK()
        client.request("PUT", TARGET, FIRST, (412,), **{"If-Match": old})
        row["stale_ms"] = ci.ms(start)
        ci.require(read(client, SECOND) == current, "failed edit changed validator")

    with paired.server(binary, root, second) as client:
        row["restart_ms"] = second["ready_ms"]
        tag = read(client, SECOND)
        ci.require(created(client, dates) == stamp, "creation date changed after edit or restart")
        start = ci.CLOCK()
        client.request("DELETE", TARGET, expected=(204,), **{"If-Match": tag})
        row["delete_ms"] = ci.ms(start)
        client.request("GET", TARGET, expected=(404,))

    ci.require(not (root / TARGET[1:]).exists(), "target remains on disk")
    check_process(first, 8)
    check_process(second, 5)
    row["cpu_ms"] = round(first["cpu_ms"] + second["cpu_ms"], 5)
    row["result"] = "ok"


def growth(samples, key):
    return [round(p["large"][key] - p["empty"][key], 5) for p in samples]


def compare(reference, candidate, key):
    """Flag frequent, material cost increases after adjusting for the empty root."""
    base = growth(reference, key)
    extra = [round(c - r, 5) for c, r in zip(growth(candidate, key), base, strict=True)]
    hits = 0
    for ref, cur, delta in zip(reference, candidate, extra):
        large = ref["large"][key]
        if cur["large"][key] > large * 1.25 and delta > large * .25:
            hits += 1
    return dict(extra_growth_ms=ci.summary(extra), hits=hits,
                review=len(extra) >= 12 and 4 * hits >= 3 * len(extra))


def summarize(samples, cycles):
    for rows in samples.values():
        ci.require(len(rows) == cycles, "missing large-root trials")
        for pair in rows:
            ci.require(all(pair[size]["result"] == "ok" for size in ("empty", "large")),
                       "incomplete root pair")
    result = {}
    for name, rows in samples.items():
        stats = result[name] = {}
        for size in ("empty", "large"):
            stats[size] = {k: ci.summary([r[size][k] for r in rows]) for k in METRICS}
        stats["growth_ms"] = {k: ci.summary(growth(rows, k)) for k in METRICS}
        if name != "candidate":
            stats["candidate_vs_reference"] = {k: compare(rows, samples["candidate"], k) for k in METRICS}
    return result


def table(summary, cycles):
    print(f"### Single file · {cycles} pairs · median ms with 0 / {SIBLINGS} neighbors\n")
    print("| Build | Create | Read | Edit | Stale | Restart | Delete | Server CPU |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, values in summary.items():
        cells = [f"{values['empty'][k]['p50']:.3f} / {values['large'][k]['p50']:.3f}" for k in METRICS]
        print("|", name, "|", " | ".join(cells), "|")
    for name, values in summary.items():
        for key, item in values.get("candidate_vs_reference", {}).items():
            if item["review"]:
                print(f"\nReview {key} versus {name}. Extra cost in {item['hits']}/{cycles} pairs.")


def benchmark(args, binaries, report):
    report["workload"] = dict(storage="disk", neighbors=[0, SIBLINGS], seed_type="text/plain",
                              target_bytes=len(FIRST), connections="close", auth="none")
    seed = report["seed_processes"] = {}
    samples = report["samples"] = {name: [] for name in binaries}
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent, prefix="roots-") as tmp:
        base = Path(tmp)
        for name, binary in binaries.items():
            for size in ("empty", "large"):
                (base / name / size).mkdir(parents=True)
            seed[name] = {}
            populate(binary, base / name / "large", seed[name])
        for cycle, order in enumerate(report["order"]):
            sizes = ["large", "empty"] if cycle % 2 else ["empty", "large"]
            for name in order:
                pair = {"order": sizes}
                samples[name].append(pair)
                for size in sizes:
                    pair[size] = {"result": "failed"}
                    trial(binaries[name], base / name / size, pair[size], name != "v0.5.0")
        for name in binaries:
            for i in range(SIBLINGS):
                seed_file = base / name / "large" / f"seed-{i}"
                ci.require(seed_file.read_bytes() == str(i).encode(), "neighbor bytes changed")
    ci.require(not base.exists(), "large-root fixture still exists")
    report["neighbors_verified"] = True
    report["summary"] = summarize(samples, args.cycles)
    table(report["summary"], args.cycles)


if __name__ == "__main__":
    sys.exit(paired.run(__doc__, benchmark))
