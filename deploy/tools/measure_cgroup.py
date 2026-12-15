#!/usr/bin/env python3
"""Ч14: замер боевого запуска под лимитами бесплатного Render (512 МБ RAM, 0,1 CPU) без Docker.

Запускает deploy/start.sh (миграции → uvicorn backend.deploy.asgi:app) в cgroup v1 с memory.limit_in_bytes
и cpu.cfs_quota_us = 10 % одного ядра — это те же механизмы ядра, что использует `docker run --memory=512m
--cpus=0.1`. Затем по одному наборам Ч4 гоняет deploy/demo_seed.py --smoke --reset и записывает:
время старта до 200 на /api/v1/health, пик памяти процесса на каждый набор (memory.max_usage_in_bytes
сбрасывается перед набором), число срабатываний лимита (memory.failcnt), OOM, время загрузок.

Нужны root и cgroup v1 (/sys/fs/cgroup/memory, /sys/fs/cgroup/cpu). Пример:
  sudo python deploy/tools/measure_cgroup.py --app /srv/img/app --python /srv/venv/bin/python \
       --database-url 'postgresql://pulse:***@10.0.0.5:5432/pulse' --sets agency coffee mebel stroymat cosmetics
С Docker то же самое: docker run --memory=512m --memory-swap=512m --cpus=0.1 -e DATABASE_URL=… -p 10000:10000 pulse
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

CG_MEM = Path("/sys/fs/cgroup/memory")
CG_CPU = Path("/sys/fs/cgroup/cpu")


def wr(p: Path, v) -> None:
    p.write_text(str(v))


def rd(p: Path) -> int:
    return int(p.read_text().split()[0])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, help="каталог как /app в образе (backend, contracts, frontend_dist, deploy/start.sh)")
    ap.add_argument("--python", required=True, help="python из venv с боевыми зависимостями")
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--sets", nargs="+", default=["agency", "coffee"])
    ap.add_argument("--data", default=str(Path(__file__).resolve().parents[2] / "data" / "sets"))
    ap.add_argument("--mem-mb", type=int, default=512)
    ap.add_argument("--cpu", type=float, default=0.1)
    ap.add_argument("--port", type=int, default=10000)
    ap.add_argument("--name", default="pulse_ch14")
    ap.add_argument("--out", default="measure_result.json")
    ap.add_argument("--env", nargs="*", default=[], help="доп. переменные KEY=VALUE для сервиса")
    a = ap.parse_args()

    mem, cpu = CG_MEM / a.name, CG_CPU / a.name
    mem.mkdir(exist_ok=True)
    cpu.mkdir(exist_ok=True)
    limit = a.mem_mb * 1024 * 1024
    wr(mem / "memory.limit_in_bytes", limit)
    if (mem / "memory.memsw.limit_in_bytes").exists():
        wr(mem / "memory.memsw.limit_in_bytes", limit)      # без подкачки, как --memory-swap = --memory
    wr(mem / "memory.max_usage_in_bytes", 0)
    wr(cpu / "cpu.cfs_period_us", 100000)
    wr(cpu / "cpu.cfs_quota_us", int(100000 * a.cpu))

    venv_bin = str(Path(a.python).parent)
    env = {**os.environ, "PATH": f"{venv_bin}:{os.environ['PATH']}", "DATABASE_URL": a.database_url,
           "PULSE_ENV": "prod", "COOKIE_SECURE": "1", "JOB_WORKERS": "1", "MALLOC_ARENA_MAX": "2",
           "MALLOC_MMAP_THRESHOLD_": "131072", "MALLOC_TRIM_THRESHOLD_": "131072",
           "FRONTEND_DIST": f"{a.app}/frontend_dist", "CONTRACTS_DIR": f"{a.app}/contracts",
           "JWT_SECRET": os.environ.get("JWT_SECRET", "m" * 64), "PORT": str(a.port),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "LLM_PROVIDER": "none"}
    for kv in a.env:
        k, v = kv.split("=", 1)
        env[k] = v
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        if k not in dict(kv.split("=", 1) for kv in a.env):
            env.pop(k, None)

    def enter_cgroup():
        pid = str(os.getpid())
        wr(mem / "cgroup.procs", pid)
        wr(cpu / "cgroup.procs", pid)

    log = open(Path(a.out).with_suffix(".server.log"), "w")
    t0 = time.time()
    proc = subprocess.Popen(["sh", "deploy/start.sh"], cwd=a.app, env=env, stdout=log, stderr=subprocess.STDOUT,
                            preexec_fn=enter_cgroup)
    base = f"http://127.0.0.1:{a.port}"
    start_s = None
    while time.time() - t0 < 900:
        if proc.poll() is not None:
            print("сервер завершился при старте, см. лог", file=sys.stderr)
            return 1
        try:
            with urllib.request.urlopen(base + "/api/v1/health", timeout=5) as r:
                if r.status == 200:
                    start_s = time.time() - t0
                    break
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    res = {"limits": {"mem_mb": a.mem_mb, "cpu": a.cpu}, "start_s": round(start_s, 1),
           "mem_after_start_mb": round(rd(mem / "memory.usage_in_bytes") / 2**20, 1),
           "peak_start_mb": round(rd(mem / "memory.max_usage_in_bytes") / 2**20, 1), "sets": []}
    print(json.dumps(res, ensure_ascii=False), flush=True)

    # RSS процесса uvicorn (без страничного кэша, который cgroup v1 тоже считает) — выборка раз в 0,5 с
    def rss_mb() -> float:
        tot = 0
        for pid in (mem / "cgroup.procs").read_text().split():
            try:
                for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        tot += int(line.split()[1])
            except FileNotFoundError:
                pass
        return tot / 1024

    seed = str(Path(__file__).resolve().parents[1] / "demo_seed.py")
    for s in a.sets:
        wr(mem / "memory.max_usage_in_bytes", 0)
        fail0 = rd(mem / "memory.failcnt")
        peak_rss = [0.0]
        stop = threading.Event()

        def sample():
            while not stop.is_set():
                peak_rss[0] = max(peak_rss[0], rss_mb())
                time.sleep(0.5)
        th = threading.Thread(target=sample, daemon=True)
        th.start()
        t1 = time.time()
        out = Path(a.out).with_suffix(f".{s}.json")
        r = subprocess.run([sys.executable, seed, "--base", base, "--sets", s, "--data", a.data, "--smoke", "--reset",
                            "--password", "measure-pass-123", "--out", str(out)], capture_output=True, text=True)
        stop.set()
        th.join()
        alive = proc.poll() is None
        item = {"set": s, "ok": r.returncode == 0 and alive, "wall_s": round(time.time() - t1, 1),
                "peak_cgroup_mb": round(rd(mem / "memory.max_usage_in_bytes") / 2**20, 1),
                "peak_rss_mb": round(peak_rss[0], 1), "limit_hits": rd(mem / "memory.failcnt") - fail0,
                "server_alive": alive}
        oom = (mem / "memory.oom_control").read_text()
        item["oom_kill"] = next((int(l.split()[1]) for l in oom.splitlines() if l.startswith("oom_kill ")), None)
        if out.exists():
            item["seed"] = json.loads(out.read_text(encoding="utf-8"))["accounts"][0]
        if r.returncode != 0:
            item["error"] = (r.stdout + r.stderr)[-1500:]
        res["sets"].append(item)
        print(json.dumps({k: v for k, v in item.items() if k != "seed"}, ensure_ascii=False), flush=True)
        if not alive:
            break

    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(30)
    except subprocess.TimeoutExpired:
        proc.kill()
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all(x["ok"] for x in res["sets"]) else 2


if __name__ == "__main__":
    sys.exit(main())
