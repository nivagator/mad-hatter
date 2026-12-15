#!/usr/bin/env python3
"""Compare and sync live Shopify products with Hugo's data/nam_models.json."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image, ImageOps

STORE_URL = "https://shop.madhatteramplab.com/"
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = REPO_ROOT / "data" / "nam_models.json"
PACKS_IMG_DIR = REPO_ROOT / "themes" / "mad-hatter" / "static" / "img" / "packs"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def normalize_url(url: str) -> str:
    """Normalize a Shopify product URL to canonical https://shop.madhatteramplab.com/products/<handle>."""
    url = url.strip().split("?")[0].rstrip("/")
    if url.startswith("/products/"):
        return f"https://shop.madhatteramplab.com{url}"
    return url


def num_val(value: float) -> int | float:
    """Return int for whole dollar amounts, otherwise rounded float."""
    rounded = round(float(value), 2)
    return int(rounded) if rounded.is_integer() else rounded


def parse_price_block(text: str) -> tuple[int | float | None, int | float | None]:
    """Extract (price, compare_at_price) from Shopify Dawn .price element text."""
    matches = re.findall(r"\$([0-9]+(?:\.[0-9]{2})?)", text)
    if not matches:
        return None, None
    amounts = {num_val(float(m)) for m in matches}
    if len(amounts) == 1:
        return next(iter(amounts)), None
    return min(amounts), max(amounts)


def fetch_shopify_products() -> list[dict]:
    """Fetch and parse live product cards from https://shop.madhatteramplab.com/."""
    req = urllib.request.Request(STORE_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            html_bytes = resp.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"ERROR: Failed to fetch {STORE_URL}: {exc}", file=sys.stderr)
        sys.exit(2)

    soup = BeautifulSoup(html_bytes, "html.parser")
    products: list[dict] = []
    seen_urls: set[str] = set()

    for li in soup.select("li.grid__item"):
        link = li.find("a", href=re.compile(r"/products/"))
        if not link:
            continue
        shopify_url = normalize_url(link.get("href", ""))
        if not shopify_url or shopify_url in seen_urls:
            continue

        title = link.get_text(" ", strip=True)
        if not title:
            continue

        price_el = li.select_one(".price")
        price_text = price_el.get_text(" ", strip=True) if price_el else ""
        price, compare_at_price = parse_price_block(price_text)

        img_el = li.find("img")
        img_src = ""
        if img_el:
            img_src = (img_el.get("src") or img_el.get("data-src") or "").strip()
            if img_src.startswith("//"):
                img_src = "https:" + img_src
            img_src = re.sub(r"([?&])width=\d+", r"\1width=1000", img_src)

        handle = shopify_url.rsplit("/products/", 1)[-1]
        seen_urls.add(shopify_url)
        products.append(
            {
                "handle": handle,
                "name": title,
                "price": price,
                "compare_at_price": compare_at_price,
                "shopify_url": shopify_url,
                "image_url": img_src,
            }
        )

    if not products:
        print(
            f"ERROR: Parsed 0 products from {STORE_URL}; aborting to avoid false drift.",
            file=sys.stderr,
        )
        sys.exit(2)

    return products


def load_hugo_catalog() -> list[dict]:
    """Load Hugo's data/nam_models.json."""
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def compute_diff(shopify_items: list[dict], hugo_items: list[dict]) -> dict:
    """Compare live Shopify products against Hugo catalog entries."""
    shopify_by_url = {item["shopify_url"]: item for item in shopify_items}
    hugo_by_url = {
        normalize_url(item.get("shopify_url", "")): item
        for item in hugo_items
        if item.get("shopify_url")
    }

    missing_in_hugo = [
        item for url, item in shopify_by_url.items() if url not in hugo_by_url
    ]
    missing_on_shopify = [
        item
        for item in hugo_items
        if item.get("status", "available") == "available"
        and normalize_url(item.get("shopify_url", "")) not in shopify_by_url
    ]

    price_drift = []
    for url, s_item in shopify_by_url.items():
        h_item = hugo_by_url.get(url)
        if not h_item:
            continue
        h_price = h_item.get("price")
        h_compare = h_item.get("compare_at_price")
        if h_price != s_item["price"] or h_compare != s_item["compare_at_price"]:
            price_drift.append(
                {
                    "name": h_item.get("name", s_item["name"]),
                    "shopify_url": url,
                    "hugo_price": h_price,
                    "hugo_compare": h_compare,
                    "shopify_price": s_item["price"],
                    "shopify_compare": s_item["compare_at_price"],
                }
            )

    return {
        "missing_in_hugo": missing_in_hugo,
        "missing_on_shopify": missing_on_shopify,
        "price_drift": price_drift,
    }


def download_pack_thumbnail(image_url: str, handle: str) -> str:
    """Download a Shopify hero image and save an optimized 800x800 JPEG in themes/mad-hatter/static/img/packs/."""
    PACKS_IMG_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PACKS_IMG_DIR / f"{handle}.jpg"
    req = urllib.request.Request(image_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()

    with Image.open(io.BytesIO(raw)) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (28, 29, 29))
            bg.paste(rgba, mask=rgba.split()[3])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.thumbnail((800, 800), Image.Resampling.LANCZOS)
        im.save(out_path, "JPEG", quality=85, optimize=True)

    return f"/img/packs/{handle}.jpg"


