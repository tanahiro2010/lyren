#!/usr/bin/env python3
"""Compare control and candidate programs: output, instructions and paired wall time.

Usage: harness.py OUT RUNS [--control SHA] [--candidate SHA] [--runner NAME]
OUT/{control,candidate}/cases/NAME are executables, OUT/SIDE/stdin/NAME their input.
"A/A" runs a second copy of the control program in the same rounds.
"""
import argparse, glob, hashlib, json, os, platform, random, shutil, statistics
import subprocess, sys, time

p = argparse.ArgumentParser()
p.add_argument("out")
p.add_argument("runs", type=int)
p.add_argument("--control", default="?")
p.add_argument("--candidate", default="?")
p.add_argument("--runner", default=platform.platform())
a = p.parse_args()
out = os.path.abspath(a.out)
ARMS = ("control", "aa", "candidate")


def load():
    return [round(x, 2) for x in os.getloadavg()]


def run(arm, case, prefix=()):
    side = "control" if arm == "aa" else arm
    exe = f"{out}/{arm}/cases/{case}"
    stdin = f"{out}/{side}/stdin/{case}"
    with open(stdin if os.path.exists(stdin) else os.devnull, "rb") as input_:
        start = time.perf_counter_ns()
        done = subprocess.run([*prefix, exe], stdin=input_, capture_output=True, timeout=600)
        wall = time.perf_counter_ns() - start
    return (done.returncode, done.stdout), wall


def instructions(arm, case):
    if not shutil.which("valgrind"):
        return None
    d = f"{out}/cachegrind"
    os.makedirs(d, exist_ok=True)
    base = f"{d}/{case}.{arm}"
    got, _ = run(arm, case, ("valgrind", "--tool=cachegrind", "--cache-sim=no",
                             "--trace-children=yes", f"--log-file={base}.%p.log",
                             f"--cachegrind-out-file={base}.%p.out"))
    if got != expected[case]:
        sys.exit(f"{case} {arm}: the output changed under valgrind")
    totals = [int(line.split()[1]) for f in glob.glob(f"{base}.*.out")
              for line in open(f) if line.startswith("summary:")]
    if not totals:
        sys.exit(f"{case} {arm}: no cachegrind summary")
    return sum(totals)


def interval(ratios):
    rng = random.Random(0)
    medians = sorted(statistics.median(rng.choices(ratios, k=len(ratios)))
                     for _ in range(10000))
    return statistics.median(ratios), medians[249], medians[9749]


cases = sorted(os.listdir(f"{out}/control/cases"))
if not cases or cases != sorted(os.listdir(f"{out}/candidate/cases")):
    sys.exit("control and candidate need the same, non-empty set of cases")
shutil.copytree(f"{out}/control", f"{out}/aa", dirs_exist_ok=True)
# One processor for every measured program, where the system allows it.
if hasattr(os, "sched_setaffinity"):
    os.sched_setaffinity(0, {max(os.sched_getaffinity(0))})

expected, results, failed = {}, {}, []
for case in cases:
    first = {arm: run(arm, case)[0] for arm in ARMS}
    expected[case] = first["control"]
    if first["candidate"] != first["control"] or first["aa"] != first["control"]:
        failed.append(case)
        with open(f"{out}/{case}.diff.md", "w") as f:
            f.write("".join(f"## {arm}: status {s}\n```\n{o[-4000:].decode(errors='replace')}\n```\n"
                            for arm, (s, o) in first.items()))
        continue
    before = load()
    walls = {arm: [] for arm in ARMS}
    orders = [(x, y, z) for x in ARMS for y in ARMS for z in ARMS if len({x, y, z}) == 3]
    for i in range(a.runs):
        for arm in orders[i % len(orders)]:
            got, wall = run(arm, case)
            if got != expected[case]:
                sys.exit(f"{case} {arm}: the output changed between runs")
            walls[arm].append(wall)
    results[case] = {
        "status": expected[case][0],
        "output_sha256": hashlib.sha256(expected[case][1]).hexdigest(),
        "load_before": before,
        "load_after": load(),
        "instructions": {arm: instructions(arm, case) for arm in ARMS},
        "wall_ns": walls,
        "ratio": {arm: interval([x / y for x, y in zip(walls[arm], walls["control"])])
                  for arm in ("candidate", "aa")},
    }


def ratio(x, y):
    return f"{x / y:.4f}" if x else "n/a"


lines = [f"## perf-bench on {a.runner}", "",
         f"control `{a.control[:12]}`, candidate `{a.candidate[:12]}`, {a.runs} paired rounds, "
         f"{os.cpu_count()} CPUs, {platform.machine()}", "",
         "| case | Ir control | Ir candidate | Ir new/base | Ir A/A | wall median ms (control) "
         "| wall new/base [95% CI] | wall A/A [95% CI] | load before → after |",
         "|---|---|---|---|---|---|---|---|---|"]
for case, r in results.items():
    ir = r["instructions"]
    fmt = lambda t: f"{t[0]:.3f} [{t[1]:.3f}, {t[2]:.3f}]"
    lines.append(
        f"| {case} | {ir['control'] or 'n/a'} | {ir['candidate'] or 'n/a'} "
        f"| {ratio(ir['candidate'], ir['control'])} | {ratio(ir['aa'], ir['control'])} "
        f"| {statistics.median(r['wall_ns']['control']) / 1e6:.2f} "
        f"| {fmt(r['ratio']['candidate'])} | {fmt(r['ratio']['aa'])} "
        f"| {r['load_before'][0]} → {r['load_after'][0]} |")
lines += ["", "Output and exit status: " +
          (f"**differ** in {', '.join(failed)}" if failed else "equal in every case")]
text = "\n".join(lines) + "\n"
open(f"{out}/summary.md", "w").write(text)
json.dump({"control": a.control, "candidate": a.candidate, "runner": a.runner,
           "runs": a.runs, "cases": results, "differ": failed},
          open(f"{out}/results.json", "w"))
print(text)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(text)
if failed:
    sys.exit(1)
