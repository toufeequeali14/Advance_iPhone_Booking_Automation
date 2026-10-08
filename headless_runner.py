"""Runs concurrent_main without terminal prompts, using run_config.json written by the dashboard."""
import asyncio, json, os
from pathlib import Path

import concurrent_main as cm
import monitor
from product_registry import PRODUCT_REGISTRY

cfg = json.loads((Path(__file__).parent / "run_config.json").read_text())

product = cfg["product"]
mix = cfg.get("mix") or None
for key in {product, *(r.get("product") or product for r in (mix or []))}:
    if key not in PRODUCT_REGISTRY:
        raise SystemExit(f"Unknown product {key!r}. Available: {list(PRODUCT_REGISTRY)}")
total = sum(int(r["tasks"]) for r in mix) if mix else cfg["task_count"]
cm.logger.info(f"Dashboard run: product={product} ({PRODUCT_REGISTRY[product]['name']}), tasks={total}, "
               f"proxy={cfg['proxy_mode']}, per_browser={cfg.get('per_browser', 10)}, "
               f"card={cfg['card_mode']}, address={cfg['address_mode']}, monitor={bool(cfg.get('monitor'))}")

proxies = cm.load_proxies_from_csv("proxies.csv") if cfg["proxy_mode"] != "none" else []
if cfg["proxy_mode"] != "none" and not proxies:
    raise SystemExit("Proxies are turned on but no proxies are loaded. Add proxies.csv or turn proxies off.")
if cfg["proxy_mode"] == "single":
    proxies = proxies[:1]  # rotating uses the whole list, one per task in turn
cards = cm.load_cards_from_csv("cards.csv")
addrs = cm.load_addresses_from_csv("addresses.csv")
if cfg["card_mode"] == "single":
    cards = cards[:1]
if cfg["address_mode"] == "single":
    addrs = addrs[:1]

headless = bool(cfg.get("headless", False))

import time, uuid
RUN_ID = time.strftime("%y%m%d%H%M") + "-" + uuid.uuid4().hex[:4].upper()
only = cfg.get("retry_tasks") or None


def run_tasks(only_tasks):
    return cm.run_concurrent_tasks(
        target_product=product,
        num_tasks=cfg["task_count"],
        proxy_pool=proxies,
        card_pool=cards,
        address_pool=addrs,
        headless=headless,
        per_browser=int(cfg.get("per_browser", 10)),
        only_tasks=only_tasks,
        mix=mix,
        run_id=RUN_ID,
    )


async def main():
    if cfg.get("monitor") and not only:
        monitor.clear_status()
        # Task numbers follow the order of the rows, so each product owns a fixed set of ids.
        by_product, n = {}, 0
        for r in (mix or [{"product": product, "tasks": cfg["task_count"]}]):
            ids = [f"task_{n + k + 1:03d}" for k in range(int(r["tasks"]))]
            n += len(ids)
            by_product.setdefault(r.get("product") or product, []).extend(ids)

        async def go(prod):
            await run_tasks(by_product[prod])

        launched = await monitor.watch_products(
            list(by_product), proxies, cfg["proxy_mode"] == "rotating",
            cfg.get("monitor_interval", 5), headless, cm.logger, go)
        await asyncio.gather(*launched)
    else:
        await run_tasks(only)

asyncio.run(main())