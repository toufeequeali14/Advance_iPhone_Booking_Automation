"""
order_planner.py
Turns order lines into orders and keeps them in run_manifest.json.

Line key   = product + color + storage (a different color or storage is a different phone).
Order      = one task: its own browser context, card, address, proxy and quantity.
Manifest   = single source of truth for the run: lines, orders, resource assignments.
             Retry reruns an order from the manifest; shortfall appends new orders.

Per-phone max quantity (optional, in product_registry.py):
    "max_qty": 2                                   # whole product
    "max_qty": {"default": 2, "glacier": 2,        # per color
                "silver:512gb": 1}                 # per color + storage (most specific wins)
Nothing set -> DEFAULT_MAX_QTY.
"""
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from product_registry import PRODUCT_REGISTRY

ROOT = Path(__file__).parent
MANIFEST = ROOT / "run_manifest.json"
DEFAULT_MAX_QTY = 2
MAX_ORDERS = 200
MAX_WANTED = 500


# ---------- limits and splitting ----------

def max_qty_for(product: str, color: str, storage: str) -> int:
    cfg = PRODUCT_REGISTRY[product.lower()].get("max_qty", DEFAULT_MAX_QTY)
    if isinstance(cfg, int):
        return cfg
    for k in (f"{color}:{storage}", color, "default"):
        if k in cfg:
            return int(cfg[k])
    return DEFAULT_MAX_QTY


def split_line(wanted: int, per_order: int) -> List[int]:
    """19 wanted at 2 per order -> [2]*9 + [1]."""
    full, rest = divmod(int(wanted), int(per_order))
    return [int(per_order)] * full + ([rest] if rest else [])


def validate_lines(lines: list) -> List[Dict[str, Any]]:
    """Check the lines from the dashboard. Raises ValueError with a readable message."""
    if not lines:
        raise ValueError("Add at least one order line")
    out, seen = [], set()
    for i, r in enumerate(lines, 1):
        p, c, s = r.get("product"), r.get("color"), r.get("storage")
        if p not in PRODUCT_REGISTRY:
            raise ValueError(f"Line {i}: unknown product '{p}'")
        info = PRODUCT_REGISTRY[p]
        if c not in info["colors"]:
            raise ValueError(f"Line {i}: color '{c}' is not available for {info['name']}")
        if s not in info["storages"]:
            raise ValueError(f"Line {i}: storage '{s}' is not available for {info['name']}")
        if (p, c, s) in seen:
            raise ValueError(f"Line {i}: {info['name']} {c} {s} is already in another line")
        seen.add((p, c, s))
        try:
            wanted, per = int(r.get("wanted", 0)), int(r.get("per_order", 1))
        except (TypeError, ValueError):
            raise ValueError(f"Line {i}: phones wanted and per order must be numbers")
        mx = max_qty_for(p, c, s)
        if not 1 <= wanted <= MAX_WANTED:
            raise ValueError(f"Line {i}: phones wanted must be 1-{MAX_WANTED}")
        if not 1 <= per <= mx:
            raise ValueError(f"Line {i}: {info['name']} {c} {s} allows 1-{mx} per order")
        out.append({"idx": i, "product": p, "color": c, "storage": s, "wanted": wanted, "per_order": per})
    total = sum(len(split_line(l["wanted"], l["per_order"])) for l in out)
    if total > MAX_ORDERS:
        raise ValueError(f"{total} orders is more than the limit of {MAX_ORDERS}")
    return out


# ---------- manifest ----------

def load() -> Dict[str, Any]:
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception:
        return {"run_id": "", "created": 0, "lines": [], "orders": []}


def save(m: Dict[str, Any]) -> None:
    tmp = MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=1), encoding="utf-8")
    os.replace(tmp, MANIFEST)


def _counts(m: Dict[str, Any], field: str) -> Dict[int, int]:
    c: Dict[int, int] = {}
    for o in m["orders"]:
        v = o.get(field)
        if v is not None:
            c[v] = c.get(v, 0) + 1
    return c


def _pick(size: int, counts: Dict[int, int]) -> Optional[int]:
    """Least-used index (lowest first): unused ones come first, then it rotates."""
    if size <= 0:
        return None
    return min(range(size), key=lambda i: (counts.get(i, 0), i))


def add_orders(m: Dict[str, Any], line: Dict[str, Any], qtys: List[int], pools: Dict[str, int]) -> List[Dict[str, Any]]:
    """Append one order per quantity. pools = {"cards": n, "addresses": n, "proxies": n}."""
    counts = {f: _counts(m, f) for f in ("card", "address", "proxy")}
    next_task = max([int(o["task_id"].split("_")[1]) for o in m["orders"]] or [0]) + 1
    n_line = sum(1 for o in m["orders"] if o["line"] == line["idx"])
    new = []
    for q in qtys:
        n_line += 1
        o = {
            "task_id": f"task_{next_task:03d}",
            "unique_id": f"{m['run_id']}-L{line['idx']:02d}-{n_line:03d}",
            "line": line["idx"], "qty": int(q), "state": "active",
        }
        for field, pool in (("card", "cards"), ("address", "addresses"), ("proxy", "proxies")):
            i = _pick(pools.get(pool, 0), counts[field])
            o[field] = i
            if i is not None:
                counts[field][i] = counts[field].get(i, 0) + 1
        m["orders"].append(o)
        new.append(o)
        next_task += 1
    return new


def new_manifest(lines: List[Dict[str, Any]], pools: Dict[str, int]) -> Dict[str, Any]:
    m = {
        "run_id": time.strftime("%y%m%d%H%M") + "-" + uuid.uuid4().hex[:4].upper(),
        "created": time.time(), "lines": lines, "orders": [],
    }
    for l in lines:
        add_orders(m, l, split_line(l["wanted"], l["per_order"]), pools)
    return m


def reassign_card(m: Dict[str, Any], order: Dict[str, Any], n_cards: int) -> None:
    """Give an order the least-used card other than its current one (for declined cards)."""
    counts = _counts(m, "card")
    cur = order.get("card")
    others = [i for i in range(n_cards) if i != cur]
    if others:
        order["card"] = min(others, key=lambda i: (counts.get(i, 0), i))