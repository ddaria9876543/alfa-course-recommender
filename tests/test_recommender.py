
import pytest

from recommender.service import get_recommendations
from recommender.content_based import (
    detect_goal_intent,
    is_intent_relevant,
)


@pytest.fixture(scope="module")
def recommend():
    """Загружает модель один раз для всех тестов."""

    def _recommend(goal, **kwargs):
        result = get_recommendations(
            profile={"goal": goal, **kwargs},
            top_k=10,
        )
        return result["recommendations"]

    return _recommend


@pytest.mark.parametrize(
    "goal",
    [
        "Увеличить продажи",
        "Привлечь новых клиентов",
        "Открыть свой бизнес",
        "Разобраться с налогами",
        "Наладить управление командой",
        "Увеличить повторные покупки",
    ],
)
def test_recommendations_not_empty(recommend, goal):
    items = recommend(goal)

    assert len(items) > 0
    assert len(items) <= 10


def test_no_duplicates(recommend):
    items = recommend("Увеличить продажи")

    ids = [item["material_id"] for item in items]

    assert len(ids) == len(set(ids))


def test_material_fields(recommend):
    items = recommend("Увеличить продажи")

    for item in items:
        assert item["material_id"]
        assert item["title"]
        assert item["material_type"] in {
            "article",
            "course",
            "document",
        }


def test_preferred_courses(recommend):
    items = recommend(
        "Увеличить продажи",
        preferred_formats=["course"],
    )

    assert any(
        item["material_type"] == "course"
        for item in items
    )


def test_preferred_articles(recommend):
    items = recommend(
        "Увеличить продажи",
        preferred_formats=["article"],
    )

    assert any(
        item["material_type"] == "article"
        for item in items
    )


def test_experience_changes_ranking(recommend):
    beginner = recommend(
        "Открыть бизнес",
        experience="beginner",
    )

    experienced = recommend(
        "Открыть бизнес",
        experience="experienced",
    )

    beginner_ids = [
        item["material_id"] for item in beginner
    ]
    experienced_ids = [
        item["material_id"] for item in experienced
    ]

    assert beginner_ids != experienced_ids


def test_business_stage_changes_ranking(recommend):
    planning = recommend(
        "Открыть бизнес",
        business_stage="planning",
    )

    running = recommend(
        "Открыть бизнес",
        business_stage="running",
    )

    planning_ids = [
        item["material_id"] for item in planning
    ]
    running_ids = [
        item["material_id"] for item in running
    ]

    assert planning_ids != running_ids


def test_inventory_intent():
    assert detect_goal_intent(
        "Как автоматизировать учёт товаров на складе?"
    ) == "inventory"


def test_returns_intent():
    assert detect_goal_intent(
        "Как сократить возвраты товаров?"
    ) == "product_returns"


def test_taxes_intent():
    assert detect_goal_intent(
        "Разобраться с налогами"
    ) == "taxes"


def test_tax_article_not_relevant_to_inventory():
    material = {
        "title": "Способы уменьшить налоговую нагрузку",
        "description": "",
        "topics": "",
        "tags": "",
    }

    assert not is_intent_relevant(
        material,
        "inventory",
    )
