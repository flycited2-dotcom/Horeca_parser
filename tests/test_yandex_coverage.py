from parsers import yandex_maps


def test_coverage_includes_interior_and_resort_cities():
    for city in ("Джанкой", "Белогорск", "Щёлкино", "Форос", "Балаклава"):
        assert city in yandex_maps.CITIES


def test_queries_cover_additional_food_segments():
    query_templates = {query for query, _ in yandex_maps.QUERIES}
    assert "пекарня {city}" in query_templates
    assert "суши {city}" in query_templates
    assert "доставка еды {city}" in query_templates
