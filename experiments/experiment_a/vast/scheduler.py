#!/usr/bin/env python3
"""Lightweight local scheduler for the Experiment A finalization on Vast.ai (stdlib + vastai/ssh CLIs).

One shared queue; instances are registered by hand after setup (``add-instance``). Every ~45 s the loop:

* reads each instance's ``_queue/<NB>.phase`` / ``.done`` markers, training progress and GPU utilisation;
* when a task finishes: downloads it in the background (``local_fetch_task.sh``), then verifies the artifact
  locally on CPU (``verify-artifact``); COMPLETED only after both pass;
* gives a free instance the next READY task right away (longest first, cache-aware), even while its previous
  task is still downloading (different files, nothing is deleted on the instance);
* destroys an instance only when it has no running task, nothing un-downloaded or unverified, and no eligible
  task (a short, logged hold is allowed for an instance that will run the Test generation after the freeze);
* tracks cost (Vast ``dph_total`` × uptime, every 2 min) and credit (every 5 min); projected cost over the
  guard stops new assignments (never running ones) and is logged as an ALERT.

It never rents an instance and never sends Test data. State: ``data/phase3/experiment_a/campaign/state.json``
(not versioned). The scheduler runs on the laptop: if the laptop sleeps, training on Vast continues but nothing
is downloaded or released until it resumes (instances keep billing).

Usage: scheduler.py init | add-instance ID HOST PORT [--tags phobert,gliner,manual] | run | status | hold ID MIN
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "experiments/experiment_a"
STATE = ROOT / "data/phase3/experiment_a/campaign/state.json"
LOG = STATE.parent / "scheduler.log"
REMOTE = "/workspace/bei/experiments"
BUDGET_USD = 5.0
GUARD_USD = 4.3  # projected cost above this: no new task starts (leaves room to save artifacts and release)
POLL_S, COST_S, CREDIT_S = 45, 120, 300
HOLD_MAX_MIN = 30
# Measured on 2026-12-24 (training wall time incl. gpu_smoke and evaluation) + export/verify estimate.
TASKS = [
    {"id": "A06", "nb": "A06_gliner_finetuned", "est_min": 50, "prio": 1, "cache": "gliner"},
    {"id": "A01", "nb": "A01_bilstm_crf", "est_min": 32, "prio": 2, "cache": None},
    {"id": "A03", "nb": "A03_phobert_crf", "est_min": 12, "prio": 3, "cache": "phobert"},
    {"id": "A04", "nb": "A04_xlmr_softmax", "est_min": 6, "prio": 4, "cache": None},
    {"id": "A02", "nb": "A02_phobert_softmax", "est_min": 4, "prio": 5, "cache": "phobert"},
]


def now() -> float:
    return time.time()


def iso(t: float | None = None) -> str:
    return datetime.fromtimestamp(t or now(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg: str) -> None:
    line = f"{iso()} {msg}"
    print(line, flush=True)
    with LOG.open("a") as h:
        h.write(line + "\n")


def load() -> dict:
    return json.loads(STATE.read_text())


def save(state: dict) -> None:
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    tmp.replace(STATE)


def sh(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def ssh(inst: dict, command: str, timeout: int = 40) -> tuple[int, str]:
    return sh(
        [
            "ssh",
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "ConnectTimeout=15",
            "-o",
            "LogLevel=ERROR",
            "-o",
            "BatchMode=yes",
            "-p",
            str(inst["port"]),
            f"root@{inst['host']}",
            command,
        ],
        timeout,
    )


def vast_json(args: list[str]) -> object | None:
    code, out = sh(["vastai", *args, "--raw"], 60)
    if code != 0:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


# ------------------------------------------------------------------------------------------------ setup
def cmd_init() -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if STATE.exists():
        sys.exit(f"state exists: {STATE}")
    tasks = {
        t["id"]: {
            **t,
            "status": "READY",
            "instance": None,
            "started": None,
            "phase": None,
            "ended": None,
            "failure": None,
            "fetch_pid": None,
            "verify_pid": None,
            "attempts": 0,
        }
        for t in TASKS
    }
    user = vast_json(["show", "user"]) or {}
    save(
        {
            "created": iso(),
            "budget_usd": BUDGET_USD,
            "credit_start": user.get("credit"),
            "tasks": tasks,
            "instances": {},
            "spent_usd": 0.0,
            "alerts": [],
            "assign_paused": False,
        }
    )
    log(f"init: credit {user.get('credit')}, {len(tasks)} tasks")


def cmd_add_instance(iid: str, host: str, port: str, tags: str = "") -> None:
    state = load()
    info = next((i for i in (vast_json(["show", "instances"]) or []) if str(i["id"]) == iid), None)
    if info is None:
        sys.exit(f"instance {iid} not found on Vast")
    state["instances"][iid] = {
        "id": iid,
        "host": host,
        "port": int(port),
        "tags": [t for t in tags.split(",") if t],
        "dph": info.get("dph_total"),
        "created": info.get("start_date"),
        "current": None,
        "destroyed": None,
        "cost_usd": 0.0,
        "hold_until": None,
        "busy_since": None,
        "idle_s": 0.0,
        "last_seen": None,
    }
    save(state)
    log(f"instance {iid} registered ({host}:{port}, {info.get('dph_total'):.3f} $/h, tags {tags})")


def cmd_hold(iid: str, minutes: str) -> None:
    state = load()
    m = min(float(minutes), HOLD_MAX_MIN)
    state["instances"][iid]["hold_until"] = now() + 60 * m
    save(state)
    log(f"hold {iid} for {m:.0f} min (reason: wait for freeze/Test generation; re-check at expiry)")


# ------------------------------------------------------------------------------------------------ loop
def start_task(state: dict, inst: dict, task: dict) -> None:
    cmd = (
        f"cd {REMOTE}/experiment_a/vast && tmux new-session -d -s {task['id']} "
        f"'bash 03_run_experiment.sh {task['nb']} --seed 2 --export'"
    )
    code, out = ssh(inst, cmd)
    if code != 0:
        log(f"could not start {task['id']} on {inst['id']}: {out[:200]}")
        return
    task.update(status="RUNNING", instance=inst["id"], started=now(), phase="STARTING")
    task["attempts"] += 1
    inst["current"], inst["busy_since"] = task["id"], now()
    log(f"START {task['id']} on {inst['id']} (est {task['est_min']} min)")


def pick(state: dict, inst: dict) -> dict | None:
    ready = [t for t in state["tasks"].values() if t["status"] == "READY"]
    if not ready:
        return None
    return sorted(ready, key=lambda t: (t["cache"] not in inst["tags"] if t["cache"] else True, t["prio"]))[0]


def poll_running(state: dict, inst: dict) -> None:
    task = state["tasks"][inst["current"]]
    code, out = ssh(
        inst,
        f"cd {REMOTE}/outputs/experiment_a/_queue && cat {task['nb']}.phase 2>/dev/null; "
        f"test -f {task['nb']}.done && echo __DONE__ && cat {task['nb']}.done; "
        "nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits | head -1",
    )
    if code != 0:
        inst["unreachable"] = inst.get("unreachable", 0) + 1
        if inst["unreachable"] in (3, 10, 30):
            log(f"WARN instance {inst['id']} unreachable x{inst['unreachable']} ({out[:120]}); task keeps running")
        return
    inst["unreachable"], inst["last_seen"] = 0, now()
    lines = out.splitlines()
    if lines:
        task["phase"] = lines[0].split()[0]
    task["gpu"] = lines[-1] if lines else None
    elapsed = (now() - task["started"]) / 60
    if elapsed > 1.5 * task["est_min"] and not task.get("overrun_logged"):
        task["overrun_logged"] = True
        log(f"WARN {task['id']} at {elapsed:.0f} min > 1.5x estimate ({task['est_min']}); check log, no auto-kill")
    if "__DONE__" in lines:
        done = "\n".join(lines[lines.index("__DONE__") + 1 :])
        inst["current"] = None
        if "exit=0" in done:
            task.update(status="DOWNLOADING", ended=now())
            p = subprocess.Popen(
                ["bash", str(EXP / "vast/local_fetch_task.sh"), inst["host"], str(inst["port"]), task["nb"]],
                stdout=open(STATE.parent / f"fetch_{task['id']}.log", "w"),
                stderr=subprocess.STDOUT,
            )
            task["fetch_pid"] = p.pid
            log(f"DONE {task['id']} on {inst['id']} after {elapsed:.0f} min; downloading (pid {p.pid})")
        else:
            task.update(status="FAILED", ended=now(), failure=done[:300])
            log(f"FAILED {task['id']} on {inst['id']}: {done[:200]}; instance kept for inspection")


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    code, _ = sh(["kill", "-0", str(pid)], 5)
    if code != 0:
        return False
    st = Path(f"/proc/{pid}/stat")
    return st.exists() and st.read_text().split()[2] != "Z"


def advance_downloads(state: dict, procs: dict) -> None:
    for task in state["tasks"].values():
        if task["status"] == "DOWNLOADING" and not pid_alive(task["fetch_pid"]):
            p = procs.pop(task["fetch_pid"], None)
            if p is not None:
                p.wait()
            text = (STATE.parent / f"fetch_{task['id']}.log").read_text()
            if "TASK FETCHED" not in text:
                task.update(status="FAILED", failure="download/checksum failed (instance kept)")
                log(f"FAILED download {task['id']}: see fetch_{task['id']}.log; instance NOT released")
                continue
            res = json.loads(text[text.index("{") : text.rindex("}") + 1])
            task["artifact_dir"], task["run_dir"] = res.get("artifact_dir"), res["run_dir"]
            if any(t["status"] == "VERIFYING" for t in state["tasks"].values()):
                task["status"] = "DOWNLOADED"  # one CPU verification at a time
                continue
            start_verify(task)
        elif task["status"] == "DOWNLOADED" and not any(t["status"] == "VERIFYING" for t in state["tasks"].values()):
            start_verify(task)
        elif task["status"] == "VERIFYING" and not pid_alive(task["verify_pid"]):
            text = (STATE.parent / f"verify_{task['id']}.log").read_text()
            if '"passed": true' in text:
                task["status"] = "COMPLETED"
                log(f"COMPLETED {task['id']}: artifact downloaded, checksums OK, CPU reload verified")
            else:
                task.update(status="FAILED", failure="local reload verification failed (instance kept)")
                log(f"FAILED verification {task['id']}: see verify_{task['id']}.log")


def start_verify(task: dict) -> None:
    p = subprocess.Popen(
        [
            "uv",
            "run",
            "--locked",
            "--extra",
            "cpu",
            "se363-exp-a",
            "verify-artifact",
            task["artifact_dir"],
            "--device",
            "cpu",
            "--tolerance-f1",
            "0.002",
            "--run-dir",
            task["run_dir"],
        ],
        cwd=EXP,
        stdout=open(STATE.parent / f"verify_{task['id']}.log", "w"),
        stderr=subprocess.STDOUT,
        env={**os.environ, "OMP_NUM_THREADS": "12"},
    )
    task.update(status="VERIFYING", verify_pid=p.pid)
    log(f"VERIFY {task['id']} locally on CPU (pid {p.pid})")


def unsafe_to_release(state: dict, iid: str) -> list[str]:
    return [
        t["id"] for t in state["tasks"].values() if t["instance"] == iid and t["status"] not in ("COMPLETED", "READY")
    ]


def release(state: dict, inst: dict) -> None:
    code, out = sh(["vastai", "destroy", "instance", inst["id"], "-y"], 60)
    time.sleep(5)
    alive = any(str(i["id"]) == inst["id"] for i in (vast_json(["show", "instances"]) or []))
    if alive:
        log(f"WARN destroy {inst['id']} not confirmed yet ({out[:100]}); retry next round")
        return
    inst["destroyed"] = now()
    log(f"RELEASED {inst['id']} (confirmed gone on Vast); cost so far {inst['cost_usd']:.3f} USD")


def update_cost(state: dict) -> None:
    live = {str(i["id"]): i for i in (vast_json(["show", "instances"]) or [])}
    for inst in state["instances"].values():
        if inst["destroyed"]:
            continue
        info = live.get(inst["id"])
        if info and info.get("start_date"):
            inst["cost_usd"] = round((now() - float(info["start_date"])) / 3600 * float(info["dph_total"]), 4)
    state["spent_usd"] = round(sum(i["cost_usd"] for i in state["instances"].values()), 4)
    remaining = 0.0
    live_insts = [i for i in state["instances"].values() if not i["destroyed"]]
    price = max((i["dph"] or 0.45) for i in live_insts) if live_insts else 0.45
    for t in state["tasks"].values():
        if t["status"] == "READY":
            remaining += t["est_min"] / 60 * price
        elif t["status"] == "RUNNING":
            remaining += max(0.0, t["est_min"] - (now() - t["started"]) / 60) / 60 * price
    remaining += 0.25  # artifact transfer tail + release margin
    state["projected_usd"] = round(state["spent_usd"] + remaining, 3)
    if state["projected_usd"] > GUARD_USD and not state["assign_paused"]:
        state["assign_paused"] = True
        log(f"ALERT projected {state['projected_usd']:.2f} USD > guard {GUARD_USD}: no new tasks; owner decides")


def write_status(state: dict) -> None:
    lines = [
        f"{iso()}  spent {state['spent_usd']:.3f} USD  projected {state.get('projected_usd', 0):.3f}  "
        f"credit {state.get('credit')}  paused={state['assign_paused']}"
    ]
    for t in state["tasks"].values():
        el = f"{(now() - t['started']) / 60:5.1f}m" if t["started"] and t["status"] == "RUNNING" else "     -"
        lines.append(
            f"  {t['id']:4s} {t['status']:11s} inst={t['instance'] or '-':9s} phase={t['phase'] or '-':13s}"
            f" elapsed={el} est={t['est_min']}m gpu={t.get('gpu') or '-'}"
        )
    for i in state["instances"].values():
        lines.append(
            f"  inst {i['id']} {'DESTROYED' if i['destroyed'] else 'live':9s} current={i['current'] or '-':4s}"
            f" cost={i['cost_usd']:.3f} tags={','.join(i['tags'])}"
        )
    (STATE.parent / "status.txt").write_text("\n".join(lines) + "\n")


def cmd_run() -> None:
    procs: dict = {}
    last_cost = last_credit = 0.0
    log("scheduler loop started")
    while True:
        state = load()
        for inst in state["instances"].values():
            if inst["destroyed"]:
                continue
            if inst["current"]:
                poll_running(state, inst)
        advance_downloads(state, procs)
        for inst in state["instances"].values():
            if inst["destroyed"] or inst["current"] or "manual" in inst["tags"]:
                continue  # "manual": the A08/Test-generation instance, driven and released by hand
            task = None if state["assign_paused"] else pick(state, inst)
            if task:
                start_task(state, inst, task)
                continue
            if unsafe_to_release(state, inst["id"]):
                continue  # artifacts of this instance not yet safe locally
            if inst["hold_until"] and now() < inst["hold_until"]:
                continue
            if "keep" in inst["tags"]:
                continue  # next role decided by hand (e.g. becomes the Qwen instance)
            release(state, inst)
        if now() - last_cost > COST_S:
            update_cost(state)
            last_cost = now()
        if now() - last_credit > CREDIT_S:
            state["credit"] = (vast_json(["show", "user"]) or {}).get("credit")
            last_credit = now()
        write_status(state)
        save(state)
        live = [i for i in state["instances"].values() if not i["destroyed"]]
        if not live and all(t["status"] in ("COMPLETED", "FAILED") for t in state["tasks"].values()):
            log("all tasks settled and no live instance: scheduler stops")
            return
        time.sleep(POLL_S)


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    {
        "init": lambda: cmd_init(),
        "run": lambda: cmd_run(),
        "status": lambda: print((STATE.parent / "status.txt").read_text()),
        "add-instance": lambda: cmd_add_instance(*args[1:4], *(args[5:6] if len(args) > 5 else [""])),
        "hold": lambda: cmd_hold(args[1], args[2]),
    }[args[0]]()
