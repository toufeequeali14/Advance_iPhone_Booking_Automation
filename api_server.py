import asyncio, csv, json, os, re, signal, subprocess, sys, time
from pathlib import Path
from typing import Literal, Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).parent
REPORTS = ROOT / "reports"
LOGS, PDFS, SHOTS = REPORTS / "logs", REPORTS / "pdf", REPORTS / "screenshots"
for d in (LOGS, PDFS, SHOTS):
    d.mkdir(parents=True, exist_ok=True)

# Log format: [2026-10-06 15:01:18] [task_001] [INFO] message
# Step markers: "STEP 1: Navigate to Product Page". Columns are built from these.
LINE_RX = re.compile(r"^\[([^\]]+)\] \[([^\]]+)\] \[(\w+)\]")
STEP_RX = re.compile(r"STEP\s+(\d+)\s*:\s*(.+)")
ORDER_RX = re.compile(r"\bW\d{8,}\b")
# Shown as columns before any task starts. Names found in the logs override these.
DEFAULT_STEPS = [
    "Navigate to Product Page", "Select Color", "Select Storage", "Select Trade-In Option",
    "Select AppleCare Option", "Click Add to Bag Button", "Proceed to Checkout (Bag -> Checkout)",
    "Guest Checkout",
]
BAD = ("ERROR", "CRITICAL")

app = FastAPI(title="AOS dashboard")
proc: Optional[subprocess.Popen] = None


def tail(p: Path, n=256_000) -> str:
    with p.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - n))
        return f.read().decode("utf-8", errors="replace")


def files_for(folder: Path, task_id: str):
    return sorted(
        (f.name for f in folder.iterdir() if f.is_file() and task_id in f.name),
        reverse=True,
    )


def summarize(p: Path, run_active: bool) -> dict:
    lines = [l for l in tail(p).splitlines() if l.strip()]
    names, cur, level, errs = {}, 0, "", []
    for l in lines:
        m = LINE_RX.match(l)
        if m:
            level = m.group(3).upper()
            if level in BAD:
                errs.append(l)
        st = STEP_RX.search(l)
        if st:
            n = int(st.group(1))
            names[n] = st.group(2).strip()
            cur = max(cur, n)
    order = next((m.group(0) for l in reversed(lines) if (m := ORDER_RX.search(l))), None)
    active = run_active or (time.time() - p.stat().st_mtime) < 30
    reason = errs[-1][-160:] if errs else ""
    if order:
        status = "success"
    elif not lines:
        status = "waiting"
    elif level in BAD:
        status = "failed"
    elif active:
        status = "running"
    else:
        status, reason = "failed", reason or "ended without an order number"
    return {
        "id": p.stem, "status": status, "cur": cur, "names": names, "order": order,
        "last": lines[-1][-160:], "reason": reason, "errors": len(errs),
        "pdfs": files_for(PDFS, p.stem), "shots": files_for(SHOTS, p.stem),
    }


@app.get("/api/tasks")
def tasks():
    active = bool(proc and proc.poll() is None)
    items = [summarize(p, active) for p in sorted(LOGS.rglob("*.log")) if p.stem.startswith("task_")]
    total = max([t["cur"] for t in items] + [len(DEFAULT_STEPS)])
    names = {}
    for t in items:
        names.update(t["names"])
    for t in items:
        cur = t.pop("cur")
        t.pop("names")
        t["cells"] = [
            "ok" if t["status"] == "success" or n < cur
            else {"running": "cur", "failed": "bad"}.get(t["status"], "ok") if n == cur
            else "pen"
            for n in range(1, total + 1)
        ]
    default = lambda n: DEFAULT_STEPS[n - 1] if n <= len(DEFAULT_STEPS) else f"Step {n}"
    return {"steps": [names.get(n) or default(n) for n in range(1, total + 1)], "tasks": items, "running": active}


@app.get("/api/tasks/{task_id}/logs")
def task_logs(task_id: str, lines: int = 400):
    for p in LOGS.rglob(f"{task_id}.log"):
        return {"lines": tail(p).splitlines()[-lines:]}
    raise HTTPException(404, "no log for that task")


@app.get("/api/system")
def system_logs(lines: int = 300):
    out = []
    for p in LOGS.rglob("*.log"):
        if not p.stem.startswith("task_"):
            out += [f"[{p.stem}] {l}" for l in tail(p).splitlines()[-lines:]]
    return {"lines": out[-lines:]}


@app.get("/api/stream")
async def stream(task: Optional[str] = None):
    async def gen():
        pos = {p: p.stat().st_size for p in LOGS.rglob("*.log")}
        beat = 0
        while True:
            for p in list(LOGS.rglob("*.log")):
                if task and p.stem != task:
                    continue
                try:
                    size, start = p.stat().st_size, pos.get(p, 0)
                except OSError:
                    continue
                if size < start:
                    start = 0
                if size > start:
                    with p.open("rb") as f:
                        f.seek(start)
                        data = f.read()
                    pos[p] = start + len(data)
                    for line in data.decode("utf-8", errors="replace").splitlines():
                        if line.strip():
                            yield f"data: {json.dumps({'task': p.stem, 'line': line})}\n\n"
            beat += 1
            if beat % 30 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def read_rows(name: str):
    p = ROOT / name
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as f:
        return [r for r in csv.reader(f) if r and not r[0].lstrip().startswith("#")]


