"""Парсер Яндекс.Карт по Крыму. Работает с РФ-IP.

Стратегия:
1. Открываем yandex.ru/maps/?text=<запрос>
2. Ждём появления .search-snippet-view, скроллим левую панель — подгружаются все
3. До навигации фиксируем name, address и устойчивую ссылку /maps/org/<slug>/<id>
4. По ID открываем отдельную страницу организации — там телефон/сайт видны без WebGL
"""
import asyncio
import os
import random
import re
from datetime import datetime
from urllib.parse import quote_plus, urlparse

from utils.storage import save_item

# Typical URL: /maps/org/fabrikant/1324964934/. Requiring at least six
# digits prevents names such as "23 Cafe" from becoming the bogus id "23".
ORG_ID_RE = re.compile(r"/maps/org/(?:[^/?#]+/)?(\d{6,})(?:[/?#]|$)")


CITIES = [
    "Симферополь", "Ялта", "Севастополь", "Евпатория", "Феодосия",
    "Керчь", "Алушта", "Судак", "Саки", "Бахчисарай",
    "Джанкой", "Красноперекопск", "Армянск", "Белогорск", "Старый Крым",
    "Щёлкино", "Черноморское", "Раздольное", "Кировское", "Нижнегорский",
    "Советский", "Первомайское", "Коктебель", "Партенит", "Гурзуф",
    "Алупка", "Симеиз", "Форос", "Ливадия", "Массандра", "Мисхор",
    "Новый Свет", "Орджоникидзе", "Морское", "Рыбачье", "Малореченское",
    "Солнечногорское", "Николаевка", "Балаклава",
]

# Категории берём шире — в выдачу попадает всё схожее
QUERIES = [
    ("ресторан {city}", "ресторан"),
    ("кафе {city}", "кафе"),
    ("бар {city}", "бар"),
    ("паб {city}", "паб"),
    ("ночной клуб {city}", "клуб"),
    ("кофейня {city}", "кофейня"),
    ("столовая {city}", "столовая"),
    ("фудкорт {city}", "фудкорт"),
    ("пиццерия {city}", "пиццерия"),
    ("кондитерская {city}", "кондитерская"),
    ("фастфуд {city}", "фастфуд"),
    ("пекарня {city}", "кондитерская"),
    ("бургерная {city}", "фастфуд"),
    ("шаурма {city}", "фастфуд"),
    ("суши {city}", "ресторан"),
    ("доставка еды {city}", "фастфуд"),
]

EXTRA_QUERIES_GLOBAL = [
    ("суши бар Крым", "ресторан", "Крым"),
    ("доставка еды Крым", "фастфуд", "Крым"),
]


async def _scroll_sidebar(page, n: int = 30):
    """Скроллить до стабилизации числа карточек или достижения лимита."""
    previous_count = -1
    stable_rounds = 0
    for _ in range(n):
        try:
            await page.evaluate(
                """() => {
                    const sels = ['.scroll__container', '.search-list-view__list', '[class*="scroll__container"]'];
                    for (const s of sels) {
                        const el = document.querySelector(s);
                        if (el) { el.scrollTop = el.scrollHeight; return; }
                    }
                    window.scrollBy(0, 1500);
                }"""
            )
        except Exception:
            pass
        await page.wait_for_timeout(700)
        try:
            count = len(await page.query_selector_all(".search-snippet-view"))
        except Exception:
            count = previous_count
        if count == previous_count:
            stable_rounds += 1
            if stable_rounds >= 3:
                break
        else:
            stable_rounds = 0
        previous_count = count


async def _has_captcha(page) -> bool:
    try:
        if "captcha" in page.url.lower() or "showcaptcha" in page.url.lower():
            return True
    except Exception:
        pass
    return False


async def _click_show_phone(page) -> None:
    """Я.Карты часто прячут телефон под кнопкой/спойлером. Пробуем раскрыть."""
    selectors = [
        "[class*='card-phones-view__phone-number']",
        "[class*='card-phones']  button",
        "[class*='card-phones-view'] [role='button']",
        "div[class*='phone'] button",
        "button:has-text('Показать')",
        "span:has-text('Показать телефон')",
    ]
    for sel in selectors:
        try:
            el = await page.query_selector(sel)
            if not el:
                continue
            await el.scroll_into_view_if_needed(timeout=1500)
            await el.click(timeout=2000)
            await page.wait_for_timeout(700)
            return
        except Exception:
            continue