def guess_category_and_type(title: str) -> tuple[str, str]:
    """Infer Hugo category and capture_type from a Shopify product title."""
    lower = title.lower()
    if "bundle" in lower:
        return "bundle", "Bundle"
    if "full nam capture pack" in lower:
        return "amp", "DI + Full Rig"
    return "pedal", "Pedal DI"


def fmt_price(price: int | float | None, compare: int | float | None) -> str:
    """Format price and optional compare-at price for Markdown output."""
    if price is None:
        return "N/A"
    if compare is not None:
        return f"${price} (was ${compare})"
    return f"${price}"


def print_report(shopify_items: list[dict], hugo_items: list[dict], diff: dict) -> None:
    """Print a concise Markdown sync report."""
    active_hugo = [i for i in hugo_items if i.get("status", "available") == "available"]
    print(f"Shopify live products: {len(shopify_items)}")
    print(f"Hugo active products:  {len(active_hugo)}")

    has_drift = any(
        [
            diff["missing_in_hugo"],
            diff["missing_on_shopify"],
            diff["price_drift"],
        ]
    )
    if not has_drift:
        print("Status: IN SYNC (0 missing, 0 delisted, 0 price differences)")
        return

    print("Status: DRIFT DETECTED")
    if diff["missing_in_hugo"]:
        print("\n### New on Shopify (missing in data/nam_models.json)")
        print("| Product | Price | URL |")
        print("|---|---|---|")
        for item in diff["missing_in_hugo"]:
            p = fmt_price(item["price"], item["compare_at_price"])
            print(f"| {item['name']} | {p} | {item['shopify_url']} |")

    if diff["missing_on_shopify"]:
        print("\n### Missing on Shopify (still marked available in Hugo)")
        print("| Product | Price | URL |")
        print("|---|---|---|")
        for item in diff["missing_on_shopify"]:
            p = fmt_price(item.get("price"), item.get("compare_at_price"))
            print(f"| {item.get('name')} | {p} | {item.get('shopify_url')} |")

    if diff["price_drift"]:
        print("\n### Price / Sale Differences")
        print("| Product | Hugo | Shopify |")
        print("|---|---|---|")
        for item in diff["price_drift"]:
            hp = fmt_price(item["hugo_price"], item["hugo_compare"])
            sp = fmt_price(item["shopify_price"], item["shopify_compare"])
            print(f"| {item['name']} | {hp} | {sp} |")


def apply_sync(shopify_items: list[dict], hugo_items: list[dict], diff: dict) -> None:
    """Update prices/sales in place and append new Shopify products to data/nam_models.json."""
    shopify_by_url = {item["shopify_url"]: item for item in shopify_items}
    updated_prices = 0
    added_items = 0

    for h_item in hugo_items:
        url = normalize_url(h_item.get("shopify_url", ""))
        s_item = shopify_by_url.get(url)
        if not s_item:
            continue
        if (
            h_item.get("price") != s_item["price"]
            or h_item.get("compare_at_price") != s_item["compare_at_price"]
        ):
            h_item["price"] = s_item["price"]
            h_item["compare_at_price"] = s_item["compare_at_price"]
            updated_prices += 1
            print(
                f"Updated price: {h_item['name']} -> "
                f"{fmt_price(s_item['price'], s_item['compare_at_price'])}"
            )

    for s_item in diff["missing_in_hugo"]:
        handle = s_item["handle"]
        category, capture_type = guess_category_and_type(s_item["name"])
        image_rel = ""
        if s_item["image_url"]:
            try:
                image_rel = download_pack_thumbnail(s_item["image_url"], handle)
            except Exception as exc:  # noqa: BLE001
                print(
                    f"WARNING: Failed to download thumbnail for {s_item['name']}: {exc}",
                    file=sys.stderr,
                )

        new_entry = {
            "id": handle,
            "name": s_item["name"],
            "category": category,
            "price": s_item["price"],
            "compare_at_price": s_item["compare_at_price"],
            "description": f"TODO: Add pack description for {s_item['name']}.",
            "capture_type": capture_type,
            "models_count": None,
            "formats": ["NAM"],
            "sample_rate": "48 kHz",
            "shopify_url": s_item["shopify_url"],
            "t3k_url": "",
            "status": "available",
            "image": image_rel,
            "imageAlt": s_item["name"],
        }
        hugo_items.append(new_entry)
        added_items += 1
        print(f"Added new pack: {s_item['name']} ({s_item['shopify_url']})")

    if updated_prices or added_items:
        with DATA_PATH.open("w", encoding="utf-8") as f:
            json.dump(hugo_items, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(
            f"\nSaved {DATA_PATH}: {updated_prices} price(s) updated, {added_items} pack(s) added."
        )
    else:
        print("No changes needed; data/nam_models.json is already in sync.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check or sync live Shopify products with Hugo data/nam_models.json."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Check for drift without modifying files (default).",
    )
    mode.add_argument(
        "--sync",
        action="store_true",
        help="Update prices/sales and append new Shopify packs + thumbnails.",
    )
    args = parser.parse_args()

    shopify_items = fetch_shopify_products()
    hugo_items = load_hugo_catalog()
    diff = compute_diff(shopify_items, hugo_items)

    if args.sync:
        apply_sync(shopify_items, hugo_items, diff)
        return 0

    print_report(shopify_items, hugo_items, diff)
    has_drift = any(
        [
            diff["missing_in_hugo"],
            diff["missing_on_shopify"],
            diff["price_drift"],
        ]
    )
    return 1 if has_drift else 0


if __name__ == "__main__":
    sys.exit(main())
