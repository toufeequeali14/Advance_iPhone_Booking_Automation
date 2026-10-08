import asyncio, csv, io, json, os, re, signal, subprocess, sys, threading, time
from pathlib import Path
from typing import Literal, Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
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
retrying: Optional[set] = None  # task ids of the current retry run (None = full run)
OLD_LOGS = REPORTS / "previous_attempts"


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
    if run_active and retrying is not None and p.stem not in retrying:
        active = False  # a retry run is going, but not for this task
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
    proxies = read_rows("proxies.csv") or read_rows("proxies.txt")
    addrs = read_rows("addresses.csv")
    def last4(r):
        digits = re.sub(r"\D", "", r[0].split(":")[0])
        return digits[-4:]
    return {
        "cards": [last4(r) for r in cards],
        "proxies": len(proxies),  # count only: proxy details are never sent to the browser
        "addresses": [" ".join(r[:2]) for r in addrs],
    }


@app.get("/api/options")
def options():
    try:
        # Side-effect-free module: importing automation.py here would open
        # global_run.log in this process and block deleting it on Windows.
        from product_registry import PRODUCT_REGISTRY
        return {"products": [{"key": k, "name": v["name"], "colors": v["colors"], "storages": v["storages"]}
                             for k, v in PRODUCT_REGISTRY.items()]}
    except Exception as e:
        return {"products": [], "error": f"Could not load PRODUCT_REGISTRY from product_registry.py: {e}"}


@app.get("/api/files")
def files():
    def ls(d): return sorted((f.name for f in d.iterdir() if f.is_file()), reverse=True)
    return {"pdf": ls(PDFS), "screenshots": ls(SHOTS)}


class RunConfig(BaseModel):
    product: str
    task_count: int
    proxy_mode: Literal["none", "single", "rotating"] = "none"
    per_browser: int = 10
    mix: Optional[list] = None
    monitor: bool = False
    monitor_interval: float = 5
    card_mode: Literal["per_task", "single"] = "per_task"
    address_mode: Literal["per_task", "single"] = "per_task"
    headless: bool = False
    retry_tasks: Optional[list] = None


class RetryIn(BaseModel):
    tasks: Optional[list] = None  # None or empty = every failed task


def run_active() -> bool:
    return bool(proc and proc.poll() is None)


def _launch(cfg: RunConfig):
    global proc
    try:
        from product_registry import PRODUCT_REGISTRY
    except Exception as e:
        raise HTTPException(500, f"Could not load product_registry.py: {e}")
    if cfg.product not in PRODUCT_REGISTRY:
        raise HTTPException(400, f"unknown product '{cfg.product}'")
    if cfg.mix:
        for r in cfg.mix:
            r["product"] = r.get("product") or cfg.product
            if r["product"] not in PRODUCT_REGISTRY:
                raise HTTPException(400, f"unknown product '{r['product']}'")
            info = PRODUCT_REGISTRY[r["product"]]
            if r.get("color") not in info["colors"]:
                raise HTTPException(400, f"color '{r.get('color')}' is not available for {info['name']}")
            if r.get("storage") not in info["storages"]:
                raise HTTPException(400, f"storage '{r.get('storage')}' is not available for {info['name']}")
            if not (1 <= int(r.get("tasks", 0)) <= 200) or not (1 <= int(r.get("quantity", 1)) <= 10):
                raise HTTPException(400, "each row needs 1-200 tasks and a quantity of 1-10")
        cfg.task_count = sum(int(r["tasks"]) for r in cfg.mix)
    cfg.monitor_interval = max(2.0, float(cfg.monitor_interval))
    (ROOT / "run_config.json").write_text(cfg.model_dump_json(indent=2))
    kw = {"cwd": ROOT}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen([sys.executable, "headless_runner.py"], **kw)
    return {"pid": proc.pid, "product": cfg.product, "name": PRODUCT_REGISTRY[cfg.product]["name"], "tasks": cfg.task_count}


@app.post("/api/start")
def start(cfg: RunConfig):
    global retrying
    if run_active():
        raise HTTPException(409, "a run is already active")
    cfg.retry_tasks = None
    retrying = None
    return _launch(cfg)


