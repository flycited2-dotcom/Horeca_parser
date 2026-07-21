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