@app.get("/api/resources")
def resources():
    cards = read_rows("cards.csv")
    proxies = read_rows("proxies.csv")
    addrs = read_rows("addresses.csv")
    def last4(r):
        digits = re.sub(r"\D", "", r[0].split(":")[0])
        return digits[-4:]
    return {
        "cards": [last4(r) for r in cards],
        "proxies": [r[0].split(":")[0] for r in proxies],
        "addresses": [" ".join(r[:2]) for r in addrs],
    }


@app.get("/api/options")
def options():
    try:
        # Side-effect-free module: importing automation.py here would open
        # global_run.log in this process and block deleting it on Windows.
        from product_registry import PRODUCT_REGISTRY
        return {"products": [{"key": k, "name": v["name"]} for k, v in PRODUCT_REGISTRY.items()]}
    except Exception as e:
        return {"products": [], "error": f"Could not load PRODUCT_REGISTRY from product_registry.py: {e}"}


@app.get("/api/files")
def files():
    def ls(d): return sorted((f.name for f in d.iterdir() if f.is_file()), reverse=True)
    return {"pdf": ls(PDFS), "screenshots": ls(SHOTS)}


class RunConfig(BaseModel):
    product: str
    task_count: int
    proxy_mode: Literal["none", "dedicated", "rotating"] = "dedicated"
    card_mode: Literal["per_task", "single"] = "per_task"
    address_mode: Literal["per_task", "single"] = "per_task"
    headless: bool = False


def run_active() -> bool:
    return bool(proc and proc.poll() is None)


@app.post("/api/start")
def start(cfg: RunConfig):
    global proc
    if run_active():
        raise HTTPException(409, "a run is already active")
    try:
        from product_registry import PRODUCT_REGISTRY
    except Exception as e:
        raise HTTPException(500, f"Could not load product_registry.py: {e}")
    if cfg.product not in PRODUCT_REGISTRY:
        raise HTTPException(400, f"unknown product '{cfg.product}'")
    (ROOT / "run_config.json").write_text(cfg.model_dump_json(indent=2))
    kw = {"cwd": ROOT}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen([sys.executable, "headless_runner.py"], **kw)
    return {"pid": proc.pid, "product": cfg.product, "name": PRODUCT_REGISTRY[cfg.product]["name"], "tasks": cfg.task_count}


@app.post("/api/stop")
def stop():
    global proc
    if not proc or proc.poll() is not None:
        return {"stopped": False}
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)])
    else:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    return {"stopped": True}


UPLOAD_NAMES = {"proxies": "proxies.csv", "cards": "cards.csv", "addresses": "addresses.csv"}


@app.post("/api/upload/{kind}")
async def upload(kind: str, request: Request):
    if kind not in UPLOAD_NAMES:
        raise HTTPException(404, "unknown file type")
    data = await request.body()
    if not data or len(data) > 5_000_000:
        raise HTTPException(400, "file is empty or larger than 5 MB")
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise HTTPException(400, "file must be UTF-8 text")
    rows = [l for l in text.split("\n") if l.strip() and not l.lstrip().startswith("#")]
    if not rows:
        raise HTTPException(400, "file has no data rows")
    (ROOT / UPLOAD_NAMES[kind]).write_text(text, encoding="utf-8")
    return {"saved_as": UPLOAD_NAMES[kind], "rows": len(rows)}


def _remove(f: Path) -> bool:
    """Delete a file. On Windows a file held open by another process raises
    PermissionError (WinError 32); for .log files, truncate in place instead."""
    try:
        f.unlink()
        return True
    except PermissionError:
        if f.suffix.lower() == ".log":
            try:
                with f.open("w"):
                    pass
                return True
            except OSError:
                pass
        return False
    except FileNotFoundError:
        return True


@app.post("/api/clear/{what}")
def clear(what: str):
    targets = {"logs": LOGS, "pdf": PDFS, "screenshots": SHOTS}
    names = list(targets) if what == "all" else [what]
    if any(n not in targets for n in names):
        raise HTTPException(404, "unknown target")
    if "logs" in names and run_active():
        raise HTTPException(409, "stop the run before clearing logs")
    removed, skipped = 0, []
    for n in names:
        for f in targets[n].rglob("*"):
            if f.is_file():
                if _remove(f):
                    removed += 1
                else:
                    skipped.append(f.name)
    return {"removed": removed, "skipped": skipped}


app.mount("/files", StaticFiles(directory=REPORTS), name="files")


@app.get("/")
def index():
    return FileResponse(ROOT / "frontend" / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)