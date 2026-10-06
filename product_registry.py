"""
product_registry.py
Static product data shared by automation.py, api_server.py and headless_runner.py.

Keep this module free of side effects (no logging setup, no file handlers,
no browser imports) so the API server can import it safely.

Each key is one dashboard choice. The dropdown order follows this dict.
18 Pro and 18 Pro Max share one product card on Apple HK
(IPHONE18PRO_MAIN); `default_size` picks the model on that page:
    6.3inch -> iPhone 18 Pro
    6.9inch -> iPhone 18 Pro Max
"""

_BUY_URL = "https://www.apple.com/hk/shop/buy-iphone"

PRODUCT_REGISTRY = {
    "iphoneduo": {
        "data_autom": "IPHONEDUO_MAIN",
        "name": "iPhone Duo",
        "colors": ["starwhite", "nightsky"],
        "storages": ["256gb", "512gb", "1tb", "2tb"],
        "has_size": False,
        "url": _BUY_URL,
    },
    "iphone18pro": {
        "data_autom": "IPHONE18PRO_MAIN",
        "name": "iPhone 18 Pro",
        "colors": ["burgundy", "glacier", "silver", "black"],
        "storages": ["256gb", "512gb", "1tb"],
        "has_size": True,
        "sizes": ["6.3inch"],
        "default_size": "6.3inch",
        "slug": "iphone18pro",
        "url": _BUY_URL,
    },
    "iphone18promax": {
        "data_autom": "IPHONE18PRO_MAIN",
        "name": "iPhone 18 Pro Max",
        "colors": ["burgundy", "glacier", "silver", "black"],
        "storages": ["256gb", "512gb", "1tb"],
        "has_size": True,
        "sizes": ["6.9inch"],
        "default_size": "6.9inch",
        "slug": "iphone18pro",
        "url": _BUY_URL,
    },
    "iphoneair": {
        "data_autom": "IPHONEAIR_MAIN",
        "name": "iPhone Air",
        "colors": ["skyblue", "cloudwhite", "spaceblack", "lightgold"],
        "storages": ["256gb", "512gb", "1tb"],
        "has_size": False,
        # Card link is https://www.apple.com/hk/shop/buy-iphone/iphone-air
        "slug": "iphone-air",
        "url_contains": "iphone-air",
        "url": _BUY_URL,
    },
}