@app.post("/api/retry")
def retry(body: RetryIn):
    """Re-run failed tasks only. Each keeps its own card, address and colour."""
    global retrying
    if run_active():
        raise HTTPException(409, "a run is already active")
    cfg_file = ROOT / "run_config.json"
    if not cfg_file.exists():
        raise HTTPException(400, "there is no previous run to retry")
    cfg = RunConfig(**json.loads(cfg_file.read_text()))
    logs = {p.stem: p for p in LOGS.rglob("task_*.log")}
    failed = {i for i, p in logs.items() if summarize(p, False)["status"] == "failed"}
    ids = [t for t in (body.tasks or sorted(failed)) if t in failed]
    if not ids:
        raise HTTPException(400, "no failed tasks to retry")
    # Keep the old log for reference so the new attempt starts clean.
    OLD_LOGS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for i in ids:
        try:
            logs[i].replace(OLD_LOGS / f"{i}_{stamp}.log")
        except OSError:
            try:
                logs[i].write_text("")
            except OSError:
                pass
    cfg.retry_tasks = ids
    retrying = set(ids)
    return {**_launch(cfg), "retrying": ids}


@app.get("/api/monitor")
def monitor_status():
    f = ROOT / "monitor_status.json"
    try:
        d = json.loads(f.read_text())
    except Exception:
        return {"state": "off"}
    if d.get("state") == "monitoring" and not run_active():
        d["state"] = "stopped"
    return d


ORDERS_CSV = REPORTS / "orders.csv"


@app.get("/api/orders")
def orders():
    if not ORDERS_CSV.exists():
        return {"orders": []}
    with ORDERS_CSV.open(encoding="utf-8", newline="") as f:
        return {"orders": list(csv.DictReader(f))}


