
import csv
from pathlib import Path

from recommender.service import get_recommendations

PROFILES = {
    "A_Открытие_бизнеса": {
        "goal": "Открыть бизнес",
        "industry": "услуги",
        "business_stage": "planning",
        "experience": "beginner",
    },
    "B_Продажи_розница": {
        "goal": "Увеличить продажи",
        "industry": "розница",
        "business_stage": "running",
        "experience": "experienced",
    },
    "C_Маркетинг_ECom": {
        "goal": "Привлечь клиентов",
        "industry": "интернет-магазин",
        "business_stage": "running",
        "experience": "beginner",
    },
    "D_Финансы": {
        "goal": "Разобраться с финансами и сократить расходы",
        "industry": "услуги",
        "business_stage": "running",
        "experience": "beginner",
    },
    "E_Команда": {
        "goal": "Управление сотрудниками",
        "industry": "услуги",
        "business_stage": "running",
        "experience": "experienced",
    },
    "F_Кофейня": {
        "goal": "Хочу открыть небольшую кофейню и привлечь первых клиентов",
        "industry": "кафе",
    },
    "G_Возвраты": {
        "goal": "Как сократить количество возвратов товаров в интернет-магазине?",
        "industry": "интернет-магазин",
    },
    "H_Склад": {
        "goal": "Как автоматизировать учёт товаров и уменьшить ошибки на складе?",
        "industry": "розница",
    },
    "I_Налоги": {
        "goal": "Разобраться с налогами",
        "industry": "услуги",
        "business_stage": "planning",
        "experience": "beginner",
    },
    "J_Повторные_продажи": {
        "goal": "Хочу увеличить повторные продажи и снизить расходы на привлечение клиентов",
        "industry": "розница",
    },
}

OUTPUT = Path("evaluation/qa_regression_results.csv")
rows = []

for name, profile in PROFILES.items():
    response = get_recommendations(
        profile=profile,
        top_k=10,
    )
    items = response["recommendations"]

    print(f"\n{'=' * 60}")
    print(f"{name} | Найдено: {len(items)}/10")
    print("=" * 60)

    for position, item in enumerate(items, start=1):
        print(f"{position}. {item['title']}")

        rows.append({
            "profile": name,
            "position": position,
            "material_id": item["material_id"],
            "material_type": item["material_type"],
            "title": item["title"],
            "score": item["score"],
            "similarity": item["similarity"],
            "manual_relevance_0_1_2": "",
        })

OUTPUT.parent.mkdir(parents=True, exist_ok=True)

with OUTPUT.open(
    "w",
    encoding="utf-8-sig",
    newline="",
) as file:
    writer = csv.DictWriter(
        file,
        fieldnames=[
            "profile",
            "position",
            "material_id",
            "material_type",
            "title",
            "score",
            "similarity",
            "manual_relevance_0_1_2",
        ],
    )
    writer.writeheader()
    writer.writerows(rows)

print(f"\nСохранено: {OUTPUT}")
print(f"Всего рекомендаций: {len(rows)}")
