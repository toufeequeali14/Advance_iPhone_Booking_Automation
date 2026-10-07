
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