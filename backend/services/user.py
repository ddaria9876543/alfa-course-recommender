"""Демонстрационные предприниматели; реальные профили не раскрываются."""

DEMO_USERS = [
    {"id": 1, "name": "Новый предприниматель", "role": "Планирует открыть бизнес", "skills": [], "goal": "Запустить собственный бизнес"},
    {"id": 2, "name": "Опытный предприниматель", "role": "Развивает малый бизнес", "skills": ["Маркетинг", "Продажи"], "goal": "Увеличить продажи"},
]


def get_demo_users():
    return DEMO_USERS


def get_user_by_id(user_id: int):
    return next((user for user in DEMO_USERS if user["id"] == user_id), None)