async def _scrape_org_page(context, org_id: str) -> dict:
    """Открыть /maps/org/<id>/ напрямую: телефон/сайт/email видны без WebGL.
    В headed/xvfb-режиме телефон может быть скрыт за «Показать» — раскрываем.
    """
    out = {
        "phone": "", "website": "", "email": "",
        "all_phones": "", "all_websites": "", "all_emails": "",
    }
    phones: list[str] = []
    emails: list[str] = []
    websites: list[str] = []

    def add_unique(target: list[str], value: str) -> None:
        clean = (value or "").strip()
        if clean and clean.casefold().rstrip("/") not in {
            item.casefold().rstrip("/") for item in target
        }:
            target.append(clean)
    page = await context.new_page()
    try:
        url = f"https://yandex.ru/maps/org/{org_id}/"
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        except Exception:
            return out

        # ждём появления контактного блока (любой из признаков)
        try:
            await page.wait_for_selector(
                "a[href^='tel:'], [class*='card-phones'], [itemprop='telephone'], "
                "[class*='_phone']",
                timeout=6000,
            )
        except Exception:
            await page.wait_for_timeout(2000)

        # пробуем раскрыть телефон, если он скрыт
        await _click_show_phone(page)

        # phone
        for sel in ["a[href^='tel:']", "[itemprop='telephone']",
                    "[class*='card-phones-view__phone-number']",
                    "[class*='card-phones']", "[class*='phones-item__text']",
                    "[class*='_phone']"]:
            try:
                for el in await page.query_selector_all(sel):
                    if sel.startswith("a"):
                        href = await el.get_attribute("href") or ""
                        add_unique(phones, href.replace("tel:", "").strip())
                    else:
                        add_unique(phones, (await el.inner_text()).strip())
            except Exception:
                continue
        out["phone"] = phones[0] if phones else ""

        # email
        try:
            for em in await page.query_selector_all("a[href^='mailto:']"):
                href = await em.get_attribute("href") or ""
                add_unique(emails, href.replace("mailto:", "").split("?")[0].strip())
        except Exception:
            pass
        out["email"] = emails[0] if emails else ""

        # website (не yandex)
        try:
            candidates = await page.query_selector_all("a[href^='http']")
            for el in candidates:
                href = await el.get_attribute("href") or ""
                host = urlparse(href).netloc.lower()
                if not host:
                    continue
                if any(b in host for b in ("yandex.", "ya.ru", "yastatic.")):
                    continue
                from urllib.parse import urlsplit, urlunsplit
                sp = urlsplit(href)
                add_unique(
                    websites,
                    urlunsplit((sp.scheme, sp.netloc, sp.path, "", "")),
                )
        except Exception:
            pass
        out["website"] = websites[0] if websites else ""

        # fallback на innerText — иногда телефон есть только текстом
        if not out["phone"]:
            try:
                txt = await page.evaluate("document.body && document.body.innerText || ''")
                m = re.search(r"\+7[\s\-\(\)\d]{10,18}|8[\s\-\(\)\d]{10,18}", txt)
                if m:
                    out["phone"] = m.group(0)
                    add_unique(phones, out["phone"])
            except Exception:
                pass
        out["all_phones"] = " | ".join(phones)
        out["all_emails"] = " | ".join(emails)
        out["all_websites"] = " | ".join(websites)
    finally:
        try:
            await page.close()
        except Exception:
            pass
    return out


async def _extract_org_id_after_click(page) -> str:
    """После клика на сниппет URL уходит на /maps/org/<id>. Возвращаем id."""
    try:
        # ждём смены URL
        for _ in range(10):
            cur = page.url
            m = ORG_ID_RE.search(cur)
            if m:
                return m.group(1)
            await page.wait_for_timeout(300)
    except Exception:
        pass
    return ""


def _extract_org_id(value: str) -> str:
    match = ORG_ID_RE.search(str(value or ""))
    return match.group(1) if match else ""


async def _snapshot_search_results(snippets: list, limit: int) -> list[dict]:
    """Copy stable cards before navigation can rerender the search DOM."""
    results: list[dict] = []
    seen_ids: set[str] = set()
    for snippet in snippets:
        if len(results) >= limit:
            break
        try:
            name = ""
            for selector in (
                ".search-business-snippet-view__title",
                ".search-snippet-view__title",
                "[class*='SnippetTitle']", "h3", "[class*='title']",
            ):
                element = await snippet.query_selector(selector)
                if element:
                    name = (await element.inner_text()).strip()
                    if name:
                        break
            if not name:
                continue

            address = ""
            for selector in (
                ".search-business-snippet-view__address",
                "[class*='address']",
            ):
                element = await snippet.query_selector(selector)
                if element:
                    address = (await element.inner_text()).strip()
                    if address:
                        break

            hrefs = await snippet.eval_on_selector_all(
                "a[href]", "elements => elements.map(element => element.href)"
            )
            source_url = ""
            org_id = ""
            for href in hrefs or []:
                candidate_id = _extract_org_id(href)
                if candidate_id:
                    org_id = candidate_id
                    source_url = href.split("?", 1)[0]
                    break
            # Without a canonical ID we cannot open contacts, deduplicate the
            # observation reliably, or distinguish a markup failure from a
            # successful scrape. Let source thresholds expose that failure.
            if not org_id or org_id in seen_ids:
                continue
            seen_ids.add(org_id)
            results.append({
                "name": name,
                "address": address,
                "org_id": org_id,
                "source_url": source_url,
            })
        except Exception:
            continue
    return results


