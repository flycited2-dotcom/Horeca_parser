# HORECA Crimea Parser

Сбор базы заведений общепита и отдыха (рестораны, кафе, фастфуд, бары,
клубы, кофейни и т.д.) по Крыму: название, город, адрес, телефон, email,
сайт. Архитектура — прямой перенос [hotels_sbor_baza](../hotels_sbor_baza)
(парсер отелей того же региона), адаптированный под другую категорию
объектов.

## Источники (v1)

| # | Источник | Тип | Файл | Комментарий |
|---|---|---|---|---|
| 1 | OSM Overpass | HTTP/JSON | `parsers/osm.py` | `amenity=restaurant\|cafe\|fast_food\|bar\|pub\|nightclub\|food_court`. Без токена. Проверено вживую: ~3600 объектов в bbox Крыма. |
| 2 | VK Groups | HTTP/JSON | `parsers/vk_groups.py` | Поиск групп по городам × ключевым словам. Нужен `VK_TOKEN`. **Фильтрация шума намеренно отключена** — сохраняются все найденные группы, чтобы сначала увидеть реальную картину выдачи. |
| 3 | Я.Карты | Chromium (Playwright) | `parsers/yandex_maps.py` | Поиск по городам × категориям, парсинг сниппетов + карточки организации. |
| 4 | Crawler | aiohttp | `parsers/crawler.py` | Обходит сайты уже найденных заведений (sitemap + ссылки), ищет соседние объекты и добирает контакты. |

**Добор контактов** (после сбора, `parsers/email_finder.py`): обход сайта
(mailto/JSON-LD/контактные страницы/обфускация), `site_finder.py` (поиск
сайта через DuckDuckGo для записей без сайта), `vk_email.py` (email с
публичной VK-страницы).

### Источники hotels_sbor_baza, НЕ перенесённые в v1

| Источник | Почему не перенесён |
|---|---|
| Wikidata / Wikipedia | Слабое покрытие ресторанов/кафе — в основном только сетевые/исторические. Инфраструктура генерик, можно добавить при необходимости. |
| Госреестр Минэка | Реестр **средств размещения** — не применим к общепиту. |
| 2ГИС | В hotels_sbor_baza блокирует Крым для IP датацентра (403). Тот же баг ожидаем и здесь — не переносили первым, при необходимости портируется по образцу `twogis.py`. |
| Авито / Суточно.ру / Ostrovok | Площадки бронирования жилья — не про общепит. |

Добавить новый источник = один файл в `parsers/` с сигнатурой
`async def run(context)` + одна строка в `RUNNERS` в `main.py`.

## Категории (`utils/categories.py`)

`ресторан`, `кафе`, `фастфуд`, `бар`, `паб`, `клуб`, `кофейня`, `столовая`,
`фудкорт`, `пиццерия`, `кондитерская`, `прочее`.

## Установка

```bash
pip install -r requirements.txt
playwright install chromium
cp .env.example .env   # заполнить VK_TOKEN / TG_BOT_TOKEN / TG_CHAT_ID / GDRIVE_*
```

## Запуск

```bash
# Все источники по очереди + email_finder + XLSX + Telegram + Drive
python main.py

# Только один источник (без Chromium/токенов не всё сработает)
ONLY_SOURCE=osm python main.py

# Без добора email/сайтов (быстрее для проверки одного источника)
SKIP_ENRICHMENT=1 ONLY_SOURCE=osm python main.py
```

### Управление enrichment (важно для времени прогона)

Добор контактов по сайтам — самая долгая стадия (в hotels_sbor_baza полный
обход 12K сайтов занимал ~14 суток и его убивал systemd-таймаут). Поэтому:

- `ENRICH_MAX_SITES` (default **400**) — максимум сайтов за прогон;
  остальные дойдут в следующих прогонах (persistent-накопление в master).
- `SITE_FINDER` (default **выключен**) — поиск сайта через DuckDuckGo для
  записей без website. Включать точечно: тысячи DDG-запросов подряд
  приводят к rate-limit.

Результат: `output/result_<timestamp>.csv`, после `cross_source_merge` и
email_finder — тот же файл дополняется; XLSX строится в
`utils/excel_export.py` (вкладки по городам). При заданных
`TG_BOT_TOKEN`/`TG_CHAT_ID` отчёт уходит в Telegram; при `GDRIVE_FOLDER_ID`
— накопленный `output/master_all.csv/.xlsx` грузится в Google Drive.

## Тесты

```bash
pytest
```

## Деплой на сервер (заготовка)

`deploy/horeca_parser.service` + `deploy/horeca_parser.timer` — systemd-юниты
для еженедельного прогона (СБ 03:00 MSK; суббота — чтобы не пересекаться с
hotels-парсером, у которого ВС 03:00, если оба на одном VPS с 5.8 ГБ RAM).

```bash
# На сервере (пример для /home/horeca_parser):
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/playwright install chromium --with-deps
cp deploy/horeca_parser.* /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now horeca_parser.timer
# Ручной запуск — ВСЕГДА с --no-block (oneshot блокируется на часы):
systemctl start --no-block horeca_parser.service
tail -f /home/horeca_parser/parser.log
```

## Расширение на другие категории объектов (на будущее)

Архитектура не завязана на HoReCa — паттерн «оркестратор (`main.py`
`RUNNERS`) + независимые модули-источники + общий storage с дедупом +
email/site-enrichment» переносится на любую категорию объектов (например,
коммерческие организации/магазины с доп. видами деятельности). Чтобы
добавить новую категорию:

1. Завести новый список тегов/ключевых слов (аналог `CATEGORY_MAP` в
   `parsers/osm.py`, `QUERIES` в `parsers/vk_groups.py`/`yandex_maps.py`,
   `HORECA_TRIGGERS` в `parsers/crawler.py`).
2. Обновить `utils/categories.py` (CANONICAL/ALIASES) под новую таксономию.
3. `utils/geo_city.py`, `utils/storage.py`, `utils/dedup.py`,
   `utils/telegram_notify.py`, `utils/gdrive.py`, `utils/merger.py`,
   `parsers/email_finder.py`, `site_finder.py`, `vk_email.py` — category-
   agnostic, менять не нужно.

Это отдельная будущая задача, не входит в v1.

## Следующий шаг пайплайна (не в этом репозитории)

Собранные данные (Telegram/Google Drive) — вход для следующего этапа:
агент забирает данные, формирует письмо по шаблону и рассылает по
расписанию через email. Эта часть здесь не реализована — только сбор
и выгрузка (этап 1 из 2).
