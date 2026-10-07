"""Runs concurrent_main without terminal prompts, using run_config.json written by the dashboard."""
import asyncio, json
from pathlib import Path

import concurrent_main as cm
from product_registry import PRODUCT_REGISTRY

cfg = json.loads((Path(__file__).parent / "run_config.json").read_text())

product = cfg["product"]
if product not in PRODUCT_REGISTRY:
    raise SystemExit(f"Unknown product {product!r}. Available: {list(PRODUCT_REGISTRY)}")
cm.logger.info(f"Dashboard run: product={product} ({PRODUCT_REGISTRY[product]['name']}), tasks={cfg['task_count']}, "
               f"proxy={cfg['proxy_mode']}, per_browser={cfg.get('per_browser', 10)}, card={cfg['card_mode']}, address={cfg['address_mode']}")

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

asyncio.run(cm.run_concurrent_tasks(
    target_product=product,
    num_tasks=cfg["task_count"],
    proxy_pool=proxies,
    card_pool=cards,
    address_pool=addrs,
    headless=bool(cfg.get("headless", False)),
    per_browser=int(cfg.get("per_browser", 10)),
    only_tasks=cfg.get("retry_tasks") or None,
))