@app.get("/api/orders.csv")
def orders_csv(run: Optional[str] = None):
    """Download successful orders. ?run=<prefix of unique id> limits it to one run."""
    if not ORDERS_CSV.exists():
        raise HTTPException(404, "no successful orders yet")
    lines = ORDERS_CSV.read_text(encoding="utf-8").splitlines()
    if run:
        lines = lines[:1] + [l for l in lines[1:] if l.startswith(run)]
    return Response("\n".join(lines) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="successful_orders.csv"'})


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


# ---------- editable cards / addresses (cards.csv, addresses.csv) ----------
# Rows are edited in place by position; comment lines (#) and other rows are kept.
_file_lock = threading.Lock()


def _read_lines(name: str):
    p = ROOT / name
    if not p.exists():
        return []
    return p.read_text(encoding="utf-8-sig").replace("\r\n", "\n").split("\n")


def _write_lines(name: str, lines):
    while lines and not lines[-1].strip():
        lines.pop()
    (ROOT / name).write_text(("\n".join(lines) + "\n") if lines else "", encoding="utf-8")


def _is_data(line: str) -> bool:
    return bool(line.strip()) and not line.lstrip().startswith("#")


def _fmt_row(row) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(row)
    return buf.getvalue()


def _parse_row(line: str, colon_fallback: bool = False):
    row = next(csv.reader([line]))
    if colon_fallback and len(row) == 1 and ":" in row[0]:
        row = row[0].split(":")
    return [c.strip() for c in row]


def _table(name: str, colon_fallback: bool = False):
    lines = _read_lines(name)
    pos = [i for i, l in enumerate(lines) if _is_data(l)]
    return lines, pos, [_parse_row(lines[i], colon_fallback) for i in pos]


def _append_row(name: str, row):
    lines = _read_lines(name)
    while lines and not lines[-1].strip():
        lines.pop()
    lines.append(_fmt_row(row))
    _write_lines(name, lines)


def _replace_row(name: str, i: int, row):
    lines, pos, _ = _table(name)
    if not 0 <= i < len(pos):
        raise HTTPException(404, "no such row")
    lines[pos[i]] = _fmt_row(row)
    _write_lines(name, lines)


def _delete_row(name: str, i: int):
    lines, pos, _ = _table(name)
    if not 0 <= i < len(pos):
        raise HTTPException(404, "no such row")
    lines.pop(pos[i])
    _write_lines(name, lines)


def _digits(s) -> str:
    return re.sub(r"\D", "", s or "")


def _norm_expiry(s: str) -> str:
    d = _digits(s)
    if len(d) == 4:
        mm, yy = d[:2], d[2:]
    elif len(d) == 6:
        mm, yy = d[:2], d[4:]
    else:
        raise HTTPException(400, "Expiry must look like MM/YY, for example 12/28")
    if not 1 <= int(mm) <= 12:
        raise HTTPException(400, "Expiry month must be between 01 and 12")
    return f"{mm}/{yy}"


class CardIn(BaseModel):
    number: str = ""
    expiry: str = ""
    cvv: str = ""
    name: str = ""


class AddressIn(BaseModel):
    firstName: str = ""
    lastName: str = ""
    street: str = ""
    street2: str = ""
    email: str = ""
    mobilePhone: str = ""
    isBusinessAddress: bool = False


def _card_row(c: CardIn, old=None):
    number, cvv = _digits(c.number), _digits(c.cvv)
    if old is not None:  # editing: blank number / CVV keeps the saved one
        number = number or _digits(old[0] if old else "")
        cvv = cvv or _digits(old[2] if len(old) > 2 else "")
    if not 12 <= len(number) <= 19:
        raise HTTPException(400, "Card number must have 12 to 19 digits")
    if not 3 <= len(cvv) <= 4:
        raise HTTPException(400, "CVV must have 3 or 4 digits")
    return [number, _norm_expiry(c.expiry), cvv, c.name.replace(",", " ").strip()]


def _address_row(a: AddressIn):
    first, last, street = a.firstName.strip(), a.lastName.strip(), a.street.strip()
    if not first:
        raise HTTPException(400, "First name is required")
    if not last:
        raise HTTPException(400, "Last name is required")
    if not street:
        raise HTTPException(400, "Street is required")
    email = a.email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Enter a valid email address")
    phone = _digits(a.mobilePhone)
    if len(phone) < 6:
        raise HTTPException(400, "Mobile phone must be digits only (8 digits for Hong Kong)")
    return [first, last, street, a.street2.strip(), email, phone,
            "true" if a.isBusinessAddress else "false"]


@app.get("/api/cards")
def list_cards():
    with _file_lock:
        _, _, rows = _table("cards.csv", colon_fallback=True)
    out = []
    for i, r in enumerate(rows):
        num = _digits(r[0]) if r else ""
        out.append({
            "index": i, "last4": num[-4:],
            "expiry": r[1] if len(r) > 1 else "",
            "name": r[3] if len(r) > 3 else "",
        })
    return {"cards": out}


@app.post("/api/cards")
def add_card(c: CardIn):
    with _file_lock:
        _append_row("cards.csv", _card_row(c))
    return {"ok": True}


@app.put("/api/cards/{i}")
def edit_card(i: int, c: CardIn):
    with _file_lock:
        _, _, rows = _table("cards.csv", colon_fallback=True)
        if not 0 <= i < len(rows):
            raise HTTPException(404, "no such card")
        _replace_row("cards.csv", i, _card_row(c, old=rows[i]))
    return {"ok": True}


@app.delete("/api/cards/{i}")
def delete_card(i: int):
    with _file_lock:
        _delete_row("cards.csv", i)
    return {"ok": True}


@app.get("/api/addresses")
def list_addresses():
    with _file_lock:
        _, _, rows = _table("addresses.csv")
    out = []
    for i, r in enumerate(rows):
        g = lambda k: r[k] if len(r) > k else ""
        out.append({
            "index": i, "firstName": g(0), "lastName": g(1), "street": g(2),
            "street2": g(3), "email": g(4), "mobilePhone": g(5),
            "isBusinessAddress": g(6).lower() in ("true", "1", "yes"),
        })
    return {"addresses": out}


@app.post("/api/addresses")
def add_address(a: AddressIn):
    with _file_lock:
        _append_row("addresses.csv", _address_row(a))
    return {"ok": True}


@app.put("/api/addresses/{i}")
def edit_address(i: int, a: AddressIn):
    with _file_lock:
        _replace_row("addresses.csv", i, _address_row(a))
    return {"ok": True}


@app.delete("/api/addresses/{i}")
def delete_address(i: int):
    with _file_lock:
        _delete_row("addresses.csv", i)
    return {"ok": True}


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