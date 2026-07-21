"""Нормализация category → client_type.

`category` приходит из разных источников в разном написании
(«ресторан», «Ресторан», «restaurant», «кафе-бар»). Для группировки и
раскраски в Excel приводим к канонической форме.
"""

CANONICAL = [
    "ресторан",
    "кафе",
    "фастфуд",
    "бар",
    "паб",
    "клуб",
    "кофейня",
    "столовая",
    "фудкорт",
    "пиццерия",
    "кондитерская",
]

DEFAULT = "прочее"

ALIASES = {
    "ресторан": "ресторан",
    "restaurant": "ресторан",
    "кафе": "кафе",
    "cafe": "кафе",
    "café": "кафе",
    "фастфуд": "фастфуд",
    "фаст-фуд": "фастфуд",
    "fast_food": "фастфуд",
    "fast food": "фастфуд",
    "бар": "бар",
    "bar": "бар",
    "паб": "паб",
    "pub": "паб",
    "клуб": "клуб",
    "ночной клуб": "клуб",
    "nightclub": "клуб",
    "кофейня": "кофейня",
    "кофе": "кофейня",
    "coffee": "кофейня",
    "столовая": "столовая",
    "canteen": "столовая",
    "фудкорт": "фудкорт",
    "food court": "фудкорт",
    "food_court": "фудкорт",
    "пиццерия": "пиццерия",
    "pizzeria": "пиццерия",
    "кондитерская": "кондитерская",
    "confectionery": "кондитерская",
    "bakery": "кондитерская",
}


def normalize(category: str) -> str:
    """Привести category к канонической client_type. Пустое → 'прочее'."""
    if not category:
        return DEFAULT
    cat = category.lower().strip()
    if cat in ALIASES:
        return ALIASES[cat]
    for key, val in ALIASES.items():
        if key in cat:
            return val
    return DEFAULT
