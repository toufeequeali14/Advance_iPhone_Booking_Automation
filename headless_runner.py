# headless_runner.py
"""Runs the orders in run_manifest.json without terminal prompts.
Settings come from run_config.json (written by the dashboard); orders, quantities and the
card / address / proxy of each order come from the manifest."""
import asyncio
import json
from pathlib import Path

import concurrent_main as cm
import monitor
import order_planner as op

ROOT = Path(__file__).parent
cfg = json.loads((ROOT / "run_config.json").read_text())
manifest = op.load()
lines = manifest["lines"]
line_by_idx = {l["idx"]: l for l in lines}

only = set(cfg.get("retry_tasks") or [])
orders = [o for o in manifest["orders"]
          if o.get("state", "active") == "active" and (not only or o["task_id"] in only)]
if not orders:
    raise SystemExit("The manifest has no orders to run.")

cm.logger.info(
    f"Dashboard run {manifest['run_id']}: {len(orders)} order(s) / {sum(o['qty'] for o in orders)} phone(s), "
    f"proxy={cfg['proxy_mode']}, per_browser={cfg.get('per_browser', 10)}, "
    f"max_windows={cfg.get('max_windows') or 'all'}, card={cfg['card_mode']}, "
    f"address={cfg['address_mode']}, monitor={bool(cfg.get('monitor'))}")

proxies = cm.load_proxies_from_csv("proxies.csv") if cfg["proxy_mode"] != "none" else []
if cfg["proxy_mode"] != "none" and not proxies:
    raise SystemExit("Proxies are turned on but no proxies are loaded. Add proxies.csv or turn proxies off.")
if cfg["proxy_mode"] == "single":
    proxies = proxies[:1]
cards = cm.load_cards_from_csv("cards.csv")
addrs = cm.load_addresses_from_csv("addresses.csv")
if cfg["card_mode"] == "single":
    cards = cards[:1]
if cfg["address_mode"] == "single":
    addrs = addrs[:1]
if not cards or not addrs:
    raise SystemExit("cards.csv and addresses.csv must each have at least one row.")

headless = bool(cfg.get("headless", False))
cm.set_max_windows(cfg.get("max_windows", 0))


def run_orders(batch):
    return cm.run_orders(batch, lines, proxies, cards, addrs,
                         headless=headless, per_browser=int(cfg.get("per_browser", 10)))


async def main():
    if cfg.get("monitor") and not only:
        monitor.clear_status()
        by_product = {}
        for o in orders:
            by_product.setdefault(line_by_idx[o["line"]]["product"], []).append(o)

        async def go(prod):
            await run_orders(by_product[prod])

        launched = await monitor.watch_products(
            list(by_product), proxies, cfg["proxy_mode"] == "rotating",
            cfg.get("monitor_interval", 5), headless, cm.logger, go)
        await asyncio.gather(*launched)
    else:
        await run_orders(orders)

asyncio.run(main())