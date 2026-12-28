#!/usr/bin/env python3
"""Local scheduler for the Experiment B GPU campaign on Vast.ai (stdlib + the vastai/ssh CLIs), adapted from
Experiment A's scheduler. It never rents an instance and never sends Test data.

Roles and caps come from ``configs/campaign.toml``. An instance is registered by hand after setup with its
role (``add-instance ID HOST PORT ROLE``); the scheduler then

* writes the instance deadline (Vast start time + role cap) to ``_queue/deadline_utc`` on the instance; the
  trainer's epoch guard refuses an epoch that would end (with its export/download tail) after it;
* every ~45 s: polls task markers, starts the role's next task, downloads a finished task in the background
  (``local_fetch_task.sh``) and marks it COMPLETED only when every archive and SHA256SUMS check passed;
* every 2 min: updates spent cost (``dph_total`` x uptime) and the worst-case projection (spent + every live
  instance to its deadline), reads the credit every 5 min, and writes ``_queue/control.json`` to every live
  instance: ``allow_new_epoch`` false when the projection exceeds the guard or would leave less than the Test
  reserve of credit; ``allow_refit`` false for both SFT instances as soon as one of them cannot or did not
  complete its refit (owner rule: both refit or neither);
* destroys an instance only when its role has no task left and nothing is undownloaded (then confirms on Vast);
* raises an ALERT (never an automatic destroy with artifacts on the instance) when an instance passes its
  cap by 15 minutes.

State: ``data/phase3/experiment_b/campaign/state.json`` (not versioned). The laptop must stay awake: the epoch
guard still enforces the caps while it sleeps, but nothing is downloaded or released.

Usage: scheduler.py init | add-instance ID HOST PORT ROLE | run | status
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "experiments/experiment_b"
STATE = ROOT / "data/phase3/experiment_b/campaign/state.json"
LOG = STATE.parent / "scheduler.log"
REMOTE = "/workspace/bei/experiments"
QUEUE = f"{REMOTE}/outputs/experiment_b/_queue"
POLL_S, COST_S, CREDIT_S, SYNC_S = 45, 120, 300, 1800
OVERRUN_ALERT_MIN = 15
SFT = ("B05", "B06")


def campaign() -> dict:
    return tomllib.loads((EXP / "configs/campaign.toml").read_text(encoding="utf-8"))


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


def sh(cmd: list[str], timeout: int = 60, stdin: str | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=stdin)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def ssh(inst: dict, command: str, timeout: int = 40, stdin: str | None = None) -> tuple[int, str]:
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
        stdin,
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
    c = campaign()
    tasks = {}
    for role, r in c["roles"].items():
        for k, tid in enumerate(r.get("tasks", [])):
            tasks[tid] = {
                "id": tid,
                "role": role,
                "order": k,
                "status": "READY",
                "instance": None,
                "started": None,
                "phase": None,
                "ended": None,
                "failure": None,
                "fetch_pid": None,
                "attempts": 0,
            }
    user = vast_json(["show", "user"]) or {}
    save(
        {
            "created": iso(),
            "credit_start": user.get("credit"),
            "tasks": tasks,
            "instances": {},
            "spent_usd": 0.0,
            "projected_usd": 0.0,
            "alerts": [],
            "allow_new_epoch": True,
            "allow_refit": True,
            "reason": "",
        }
    )
    log(f"init: credit {user.get('credit')}, {len(tasks)} tasks")


def cmd_add_instance(iid: str, host: str, port: str, role: str) -> None:
    state = load()
    c = campaign()
    if role not in c["roles"]:
        sys.exit(f"unknown role {role}")
    info = next((i for i in (vast_json(["show", "instances"]) or []) if str(i["id"]) == iid), None)
    if info is None:
        sys.exit(f"instance {iid} not found on Vast")
    price = float(info.get("dph_total") or 0)
    if price > float(c["budget"]["max_price_usd_per_hour"]):
        sys.exit(f"instance price {price:.3f} > max {c['budget']['max_price_usd_per_hour']}: destroy it")
    cap_h = float(c["roles"][role]["cap_hours"])
    if cap_h <= 0:
        sys.exit("role has no cap (spare): set its cap_hours from the replacement reserve first")
    start = float(info["start_date"])
    inst = {
        "id": iid,
        "host": host,
        "port": int(port),
        "role": role,
        "dph": price,
        "created": start,
        "deadline": start + 3600 * cap_h,
        "current": None,
        "destroyed": None,
        "cost_usd": 0.0,
    }
    code, out = ssh(inst, f"mkdir -p {QUEUE} && echo {iso(inst['deadline'])} > {QUEUE}/deadline_utc")
    if code != 0:
        sys.exit(f"could not write the deadline on the instance: {out[:200]}")
    state["instances"][iid] = inst
    save(state)
    log(f"instance {iid} ({role}) registered: {price:.3f} $/h, deadline {iso(inst['deadline'])}")


# ------------------------------------------------------------------------------------------------ loop
def start_task(inst: dict, task: dict) -> None:
    cmd = f"cd {REMOTE}/experiment_b/vast && tmux new-session -d -s {task['id']} 'bash 03_run_task.sh {task['id']}'"
    code, out = ssh(inst, cmd)
    if code != 0:
        log(f"could not start {task['id']} on {inst['id']}: {out[:200]}")
        return
    task.update(status="RUNNING", instance=inst["id"], started=now(), phase="STARTING")
    task["attempts"] += 1
    inst["current"] = task["id"]
    log(f"START {task['id']} on {inst['id']}")


def poll_running(state: dict, inst: dict) -> None:
    task = state["tasks"][inst["current"]]
    code, out = ssh(
        inst,
        f"cd {QUEUE} && cat {task['id']}.phase 2>/dev/null; test -f {task['id']}.done && "
        f"echo __DONE__ && cat {task['id']}.done",
    )
    if code != 0:
        inst["unreachable"] = inst.get("unreachable", 0) + 1
        if inst["unreachable"] in (3, 10, 30):
            log(f"WARN {inst['id']} unreachable x{inst['unreachable']}; task keeps running")
        return
    inst["unreachable"] = 0
    lines = out.splitlines()
    if lines:
        task["phase"] = lines[0].split()[0]
    if "__DONE__" in lines:
        done = "\n".join(lines[lines.index("__DONE__") + 1 :])
        inst["current"] = None
        if "exit=0" in done:
            task.update(status="DOWNLOADING", ended=now())
            p = subprocess.Popen(
                ["bash", str(EXP / "vast/local_fetch_task.sh"), inst["host"], str(inst["port"]), task["id"]],
                stdout=open(STATE.parent / f"fetch_{task['id']}.log", "w"),
                stderr=subprocess.STDOUT,
            )
            task["fetch_pid"] = p.pid
            log(f"DONE {task['id']} on {inst['id']}; downloading (pid {p.pid})")
        else:
            task.update(status="FAILED", ended=now(), failure=done[:300])
            log(f"FAILED {task['id']} on {inst['id']}: {done[:200]}; instance kept for inspection")


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    st = Path(f"/proc/{pid}/stat")
    return st.exists() and st.read_text().split()[2] != "Z"


def advance_downloads(state: dict) -> None:
    for task in state["tasks"].values():
        if task["status"] == "DOWNLOADING" and not pid_alive(task["fetch_pid"]):
            text = (STATE.parent / f"fetch_{task['id']}.log").read_text()
            if "TASK FETCHED" in text:
                task["status"] = "COMPLETED"
                log(f"COMPLETED {task['id']}: run and artifacts downloaded, all checksums OK")
            else:
                task.update(status="FAILED", failure="download/checksum failed (instance kept)")
                log(f"FAILED download {task['id']}; instance NOT released")


def refit_status(state: dict) -> None:
    """Owner rule: both SFT runs refit or neither. As soon as one SFT run decides no refit or fails its refit,
    refit is refused for the other through the control file."""
    if not state["allow_refit"]:
        return
    for inst in state["instances"].values():
        if inst["destroyed"] or inst["role"] not in ("gpu1_qwen_sft", "gpu2_vit5"):
            continue
        code, out = ssh(
            inst,
            "cd /workspace/bei/experiments/outputs/experiment_b && "
            "for f in B0[56]_*/run_*-full/metrics/refit_decision.json "
            "B0[56]_*/run_*-full/metrics/training_summary_refit.json; "
            'do [ -f "$f" ] && echo "$f" && cat "$f"; done; true',
            timeout=30,
        )
        if code != 0:
            continue
        if '"refit": false' in out or '"completed": false' in out:
            state["allow_refit"] = False
            state["reason"] = f"refit not possible on {inst['id']} ({inst['role']}): both SFT runs keep inner-train"
            log(f"REFIT OFF for both SFT runs: {state['reason']}")
    for t in SFT:
        if state["tasks"].get(t, {}).get("status") == "FAILED":
            state["allow_refit"] = False
            state["reason"] = f"{t} failed: both SFT runs keep inner-train"


def update_cost(state: dict) -> None:
    c = campaign()["budget"]
    live = {str(i["id"]): i for i in (vast_json(["show", "instances"]) or [])}
    remaining = 0.0
    for inst in state["instances"].values():
        if inst["destroyed"]:
            continue
        info = live.get(inst["id"])
        if info and info.get("start_date"):
            inst["cost_usd"] = round((now() - float(info["start_date"])) / 3600 * float(info["dph_total"]), 4)
        remaining += max(0.0, inst["deadline"] - now()) / 3600 * float(inst["dph"])
        if now() > inst["deadline"] + 60 * OVERRUN_ALERT_MIN and not inst.get("overrun_alerted"):
            inst["overrun_alerted"] = True
            log(
                f"ALERT {inst['id']} is {int((now() - inst['deadline']) / 60)} min past its cap: owner decides "
                "(artifacts first, then destroy)"
            )
    state["spent_usd"] = round(sum(i["cost_usd"] for i in state["instances"].values()), 4)
    state["projected_usd"] = round(state["spent_usd"] + remaining, 4)
    credit = state.get("credit")
    credit_left_after = None if credit is None else float(credit) - remaining
    allow = state["projected_usd"] <= float(c["guard_usd"]) and (
        credit_left_after is None or credit_left_after >= float(c["test_reserve_usd"])
    )
    if allow != state["allow_new_epoch"]:
        state["allow_new_epoch"] = allow
        log(
            f"{'ALERT no new epochs' if not allow else 'epochs allowed again'}: projected {state['projected_usd']:.2f} "
            f"(guard {c['guard_usd']}), credit {credit}"
        )


def push_control(state: dict) -> None:
    body = json.dumps(
        {
            "allow_new_epoch": state["allow_new_epoch"],
            "allow_refit": state["allow_refit"],
            "reason": state["reason"] or ("budget guard" if not state["allow_new_epoch"] else ""),
            "written_at": now(),
        }
    )
    for inst in state["instances"].values():
        if not inst["destroyed"]:
            ssh(inst, f"cat > {QUEUE}/control.json.tmp && mv {QUEUE}/control.json.tmp {QUEUE}/control.json", stdin=body)


def release(inst: dict) -> None:
    code, out = sh(["vastai", "destroy", "instance", inst["id"], "-y"], 60)
    time.sleep(5)
    if any(str(i["id"]) == inst["id"] for i in (vast_json(["show", "instances"]) or [])):
        log(f"WARN destroy {inst['id']} not confirmed yet ({out[:100]}); retry next round")
        return
    inst["destroyed"] = now()
    log(f"RELEASED {inst['id']} (confirmed gone); cost {inst['cost_usd']:.3f} USD")


def sync_checkpoints(state: dict) -> None:
    """Every ~30 min: copy the selected checkpoints of running B05/B06 runs to the laptop (background)."""
    for inst in state["instances"].values():
        task = state["tasks"].get(inst["current"] or "")
        if inst["destroyed"] or not task or task["id"] not in SFT or pid_alive(inst.get("sync_pid")):
            continue
        logf = open(STATE.parent / f"sync_{task['id']}.log", "a")
        p = subprocess.Popen(["bash", str(EXP / "vast/local_sync_checkpoints.sh"), inst["host"], str(inst["port"]),
                              task["id"]], stdout=logf, stderr=subprocess.STDOUT)
        inst["sync_pid"] = p.pid


def write_status(state: dict) -> None:
    lines = [
        f"{iso()} spent {state['spent_usd']:.3f} projected {state['projected_usd']:.3f} credit "
        f"{state.get('credit')} new_epochs={state['allow_new_epoch']} refit={state['allow_refit']}"
    ]
    for t in state["tasks"].values():
        lines.append(f"  {t['id']} {t['status']:11s} inst={t['instance'] or '-'} phase={t['phase'] or '-'}")
    for i in state["instances"].values():
        lines.append(
            f"  inst {i['id']} {i['role']} {'DESTROYED' if i['destroyed'] else 'live'} cost={i['cost_usd']:.3f} "
            f"deadline={iso(i['deadline'])}"
        )
    (STATE.parent / "status.txt").write_text("\n".join(lines) + "\n")


def cmd_run() -> None:
    last_cost = last_credit = 0.0
    last_sync = now()
    log("scheduler loop started")
    while True:
        state = load()
        for inst in state["instances"].values():
            if not inst["destroyed"] and inst["current"]:
                poll_running(state, inst)
        advance_downloads(state)
        if now() - last_credit > CREDIT_S:
            state["credit"] = (vast_json(["show", "user"]) or {}).get("credit")
            last_credit = now()
        if now() - last_cost > COST_S:
            update_cost(state)
            refit_status(state)
            push_control(state)
            last_cost = now()
        if now() - last_sync > SYNC_S:
            sync_checkpoints(state)
            last_sync = now()
        for inst in state["instances"].values():
            if inst["destroyed"] or inst["current"]:
                continue
            ready = sorted(
                (t for t in state["tasks"].values() if t["role"] == inst["role"] and t["status"] == "READY"),
                key=lambda t: t["order"],
            )
            if ready and state["allow_new_epoch"]:
                if not inst.get("setup_ok"):  # environment + models installed and verified (setup.log)
                    code, out = ssh(inst, "grep -c SETUP_OK /workspace/setup.log || true")
                    inst["setup_ok"] = code == 0 and out.strip().startswith("1")
                    if not inst["setup_ok"]:
                        continue
                    log(f"instance {inst['id']} setup OK")
                start_task(inst, ready[0])
                continue
            mine = [t for t in state["tasks"].values() if t["role"] == inst["role"]]
            if any(t["status"] in ("RUNNING", "DOWNLOADING", "FAILED") for t in mine):
                continue  # still running, downloading, or failed: kept for inspection / owner decision
            if all(t["status"] == "COMPLETED" for t in mine) and not pid_alive(inst.get("sync_pid")):
                release(inst)
        write_status(state)
        save(state)
        if not [i for i in state["instances"].values() if not i["destroyed"]] and state["instances"]:
            log("no live instance: scheduler stops")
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
        "add-instance": lambda: cmd_add_instance(*args[1:5]),
    }[args[0]]()
