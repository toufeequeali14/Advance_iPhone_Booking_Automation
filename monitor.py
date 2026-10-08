"""Launch monitor: waits until a product card on the Apple HK buy page shows a Buy
button instead of "View pricing", then returns so the run can start.

It reloads the buy page at a modest interval (default 5 s, never below 2 s).
Each check is logged with the button text it found, so you can see what the page
shows and adjust BUY_RX / PRICING_RX below if Apple changes the wording.
"""
import asyncio
import json
import os
import random
import re
import time
from pathlib import Path
from typing import List, Optional

from playwright.async_api import async_playwright

from product_registry import PRODUCT_REGISTRY

STATUS_FILE = Path(__file__).parent / "monitor_status.json"

# Text on the card's buttons/links that means "can be ordered now"
BUY_RX = re.compile(r"\b(buy|pre-?order|add to bag)\b|購買|购买|訂購|订购", re.I)
# Text shown before launch
PRICING_RX = re.compile(r"pricing|價格|价格", re.I)

_CARD_JS = """(autom) => {
  const el = document.querySelector('[data-autom="' + autom + '"]');
  if (!el) return {found: false};
  const card = el.closest('.rf-hcard, .rf-productnav-card, li, article') || el.parentElement || el;
  const acts = [...card.querySelectorAll('a, button')]
      .map(a => (a.innerText || a.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' '))
      .filter(Boolean);
  if (el.matches('a, button')) acts.push((el.innerText || '').trim().replace(/\\s+/g, ' '));
  return {found: true, actions: [...new Set(acts)].slice(0, 8)};
}"""


def write_status(**kw):
    cur = {}
    try:
        cur = json.loads(STATUS_FILE.read_text())
    except Exception:
        pass
    cur.update(kw)
    STATUS_FILE.write_text(json.dumps(cur))


def clear_status():
    try:
        STATUS_FILE.unlink()
    except OSError:
        pass


def is_available(actions: List[str]) -> bool:
    buy = [a for a in actions if BUY_RX.search(a)]
    return bool(buy)


async def watch_products(products: List[str], proxies: Optional[list], rotate: bool,
                         interval: float, headless: bool, logger, on_available,
                         channel: Optional[str] = None) -> list:
    """Reload the buy page until every product in `products` shows a Buy button.

    The moment a product's button turns to Buy, `await on_available(product_key)` is
    started as its own task (its tasks begin right away). Returns those started tasks.
    """
    interval = max(2.0, float(interval or 5))
    proxies = proxies or []
    pending = list(dict.fromkeys(products))
    infos = {k: PRODUCT_REGISTRY[k] for k in pending}
    url = infos[pending[0]]["url"]
    started, checks, errors = time.time(), 0, 0
    seen = {k: {"name": infos[k]["name"], "available": False, "actions": []} for k in pending}
    write_status(state="monitoring", products=seen, checks=0, started=started, last_check=None,
                 message="Starting browser...", interval=interval, proxies=len(proxies),
                 rotating=bool(rotate and len(proxies) > 1))
    names = ", ".join(i["name"] for i in infos.values())
    logger.info(f"👀 Monitoring {names} every ~{interval:g}s "
                f"({'rotating ' + str(len(proxies)) + ' proxies' if rotate and len(proxies) > 1 else ('1 proxy' if proxies else 'direct connection')})")
    launched = []

    async with async_playwright() as p:
        launch = dict(headless=headless, args=["--no-sandbox", "--disable-setuid-sandbox"])
        ch = channel or os.environ.get("BROWSER_CHANNEL") or None
        try:
            browser = await p.chromium.launch(channel=ch, **launch)
        except Exception as e:
            if ch is None and "Executable doesn't exist" in str(e):
                browser = await p.chromium.launch(channel="chrome", **launch)
            else:
                raise
        contexts = {}

        async def page_for(idx):
            if idx not in contexts:
                kw = {"viewport": {"width": 1280, "height": 800}}
                if proxies:
                    kw["proxy"] = proxies[idx].to_playwright_dict()
                ctx = await browser.new_context(**kw)
                contexts[idx] = (ctx, await ctx.new_page())
            return contexts[idx][1]

        try:
            while pending:
                idx = (checks % len(proxies)) if (proxies and rotate) else 0
                try:
                    page = await page_for(idx)
                    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    try:
                        await page.wait_for_selector(
                            ", ".join(f'[data-autom="{infos[k]["data_autom"]}"]' for k in pending),
                            timeout=8000, state="attached")
                    except Exception:
                        pass
                    checks += 1
                    errors = 0
                    line = []
                    for k in list(pending):
                        card = await page.evaluate(_CARD_JS, infos[k]["data_autom"])
                        acts = card.get("actions", []) if card.get("found") else []
                        ok = bool(card.get("found") and is_available(acts))
                        seen[k]["actions"] = acts
                        line.append(f"{infos[k]['name']}: {' | '.join(acts) if acts else ('card not found' if not card.get('found') else 'no buttons')}"
                                    f" -> {'AVAILABLE' if ok else 'not yet'}")
                        if ok:
                            seen[k]["available"] = True
                            pending.remove(k)
                            logger.info(f"🚀 {infos[k]['name']} is available! Starting its tasks now.")
                            launched.append(asyncio.create_task(on_available(k)))
                    logger.info(f"   check #{checks}: " + "  //  ".join(line))
                    write_status(checks=checks, last_check=time.time(), products=seen,
                                 message="Waiting for the Buy button" if pending else "All products are live. Tasks started.")
                except Exception as e:
                    errors += 1
                    # A broken proxy/page: drop that context so the next check starts fresh.
                    if idx in contexts:
                        try:
                            await contexts.pop(idx)[0].close()
                        except Exception:
                            pass
                    logger.warning(f"   check failed ({errors}): {str(e)[:120]}")
                    write_status(message=f"Last check failed: {str(e)[:100]}")
                if pending:
                    await asyncio.sleep(interval * random.uniform(0.8, 1.2) + min(errors, 6) * 2)
        finally:
            await browser.close()
    write_status(state="launched")
    return launched