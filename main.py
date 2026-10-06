import os
import sys
import glob
from typing import Dict, Any, List
from fastapi import FastAPI, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel

AUTOMATION_DIR = os.path.join(os.path.dirname(__file__), "automation")
if AUTOMATION_DIR not in sys.path:
    sys.path.append(AUTOMATION_DIR)

try:
    from concurrent_main import (
        load_proxies_from_csv,
        load_cards_from_csv,
        load_addresses_from_csv,
        run_concurrent_tasks,
        PRODUCT_REGISTRY
    )
except ImportError:
    PRODUCT_REGISTRY = {
        "iphoneduo": {"name": "iPhone 16 Pro & Pro Max"}
    }

app = FastAPI(title="Apple Automation Controller")

# Project base paths
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "reports", "logs")

state: Dict[str, Any] = {
    "status": "IDLE",
    "logs": [],
    "active_workers": 0,
    "total_tasks": 0,
    "completed_tasks": 0,
    "failed_tasks": 0
}


class LaunchConfig(BaseModel):
    product: str = "iphoneduo"
    workers: int = 1
    use_single_card: bool = False
    use_single_address: bool = False
    headless: bool = True
    use_proxies: bool = True


def read_file_logs() -> List[Dict[str, Any]]:
    """Scans and reads all log files across reports/logs/ and subdirectories (e.g. tasks/)."""
    parsed_logs = []

    if not os.path.exists(LOGS_DIR):
        return parsed_logs

    # Scan all .log files recursively inside reports/logs/ and subfolders like tasks/
    log_files = glob.glob(os.path.join(LOGS_DIR, "**", "*.log"), recursive=True)

    for filepath in log_files:
        filename = os.path.basename(filepath)  # e.g., "task_001.log"

        # Clean filename into a tab name: "task_001.log" -> "Task 001"
        worker_id = filename.replace(".log", "").replace("_", " ").title()

        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
                for line in lines[-100:]:  # Tail last 100 lines per task log
                    line_str = line.strip()
                    if not line_str:
                        continue

                    level = "info"
                    if "ERROR" in line_str or "FAILED" in line_str or "CRITICAL" in line_str:
                        level = "error"
                    elif "SUCCESS" in line_str or "COMPLETED" in line_str or "PASSED" in line_str:
                        level = "success"
                    elif "WARN" in line_str or "WARNING" in line_str:
                        level = "warn"

                    parsed_logs.append({
                        "timestamp": "",
                        "worker_id": worker_id,
                        "level": level,
                        "message": line_str
                    })
        except Exception:
            continue

    return parsed_logs

async def run_automation_task(config: LaunchConfig):
    state["status"] = "RUNNING"
    state["total_tasks"] = config.workers
    state["active_workers"] = config.workers

    try:
        proxies_path = os.path.join(AUTOMATION_DIR, "proxies.csv")
        cards_path = os.path.join(AUTOMATION_DIR, "cards.csv")
        addresses_path = os.path.join(AUTOMATION_DIR, "addresses.csv")

        all_proxies = load_proxies_from_csv(proxies_path) if os.path.exists(proxies_path) else []
        all_cards = load_cards_from_csv(cards_path) if os.path.exists(cards_path) else []
        all_addresses = load_addresses_from_csv(addresses_path) if os.path.exists(addresses_path) else []

        selected_cards = [all_cards[0]] if (config.use_single_card and all_cards) else all_cards
        selected_addresses = [all_addresses[0]] if (config.use_single_address and all_addresses) else all_addresses

        await run_concurrent_tasks(
            target_product=config.product,
            num_tasks=config.workers,
            proxy_pool=all_proxies,
            card_pool=selected_cards,
            address_pool=selected_addresses
        )

        state["status"] = "COMPLETED"
        state["completed_tasks"] = config.workers

    except Exception as e:
        state["status"] = "FAILED"
        state["failed_tasks"] += 1

    finally:
        state["active_workers"] = 0


@app.get("/api/products")
async def get_products():
    return {"products": [{"key": k, "name": v.get("name", k)} for k, v in PRODUCT_REGISTRY.items()]}


@app.post("/api/start")
async def start_task(config: LaunchConfig, bg_tasks: BackgroundTasks):
    if state["status"] == "RUNNING":
        return {"status": "error", "message": "An automation session is already active."}

    bg_tasks.add_task(run_automation_task, config)
    return {"status": "started"}


@app.post("/api/stop")
async def stop_task():
    state["status"] = "STOPPED"
    state["active_workers"] = 0
    return {"status": "stopped"}


@app.get("/api/logs")
@app.get("/api/status")
async def get_status():
    # Merge file logs dynamically with execution state
    file_logs = read_file_logs()
    state["logs"] = file_logs
    return state


@app.post("/api/clear")
async def clear_logs():
    state["logs"] = []
    if state["status"] != "RUNNING":
        state["status"] = "IDLE"
    return {"status": "cleared"}


@app.get("/")
async def serve_frontend():
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), "index.html"))
    if not os.path.exists(path):
        path = os.path.abspath(os.path.join(os.path.dirname(__file__), "frontend/index.html"))
    return FileResponse(path)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)