async def _process_query(
    context, query_text: str, category: str, city: str, remaining: int = 0
):
    page = await context.new_page()
    try:
        url = f"https://yandex.ru/maps/?text={quote_plus(query_text)}"
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            print(f"  goto fail: {e}")
            return 0

        # ждём появления сниппетов
        try:
            await page.wait_for_selector(".search-snippet-view", timeout=15000)
        except Exception:
            await page.wait_for_timeout(4000)

        if await _has_captcha(page):
            print("  CAPTCHA, пропуск запроса")
            return 0

        try:
            per_query_limit = int(os.getenv("YANDEX_RESULTS_PER_QUERY", "100") or 100)
            max_scrolls = int(os.getenv("YANDEX_MAX_SCROLLS", "30") or 30)
        except ValueError:
            per_query_limit, max_scrolls = 100, 30
        if remaining:
            per_query_limit = min(per_query_limit, remaining)

        await _scroll_sidebar(page, n=max_scrolls)

        snippets = await page.query_selector_all(".search-snippet-view")
        print(f"  сниппетов: {len(snippets)}")

        # Clicking a card rerenders the search DOM and invalidates the other
        # ElementHandles. Snapshot canonical org links first and keep the
        # search page stationary while detail pages are visited separately.
        candidates = await _snapshot_search_results(snippets, per_query_limit)
        print(f"  стабильных карточек: {len(candidates)}")

        added = 0
        for i, candidate in enumerate(candidates):
            try:
                name = candidate["name"]
                address = candidate["address"]
                org_id = candidate["org_id"]
                details = {
                    "phone": "", "website": "", "email": "",
                    "all_phones": "", "all_websites": "", "all_emails": "",
                }
                if org_id:
                    details = await _scrape_org_page(context, org_id)

                if save_item({
                    "city": city,
                    "name": name,
                    "address": address,
                    "phone": details["phone"],
                    "email": details["email"],
                    "website": details["website"],
                    "all_phones": details["all_phones"],
                    "all_emails": details["all_emails"],
                    "all_websites": details["all_websites"],
                    "category": category,
                    "raw_category": category,
                    "matched_query": query_text,
                    "source": "Я.Карты",
                    "source_id": org_id,
                    "source_url": candidate["source_url"] or url,
                    "confidence": "0.95" if org_id else "0.65",
                    "quality_flags": "" if org_id else "missing_source_id|manual_review",
                    "parsed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                }):
                    added += 1

                await asyncio.sleep(random.uniform(0.6, 1.4))
            except Exception as e:
                print(f"  err snippet#{i}: {e}")
                continue

        return added
    finally:
        try:
            await page.close()
        except Exception:
            pass


async def run(context):
    print("\n=== Я.Карты ===")
    total = 0

    try:
        max_cities = int(os.getenv("MAX_CITIES") or os.getenv("YANDEX_MAX_CITIES") or "0")
        max_queries = int(os.getenv("MAX_QUERIES_PER_SOURCE") or os.getenv("YANDEX_MAX_QUERIES") or "0")
        max_items = int(os.getenv("MAX_ITEMS_PER_SOURCE") or os.getenv("YANDEX_MAX_ITEMS") or "0")
    except ValueError:
        max_cities = max_queries = max_items = 0

    cities = CITIES[:max_cities or None]
    queries = QUERIES[:max_queries or None]
    for q_tmpl, category in queries:
        for city in cities:
            if max_items and total >= max_items:
                break
            q = q_tmpl.format(city=city)
            print(f"\n[Я.Карты] {q}")
            try:
                remaining = max(0, max_items - total) if max_items else 0
                added = await _process_query(context, q, category, city, remaining)
                total += added
                print(f"  + {added}")
            except Exception as e:
                print(f"  CRIT: {e}")
            await asyncio.sleep(random.uniform(2.5, 5.0))
        if max_items and total >= max_items:
            break

    for q, category, city in EXTRA_QUERIES_GLOBAL if not max_queries else []:
        if max_items and total >= max_items:
            break
        print(f"\n[Я.Карты] {q}")
        try:
            remaining = max(0, max_items - total) if max_items else 0
            added = await _process_query(context, q, category, city, remaining)
            total += added
            print(f"  + {added}")
        except Exception as e:
            print(f"  CRIT: {e}")
        await asyncio.sleep(random.uniform(3.0, 5.0))

    print(f"\n[Я.Карты] всего новых: {total}")
    return total
