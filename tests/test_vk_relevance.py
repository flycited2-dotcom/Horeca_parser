from parsers import vk_groups
from parsers.vk_groups import _category_for, _group_relevance, _pick_address


def test_food_group_scores_above_barbershop():
    food, food_flags = _group_relevance(
        {"name": "Кафе Маяк", "activity": "Ресторан", "description": "Меню и доставка еды"},
        ["кафе"],
    )
    noise, noise_flags = _group_relevance(
        {"name": "Барбер клуб", "activity": "Барбершоп", "description": "Стрижки"},
        ["бар"],
    )
    assert food >= 0.7
    assert noise < 0.5
    assert "manual_review" in noise_flags
    assert "manual_review" not in food_flags


def test_vk_address_is_extracted():
    group = {"addresses": [{"city": {"title": "Ялта"}, "address": "ул. Морская, 1"}]}
    assert _pick_address(group) == "Ялта, ул. Морская, 1"


def test_query_falls_back_to_category():
    assert _category_for({"activity": "Сообщество"}, ["пиццерия"]) == "пиццерия"


def test_dry_run_never_emits_invalid_token_alert(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "1")
    vk_groups._token_alert_sent = False
    vk_groups._maybe_alert_token_dead(
        {"error_code": 5, "error_msg": "invalid access token"}
    )
    assert vk_groups._token_alert_sent is False
