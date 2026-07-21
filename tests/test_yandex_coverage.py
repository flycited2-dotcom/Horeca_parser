import asyncio

from parsers import yandex_maps


def test_coverage_includes_interior_and_resort_cities():
    for city in ("Джанкой", "Белогорск", "Щёлкино", "Форос", "Балаклава"):
        assert city in yandex_maps.CITIES


def test_queries_cover_additional_food_segments():
    query_templates = {query for query, _ in yandex_maps.QUERIES}
    assert "пекарня {city}" in query_templates
    assert "суши {city}" in query_templates
    assert "доставка еды {city}" in query_templates


def test_extract_org_id_uses_terminal_numeric_identifier():
    assert (
        yandex_maps._extract_org_id(
            "https://yandex.ru/maps/org/23_cafe_boulangerie/1281495596/"
        )
        == "1281495596"
    )
    assert (
        yandex_maps._extract_org_id(
            "https://yandex.ru/maps/org/sofram/107315534815/gallery/"
        )
        == "107315534815"
    )
    assert (
        yandex_maps._extract_org_id("https://yandex.ru/maps/org/107315534815/")
        == "107315534815"
    )


def test_extract_org_id_rejects_digits_in_slug_and_short_ids():
    assert (
        yandex_maps._extract_org_id(
            "https://yandex.ru/maps/org/23_cafe_boulangerie/"
        )
        == ""
    )
    assert yandex_maps._extract_org_id("https://yandex.ru/maps/org/cafe/23/") == ""


class _FakeElement:
    def __init__(self, text):
        self._text = text

    async def inner_text(self):
        return self._text


class _FakeSnippet:
    def __init__(self, name, address, hrefs):
        self.name = name
        self.address = address
        self.hrefs = hrefs

    async def query_selector(self, selector):
        if "title" in selector.lower() or selector == "h3":
            return _FakeElement(self.name) if self.name else None
        if "address" in selector.lower():
            return _FakeElement(self.address) if self.address else None
        return None

    async def eval_on_selector_all(self, selector, expression):
        assert selector == "a[href]"
        assert "element.href" in expression
        return self.hrefs


def test_snapshot_skips_broken_and_duplicate_cards_before_applying_limit():
    snippets = [
        _FakeSnippet("Без ссылки", "Адрес 0", []),
        _FakeSnippet("Кафе 1", "Адрес 1", ["https://yandex.ru/maps/org/cafe/1000001/"]),
        _FakeSnippet("Дубль", "Адрес 1", ["https://yandex.ru/maps/org/cafe/1000001/"]),
        _FakeSnippet("Кафе 2", "Адрес 2", ["https://yandex.ru/maps/org/cafe/1000002/?ll=1"]),
        _FakeSnippet("Кафе 3", "Адрес 3", ["https://yandex.ru/maps/org/cafe/1000003/"]),
    ]

    result = asyncio.run(yandex_maps._snapshot_search_results(snippets, limit=2))

    assert [item["org_id"] for item in result] == ["1000001", "1000002"]
    assert result[1]["source_url"] == "https://yandex.ru/maps/org/cafe/1000002/"
