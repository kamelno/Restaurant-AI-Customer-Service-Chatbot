"""Menu queries and recommendation logic. Only returns items present in the data file."""
import re
from typing import Iterable, Optional

from .knowledge import RestaurantData

DIETARY_TAGS = {"vegetarian", "vegan", "gluten_free"}
STOPWORDS = {
    "something", "would", "like", "want", "with", "have", "that", "this", "what", "about",
    "recommend", "suggest", "please", "good", "best", "dish", "dishes", "food", "menu",
    "under", "below", "less", "than", "show", "tell", "give", "your", "some", "anything",
    "which", "there", "for", "the", "and", "can", "you", "any", "options", "option",
}


def _item_view(item: dict, category: str) -> dict:
    return {
        "id": item["id"],
        "name": item["name"],
        "description": item["description"],
        "price": item["price"],
        "category": category,
        "available": item.get("available", True),
        "tags": item.get("tags", []),
    }


def all_items(data: RestaurantData, include_unavailable: bool = False) -> list:
    out = []
    for cat in data.menu:
        for item in cat["items"]:
            if include_unavailable or item.get("available", True):
                out.append(_item_view(item, cat["category"]))
    return out


def get_menu(data: RestaurantData, include_unavailable: bool = False) -> list:
    result = []
    for cat in data.menu:
        items = [
            _item_view(i, cat["category"])
            for i in cat["items"]
            if include_unavailable or i.get("available", True)
        ]
        if items:
            result.append({"category": cat["category"], "items": items})
    return result


def find_item_by_name(data: RestaurantData, text: str) -> Optional[dict]:
    text = text.lower()
    best = None
    for item in all_items(data, include_unavailable=True):
        if item["name"].lower() in text and (best is None or len(item["name"]) > len(best["name"])):
            best = item
    return best


def _normalize_category(value: Optional[str], data: RestaurantData) -> Optional[str]:
    if not value:
        return None
    v = value.lower().strip()
    aliases = {
        "starter": "Starters", "appetizer": "Starters", "appetiser": "Starters", "starters": "Starters",
        "main": "Mains", "entree": "Mains", "entrée": "Mains", "mains": "Mains",
        "dessert": "Desserts", "desserts": "Desserts", "sweet": "Desserts",
        "drink": "Drinks", "drinks": "Drinks", "beverage": "Drinks",
    }
    target = aliases.get(v, value)
    for cat in data.menu:
        if cat["category"].lower() == target.lower():
            return cat["category"]
    return None


def search(
    data: RestaurantData,
    query: str = "",
    max_price: Optional[float] = None,
    dietary: Optional[Iterable[str]] = None,
    category: Optional[str] = None,
    exclude_nuts: bool = False,
    limit: int = 3,
) -> list:
    """Filter hard on price/diet/category, rank by keyword overlap with name/description."""
    dietary = {d.lower().replace("-", "_").replace(" ", "_") for d in (dietary or [])}
    dietary &= DIETARY_TAGS
    cat = _normalize_category(category, data)
    tokens = [
        t for t in re.findall(r"[a-z]{4,}", (query or "").lower()) if t not in STOPWORDS
    ]
    ranked = []
    for item in all_items(data):
        tags = set(item["tags"])
        if "vegan" in tags:
            tags.add("vegetarian")  # vegan implies vegetarian
        if max_price is not None and item["price"] > max_price:
            continue
        if dietary and not dietary <= tags:
            continue
        if cat and item["category"] != cat:
            continue
        if exclude_nuts and "contains_nuts" in tags:
            continue
        haystack = (item["name"] + " " + item["description"]).lower()
        score = sum(1 for t in tokens if t.rstrip("s") in haystack)
        ranked.append((score, item))
    if tokens and any(s > 0 for s, _ in ranked):
        ranked = [(s, i) for s, i in ranked if s > 0]
    ranked.sort(key=lambda p: (-p[0], p[1]["price"]))
    return [i for _, i in ranked[:limit]]
