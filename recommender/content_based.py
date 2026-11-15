
import os
import re
from pathlib import Path

import numpy as np
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ============================================================
# ALFA-COURSE | CONTENT-BASED RECOMMENDER
# TF-IDF + intent-aware ranking + персонализация
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DB_HOST = os.getenv("POSTGRES_HOST", "localhost")
DB_PORT = int(os.getenv("POSTGRES_PORT", "5433"))
DB_USER = os.getenv("POSTGRES_USER", "alfa_user")
DB_NAME = os.getenv("POSTGRES_DB", "alfa_course")

MIN_SIMILARITY = 0.08


TITLE_INDUSTRY_BONUS = 0.04
DESCRIPTION_INDUSTRY_BONUS = 0.015
CATEGORY_BONUS = 0.005
NORMALIZED_INDUSTRY_BONUS = 0.04

FORMAT_BONUS = 0.02
STAGE_BONUS = 0.025
EXPERIENCE_BONUS = 0.025


VALID_FORMATS = {"article", "course", "document"}

STAGE_TAGS = {
    "planning": "Старт бизнеса",
    "running": "Развитие бизнеса",
}

INDUSTRY_ALIASES = {
    "интернет-магазин": "ECom",
    "ecom": "ECom",
    "маркетплейсы": "ECom",
    "розница": "Розница",
    "розничная торговля": "Розница",
    "услуги": "Услуги",
    "кафе": "HoReСa",
    "horeca": "HoReСa",
    "производство": "Производство",
    "строительство": "Строительство и недвижимость",
    "логистика": "Транспорт и логистика",
    "оптовая торговля": "Оптовая торговля",
    "b2b": "B2B",
    "b2g": "B2G",
}

INDUSTRY_MAPPING = {
    "красота": {
        "categories": ["Услуги"],
        "keywords": [
            "салон красоты",
            "салонов красоты",
            "маникюр",
            "парикмахер",
            "косметолог",
            "бьюти",
        ],
    },
    "интернет-магазин": {
        "categories": ["ECom"],
        "keywords": [
            "интернет-магазин",
            "маркетплейс",
            "онлайн-магазин",
            "электронная коммерция",
        ],
    },
    "кафе": {
        "categories": ["HoReСa"],
        "keywords": [
            "кафе",
            "ресторан",
            "общепит",
            "кофейня",
        ],
    },
    "розница": {
        "categories": ["Розница"],
        "keywords": [
            "розничная торговля",
            "розничный магазин",
            "розничные продажи",
        ],
    },
}


# ============================================================
# НОРМАЛИЗАЦИЯ
# ============================================================

def normalize_text(value):
    text = str(value or "").lower().replace("ё", "е")
    return re.sub(r"\s+", " ", text).strip()


def normalize_preferred_formats(profile):
    profile = profile or {}

    values = profile.get("preferred_formats")

    if values is None:
        values = profile.get("preferred_format")

    if isinstance(values, str):
        values = [values]

    if not isinstance(values, (list, tuple, set)):
        return set()

    return {
        normalize_text(value)
        for value in values
        if normalize_text(value) in VALID_FORMATS
    }


def contains_phrase(text, phrase):
    text = normalize_text(text)
    phrase = normalize_text(phrase)

    if not phrase:
        return False

    words = phrase.split()

    pattern = (
        r"(?<!\w)"
        + r"\s+".join(
            re.escape(word) + r"\w*"
            for word in words
        )
        + r"(?!\w)"
    )

    return bool(re.search(pattern, text))


def has_any(text, fragments):
    text = normalize_text(text)

    return any(
        normalize_text(fragment) in text
        for fragment in fragments
    )


def matches_category(metadata, categories):
    if isinstance(metadata, (list, tuple, set)):
        values = metadata
    else:
        values = str(metadata or "").split(",")

    items = {
        normalize_text(value)
        for value in values
    }

    return any(
        normalize_text(category) in items
        for category in categories
    )


def matches_topic(material_topics, topic):
    return matches_category(material_topics, [topic])


def get_normalized_industry_bonus(material, industry):
    normalized_industry = INDUSTRY_ALIASES.get(
        normalize_text(industry)
    )

    if not normalized_industry:
        return 0.0, None

    industry_tags = material.get("industry_tags") or []

    if isinstance(industry_tags, str):
        industry_tags = industry_tags.split(",")

    if any(
        normalize_text(tag) == normalize_text(normalized_industry)
        for tag in industry_tags
    ):
        return (
            NORMALIZED_INDUSTRY_BONUS,
            "Материал соответствует вашей сфере бизнеса",
        )

    return 0.0, None


# ============================================================
# БИЗНЕС-ЦЕЛИ
# ============================================================

def is_coffee_goal(goal):
    goal = normalize_text(goal)

    return (
        "кофейн" in goal
        or (
            "кафе" in goal
            and has_any(goal, ["откры", "запуст", "начат"])
        )
    )


def get_goal_topics(goal: str) -> list[str]:
    goal = normalize_text(goal)

    # Составную цель не ограничиваем одной категорией.
    if is_coffee_goal(goal):
        return []

    if "налог" in goal:
        return [
            "Налоги и законы",
            "Финансы и учет",
            "Финансы",
        ]

    if "повторн" in goal and has_any(
        goal, ["покуп", "продаж"]
    ):
        return [
            "Продажи и переговоры",
            "Продажи",
            "Маркетинг",
            "Клиентский сервис",
        ]

    if has_any(goal, ["продаж", "клиент"]):
        return [
            "Продажи и переговоры",
            "Продажи",
            "Маркетинг",
            "Клиентский сервис",
        ]

    if has_any(goal, ["открыть", "запустить бизнес"]):
        return [
            "Старт бизнеса",
            "Первые шаги",
            "Регистрация бизнеса",
        ]

    if has_any(goal, ["команд", "сотрудник"]):
        return ["Управление командой"]

    return []


def has_direct_goal_match(material, goal):
    goal = normalize_text(goal)
    title = normalize_text(material.get("title"))

    if "продаж" in goal:
        return "продаж" in title

    return False


# ============================================================
# ПРЕДМЕТНЫЕ НАМЕРЕНИЯ
# ============================================================

INTENT_KEYWORDS = {
    "taxes": [
        "налог",
        "усн",
        "ндс",
        "аусн",
        "енс",
        "енп",
        "страхов",
        "декларац",
        "налогооблож",
        "фнс",
        "самозанят",
        "патентн",
    ],
    "retention": [
        "повторн",
        "удержан",
        "лояльност",
        "вернуть клиент",
        "возврат клиент",
        "рассылк",
        "crm",
    ],
    "product_returns": [
        "возврат",
        "невыкуп",
        "обмен товар",
        "претензи",
        "бракован",
        "качество товар",
    ],
    "inventory": [
        "склад",
        "товарн",
        "остат",
        "инвентаризац",
        "списани",
        "запас",
        "оборачиваемост",
        "ассортимент",
        "закуп",
    ],
}


def detect_goal_intent(goal):
    goal = normalize_text(goal)

    if "возврат" in goal and has_any(
        goal, ["товар", "покуп", "заказ", "магазин"]
    ):
        return "product_returns"

    if has_any(
        goal,
        [
            "склад",
            "инвентаризац",
            "товарн остат",
            "учет товар",
            "учет остат",
        ],
    ):
        return "inventory"

    if has_any(
        goal,
        ["налог", "налогооблож", "усн", "ндс", "самозанят"],
    ):
        return "taxes"

    if "повторн" in goal and has_any(
        goal, ["покуп", "продаж"]
    ):
        return "retention"

    return None


def get_intent_bonus(material, intent):
    if not intent:
        return 0.0

    title = normalize_text(material.get("title"))
    description = normalize_text(material.get("description"))

    if intent == "taxes":
        if has_any(
            title,
            [
                "налог",
                "усн",
                "ндс",
                "самозанят",
                "страхов",
                "патент",
            ],
        ):
            return 0.15

    if intent == "product_returns":
        if has_any(title, ["возврат", "невыкуп"]):
            return 0.25

    if intent == "inventory":
        if has_any(
            title,
            [
                "склад",
                "инвентаризац",
                "остат",
                "списани",
                "запас",
                "оборачиваемост",
                "abc-анализ",
                "товарн знак",
                "товарные знаки",
            ],
        ):
            return 0.25

    if intent == "retention":
        if has_any(
            title,
            ["повторн", "лояльност", "удержан", "рассылк"],
        ):
            return 0.15

    if has_any(
        description,
        INTENT_KEYWORDS.get(intent, []),
    ):
        return 0.05

    return 0.0


# ============================================================
# ЛОЖНЫЕ ТЕМАТИЧЕСКИЕ СОВПАДЕНИЯ
# ============================================================

def is_intent_relevant(material, intent):
    if not intent:
        return True

    title = normalize_text(material.get("title"))

    description = normalize_text(material.get("description"))
    topics = normalize_text(material.get("topics"))
    tags = normalize_text(material.get("tags"))

    text = " ".join([title, description, topics, tags])

    if intent == "product_returns":
        if has_any(
            title,
            [
                "налог",
                "переплат",
                "енс",
                "страхов",
                "возврат клиент",
                "вернуть клиент",
                "возвращать клиент",
                "возвращать предоплату за услуги",
                "возвращать предоплат",
                "возврат предоплат",
            ],
        ):
            return False

        return has_any(
            text,
            [
                "возврат товар",
                "возврат покуп",
                "возврат заказ",
                "возвратов",
                "возвраты",
                "невыкуп",
                "претензи",
                "бракован",
                "качество товар",
                "обмен товар",
                "политика возврат",
            ],
        )

    if intent == "inventory":
        if has_any(
            title,
            [
                "налог",
                "страхов",
                "увольнен",
                "денежных средств",
                "денежных",
                "наличных",
                "кассов",
                "растамож",
            ],
        ):
            return False

        return has_any(
            text,
            [
                "склад",
                "инвентаризац",
                "товарн",
                "остат",
                "запас",
                "списани",
                "закуп",
                "оборачиваемост",
                "ассортимент",
            ],
        )

    if intent == "taxes":
        if has_any(
            title,
            [
                "изобретен",
                "товарн знак",
                "интеллектуальн",
                "увол",
                "строительств",
                "разрешение на",
                "юридического адреса",
                "сопроводительное письмо",
                "честном знаке",
                "административн штраф",
                "расчетного счета",
            ],
        ):
            return False

        return has_any(
            text,
            [
                "налог",
                "усн",
                "ндс",
                "самозанят",
                "налогооблож",
                "страхов взнос",
                "енс",
                "фнс",
                "декларац",
                "патентн",
            ],
        )

    return True


def topic_score_adjustment(material, goal, intent):
    title = normalize_text(material.get("title"))
    goal = normalize_text(goal)

    score = 0.0

    if intent == "product_returns":
        if has_any(
            title,
            [
                "налог",
                "переплат",
                "енс",
                "возврат клиент",
                "вернуть клиент",
                "предоплат",
            ],
        ):
            score -= 0.65

        elif has_any(
            title,
            [
                "возврат товар",
                "возвраты",
                "возвратов",
                "невыкуп",
                "политика возврат",
            ],
        ):
            score += 0.32

        elif has_any(
            title,
            ["реклам", "маркетинг", "pop-up", "эквайринг"],
        ):
            score -= 0.20

    elif intent == "inventory":
        if has_any(
            title,
            [
                "склад",
                "товарно-материальн",
                "товарных",
                "остат",
                "запас",
                "оборачиваемост",
                "abc-анализ",
                "инвентаризац",
            ],
        ):
            score += 0.18

        if has_any(
            title,
            [
                "наличных",
                "денежных средств",
                "растамож",
                "налог",
                "кассов",
                "в общепите",
            ],
        ):
            score -= 0.65

    elif intent == "taxes":
        if has_any(
            title,
            [
                "налог",
                "усн",
                "ндс",
                "самозанят",
                "страхов",
                "налогооблож",
            ],
        ):
            score += 0.16

        if not is_intent_relevant(material, intent):
            score -= 0.65

    if has_any(
        goal,
        ["финанс", "сократить расход", "снизить расход"],
    ):
        if has_any(
            title,
            [
                "расход",
                "затрат",
                "себестоим",
                "учет",
                "бюджет",
                "финанс",
                "издерж",
                "бухуч",
            ],
        ):
            score += 0.12

        if has_any(
            title,
            ["госзакуп", "распределенная команда"],
        ):
            score -= 0.30

    return score


# ============================================================
# СОСТАВНОЙ ЗАПРОС: ОТКРЫТИЕ КОФЕЙНИ
# ============================================================

def coffee_material_group(material):
    """
    Определяет, какую часть запроса покрывает материал:
    opening — запуск заведения;
    marketing — привлечение клиентов;
    other — прочее.
    """

    title = normalize_text(material.get("title"))
    if has_any(
        title,
        [
            "ozon",
            "wildberries",
            "маркетплейс",
            "товарн знак",
        ],
    ):
        return "other"

    coffee_terms = [
        "кофейн",
        "кофе",
        "кафе",
        "общепит",
        "ресторан",
        "пекарн",
    ]

    opening_terms = [
        "как открыть",
        "открытие",
        "франшиз",
        "документы",
        "хассп",
        "требования",
        "запуск",
        "с нуля",
    ]

    marketing_terms = [
        "привлеч",
        "маркетинг",
        "реклам",
        "реферальн",
        "продвижен",
        "целевую аудитори",
        "первых клиент",
    ]

    if has_any(title, coffee_terms):
        return "opening"

    if has_any(title, opening_terms):
        return "opening"

    if has_any(title, marketing_terms):
        # Исключаем кадровое значение слова "привлечь".
        if has_any(
            title,
            ["сотрудник", "ответственност", "персонал"],
        ):
            return "other"

        return "marketing"

    return "other"


# ============================================================
# ЗАГРУЗКА МАТЕРИАЛОВ ИЗ POSTGRESQL
# ============================================================

def load_materials():
    query = """
        SELECT
            m.material_id::text AS material_id,
            m.material_type,
            m.title,
            COALESCE(m.description, '') AS description,
            COALESCE(m.topics, '') AS topics,
            COALESCE(m.tags, '') AS tags,
            COALESCE(m.industries, '') AS industries,
            m.url,
            m.payment_status,
            m.search_text,
            f.industry_tags,
            f.audience_experience,
            f.is_new
        FROM analytics.dm_materials AS m
        LEFT JOIN analytics.dm_material_features AS f
            ON m.material_id = f.material_id
        ORDER BY m.material_type, m.material_id
    """

    password = os.getenv("POSTGRES_PASSWORD")

    if not password:
        raise RuntimeError(
            "POSTGRES_PASSWORD не задан. Проверьте .env."
        )

    try:
        with psycopg.connect(
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=password,
            connect_timeout=10,
        ) as connection:
            with connection.cursor(
                row_factory=dict_row
            ) as cursor:
                cursor.execute(query)
                materials = cursor.fetchall()

    except psycopg.Error as exc:
        raise RuntimeError(
            "Не удалось загрузить материалы из PostgreSQL."
        ) from exc

    if not materials:
        raise RuntimeError("Каталог материалов пуст")

    return materials


def prepare_materials(raw_materials):
    cleaned = []
    seen_keys = set()
    seen_titles = set()

    for item in raw_materials:
        key = (
            normalize_text(item.get("material_type")),
            str(item.get("material_id") or "").strip(),
        )

        title = normalize_text(item.get("title"))

        if (
            not title
            or key in seen_keys
            or title in seen_titles
        ):
            continue

        seen_keys.add(key)
        seen_titles.add(title)

        material = dict(item)

        for field in (
            "description",
            "topics",
            "tags",
            "industries",
        ):
            material[field] = str(
                material.get(field) or ""
            ).strip()

        search_text = str(
            material.get("search_text") or ""
        ).strip()

        if not search_text or not material["description"]:
            search_text = " ".join(
                str(material.get(field) or "")
                for field in (
                    "title",
                    "description",
                    "topics",
                    "tags",
                    "industries",
                )
            )

        material["search_text"] = search_text

        cleaned.append(material)

    return cleaned


# ============================================================
# CONTENT-BASED RECOMMENDER
# ============================================================

class ContentBasedRecommender:

    def __init__(self, materials):
        self.materials = prepare_materials(materials)

        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            min_df=1,
            sublinear_tf=True,
            max_features=50000,
            lowercase=True,
        )

        texts = [
            material["search_text"]
            for material in self.materials
        ]

        self.matrix = self.vectorizer.fit_transform(texts)

    def get_industry_bonus(self, material, industry):
        industry = normalize_text(industry)
        config = INDUSTRY_MAPPING.get(industry)

        if not config:
            return 0.0, None

        if any(
            contains_phrase(material["title"], keyword)
            for keyword in config["keywords"]
        ):
            return (
                TITLE_INDUSTRY_BONUS,
                "Материал посвящен вашей сфере бизнеса",
            )

        extended_text = " ".join([
            material["description"],
            material["topics"],
            material["tags"],
        ])

        if any(
            contains_phrase(extended_text, keyword)
            for keyword in config["keywords"]
        ):
            return (
                DESCRIPTION_INDUSTRY_BONUS,
                "Материал затрагивает вашу сферу бизнеса",
            )

        if matches_category(
            material["industries"],
            config["categories"],
        ):
            return (
                CATEGORY_BONUS,
                "Материал относится к вашей отрасли",
            )

        return 0.0, None

    # --------------------------------------------------------
    # COLD START
    # --------------------------------------------------------

    def recommend_cold_start(self, top_k=5):
        if top_k <= 0:
            return []

        starter_materials = [
            (
                "Старт бизнеса",
                "Первый месяц после открытия ИП: что нужно сделать",
            ),
            (
                "Финансы и учет",
                "5 базовых документов для нового бизнеса",
            ),
            (
                "Маркетинг",
                "Личный бренд предпринимателя: практическое руководство",
            ),
            (
                "Продажи и переговоры",
                "Как правильно составить прайс-лист",
            ),
            (
                "Клиентский сервис",
                "Где и как вести учет клиентов",
            ),
        ]

        materials_by_title = {}

        for material in self.materials:
            title = normalize_text(material["title"])
            materials_by_title.setdefault(title, []).append(material)

        recommendations = []
        used_ids = set()

        for topic, title in starter_materials:
            candidates = materials_by_title.get(
                normalize_text(title), []
            )

            candidates = [
                material
                for material in candidates
                if material["material_type"] == "article"
                and matches_topic(material["topics"], topic)
            ]

            if not candidates:
                continue

            material = candidates[0]

            if material["material_id"] in used_ids:
                continue

            used_ids.add(material["material_id"])

            recommendations.append({
                "material_id": material["material_id"],
                "material_type": material["material_type"],
                "title": material["title"],
                "url": material["url"],
                "payment_status": material["payment_status"],
                "topics": material.get("topics", ""),
                "industries": material.get("industries", ""),
                "similarity": None,
                "score": None,
                "reasons": [
                    f"Рекомендуем для знакомства с темой: {topic}"
                ],
                "next_step": (
                    "Изучите материал или укажите "
                    "свою бизнес-задачу для персонального подбора"
                ),
            })

        # Если редактор переименовал стартовые статьи, не возвращаем
        # пустую подборку: выбираем доступные карточки по темам.
        if len(recommendations) < top_k:
            for topic in ["Старт бизнеса", "Финансы и учет", "Маркетинг", "Продажи", "Клиенты"]:
                for material in self.materials:
                    if len(recommendations) >= top_k:
                        break
                    if material["material_id"] in used_ids:
                        continue
                    if material["material_type"] != "article":
                        continue
                    if not matches_topic(material.get("topics", ""), topic):
                        continue
                    used_ids.add(material["material_id"])
                    recommendations.append({
                        "material_id": material["material_id"],
                        "material_type": material["material_type"],
                        "title": material["title"],
                        "url": material["url"],
                        "payment_status": material["payment_status"],
                        "topics": material.get("topics", ""),
                        "industries": material.get("industries", ""),
                        "similarity": None,
                        "score": None,
                        "reasons": [f"Стартовая подборка по теме: {topic}"],
                        "next_step": "Укажите бизнес-задачу для более точного подбора",
                    })
        # Резерв на случай отсутствия подходящих тематических карточек.
        if len(recommendations) < top_k:
            for material in self.materials:
                if len(recommendations) >= top_k:
                    break
                if material["material_id"] in used_ids:
                    continue
                used_ids.add(material["material_id"])
                recommendations.append({
                    "material_id": material["material_id"],
                    "material_type": material["material_type"],
                    "title": material["title"],
                    "url": material["url"],
                    "payment_status": material["payment_status"],
                    "topics": material.get("topics", ""),
                    "industries": material.get("industries", ""),
                    "similarity": None,
                    "score": None,
                    "reasons": ["Стартовая подборка для нового предпринимателя"],
                    "next_step": "Укажите бизнес-задачу для более точного подбора",
                })
        return recommendations[:top_k]

    # --------------------------------------------------------
    # ОСНОВНОЕ РАНЖИРОВАНИЕ
    # --------------------------------------------------------

    def recommend(self, profile, top_k=5):
        if top_k <= 0:
            return []

        profile = profile or {}

        goal = normalize_text(profile.get("goal"))
        industry = normalize_text(profile.get("industry"))

        if industry in ("салон красоты", "салоны красоты", "бьюти"):
            industry = "красота"
        business_stage = normalize_text(
            profile.get("business_stage")
        )
        experience = normalize_text(
            profile.get("experience")
        )

        preferred_formats = normalize_preferred_formats(profile)
        allowed_topics = get_goal_topics(goal)
        goal_intent = detect_goal_intent(goal)
        coffee_goal = is_coffee_goal(goal)

        if not goal:
            return self.recommend_cold_start(top_k)

        # ----------------------------------------------------
        # ТЕКСТОВОЕ СООТВЕТСТВИЕ TF-IDF
        # ----------------------------------------------------

        if coffee_goal:
            # Вместо одного перегруженного запроса
            # ищем два самостоятельных смысловых направления.
            opening_query = (
                "открыть кофейню кафе общепит "
                "запуск заведения документы оборудование"
            )

            marketing_query = (
                "привлечь первых клиентов "
                "маркетинг реклама продвижение "
                "реферальная программа"
            )

            opening_similarity = cosine_similarity(
                self.vectorizer.transform([opening_query]),
                self.matrix,
            ).ravel()

            marketing_similarity = cosine_similarity(
                self.vectorizer.transform([marketing_query]),
                self.matrix,
            ).ravel()

            # Обе части имеют самостоятельную значимость.
            similarities = np.maximum(
                opening_similarity,
                marketing_similarity,
            )

        else:
            query_text = goal

            if goal_intent == "product_returns":
                query_text += (
                    " возвраты товаров невыкупы "
                    "причины возвратов покупателей"
                )

            elif goal_intent == "inventory":
                query_text += (
                    " склад товарные остатки "
                    "инвентаризация запасы"
                )

            similarities = cosine_similarity(
                self.vectorizer.transform([query_text]),
                self.matrix,
            ).ravel()

        scores = similarities.copy()
        industry_reasons = {}

        # ----------------------------------------------------
        # БОНУСЫ И ШТРАФЫ
        # ----------------------------------------------------

        for idx, material in enumerate(self.materials):
            similarity = float(similarities[idx])

            if similarity < MIN_SIMILARITY:
                continue

            confidence = min(
                1.0,
                similarity / 0.20,
            )

            industry_bonus, industry_reason = (
                self.get_industry_bonus(material, industry)
            )

            normalized_bonus, normalized_reason = (
                get_normalized_industry_bonus(
                    material, industry
                )
            )

            best_industry_bonus = max(
                industry_bonus,
                normalized_bonus,
            )

            scores[idx] += best_industry_bonus * confidence

            # Снижаем рейтинг материалов,
            # явно относящихся к другой отрасли.
            title = normalize_text(material.get("title", ""))

            if industry == "интернет-магазин":
                if has_any(title, [
                    "салон красоты",
                    "парикмахер",
                    "маникюр",
                    "косметолог",
                ]):
                    scores[idx] -= 0.15 * confidence

            elif industry == "красота":
                if has_any(title, [
                    "интернет-магазин",
                    "маркетплейс",
                    "пункт выдачи заказов",
                ]):
                    scores[idx] -= 0.15 * confidence

            if normalized_bonus > industry_bonus:
                industry_reasons[idx] = normalized_reason
            elif industry_bonus > 0:
                industry_reasons[idx] = industry_reason

            scores[idx] += (
                get_intent_bonus(material, goal_intent)
                * confidence
            )

            scores[idx] += (
                topic_score_adjustment(
                    material, goal, goal_intent
                )
                * confidence
            )

            # Узкие цели: сначала предметная релевантность.
            if (
                goal_intent
                and not is_intent_relevant(
                    material, goal_intent
                )
            ):
                scores[idx] -= 0.35 * confidence

            # Дополнительная обработка открытия кофейни.
            if coffee_goal:
                group = coffee_material_group(material)

                if group == "opening":
                    scores[idx] += (
                        0.12
                        + 0.18 * float(opening_similarity[idx])
                    ) * confidence

                elif group == "marketing":
                    scores[idx] += (
                        0.10
                        + 0.15 * float(marketing_similarity[idx])
                    ) * confidence

                else:
                    scores[idx] -= 0.12 * confidence

            # Стадия бизнеса.
            stage_tag = STAGE_TAGS.get(business_stage)

            if (
                stage_tag
                and matches_category(
                    material.get("tags", ""),
                    [stage_tag],
                )
            ):
                scores[idx] += STAGE_BONUS * confidence

            # Опыт.
            if (
                experience
                and material.get("audience_experience")
                == experience
            ):
                scores[idx] += EXPERIENCE_BONUS * confidence

            # Предпочтительный формат.
            material_format = normalize_text(
                material["material_type"]
            )

            if material_format in preferred_formats:
                scores[idx] += FORMAT_BONUS * confidence

        # Персонализация не должна полностью
        # переопределять текстовую релевантность.
        max_personalization_bonus = 0.04

        scores = np.minimum(
            scores,
            similarities + max_personalization_bonus,
        )


        # Штраф за явно чужую отрасль.
        # Применяем после ограничения бонусов.
        for idx, material in enumerate(self.materials):
            if similarities[idx] < MIN_SIMILARITY:
                continue

            title = normalize_text(material.get("title", ""))

            if industry == "интернет-магазин":
                if any(phrase in title for phrase in [
                    "салон",
                    "парикмахер",
                    "маникюр",
                    "косметолог",
                ]):
                    scores[idx] -= 0.12

            elif industry == "красота":
                if any(phrase in title for phrase in [
                    "интернет-магазин",
                    "маркетплейс",
                    "пункт выдачи заказов",
                ]):
                    scores[idx] -= 0.12


        # ----------------------------------------------------
        # ФИЛЬТРАЦИЯ КАНДИДАТОВ
        # ----------------------------------------------------

        ranked_indices = np.argsort(
            -scores,
            kind="stable",
        )

        eligible_indices = []

        for raw_idx in ranked_indices:
            idx = int(raw_idx)
            similarity = float(similarities[idx])

            if similarity < MIN_SIMILARITY:
                continue

            material = self.materials[idx]

            topic_match = any(
                matches_topic(material["topics"], topic)
                for topic in allowed_topics
            )

            direct_match = has_direct_goal_match(
                material, goal
            )

            if allowed_topics and (topic_match or direct_match):
                scores[idx] += 0.015 * min(
                    1.0,
                    similarity / 0.20,
                )


            # Жестко исключаем только заведомо
            # ложные совпадения по узким запросам.
            title = normalize_text(material.get("title"))

            if goal_intent == "product_returns":
                if has_any(
                    title,
                    [
                        "налог",
                        "переплат",
                        "енс",
                        "возврат клиент",
                        "вернуть клиент",
                        "предоплату за услуги",
                    ],
                ):
                    continue


            if goal_intent == "inventory":
                # Исключаем статьи о регистрации товарных знаков.
                # Они не относятся к складскому учёту.
                if "товарн" in title and "знак" in title:
                    continue

                if not is_intent_relevant(material, goal_intent):
                    continue


            if goal_intent == "taxes":
                if not is_intent_relevant(
                    material, goal_intent
                ):
                    continue

            eligible_indices.append(idx)

        # ----------------------------------------------------
        # БАЛАНС ДВУХ ЦЕЛЕЙ ДЛЯ КОФЕЙНИ
        # ----------------------------------------------------

        if coffee_goal:
            opening_indices = [
                idx
                for idx in eligible_indices
                if coffee_material_group(
                    self.materials[idx]
                ) == "opening"
            ]

            marketing_indices = [
                idx
                for idx in eligible_indices
                if coffee_material_group(
                    self.materials[idx]
                ) == "marketing"
            ]

            # Для Top-10 стремимся показать примерно
            # половину материалов про открытие,
            # половину — про привлечение клиентов.
            opening_target = (top_k + 1) // 2
            marketing_target = top_k - opening_target

            opening_selected = opening_indices[:opening_target]
            marketing_selected = marketing_indices[:marketing_target]

            selected_indices = []
            used_indices = set()

            # Чередуем две части бизнес-задачи.
            max_length = max(
                len(opening_selected),
                len(marketing_selected),
            )

            for position in range(max_length):
                for group in (
                    opening_selected,
                    marketing_selected,
                ):
                    if position < len(group):
                        idx = group[position]

                        if idx not in used_indices:
                            selected_indices.append(idx)
                            used_indices.add(idx)

            # Если в каталоге мало материалов одной
            # группы, дополняем обычным рейтингом.
            for idx in eligible_indices:
                if len(selected_indices) >= top_k:
                    break

                if idx not in used_indices:
                    selected_indices.append(idx)
                    used_indices.add(idx)

        else:
            selected_indices = eligible_indices[:top_k]

        # ----------------------------------------------------
        # ФОРМИРОВАНИЕ ОТВЕТА
        # ----------------------------------------------------

        recommendations = []

        for idx in selected_indices[:top_k]:
            material = self.materials[idx]

            reasons = [
                "Материал связан с вашей бизнес-задачей"
            ]

            if idx in industry_reasons:
                reasons.append(industry_reasons[idx])

            material_format = normalize_text(
                material["material_type"]
            )

            if material_format in preferred_formats:
                reasons.append(
                    "Соответствует предпочитаемому формату"
                )

            stage_tag = STAGE_TAGS.get(business_stage)

            if (
                stage_tag
                and matches_category(
                    material.get("tags", ""),
                    [stage_tag],
                )
            ):
                reasons.append(
                    "Учитывает стадию вашего бизнеса"
                )

            if (
                experience
                and material.get("audience_experience")
                == experience
            ):
                reasons.append(
                    "Соответствует вашему уровню опыта"
                )

            if coffee_goal:
                group = coffee_material_group(material)

                if group == "opening":
                    reasons.append(
                        "Помогает разобраться с открытием бизнеса"
                    )

                elif group == "marketing":
                    reasons.append(
                        "Помогает привлекать первых клиентов"
                    )

            recommendations.append({
                "material_id": material["material_id"],
                "material_type": material["material_type"],
                "title": material["title"],
                "industry_tags": (
                    material.get("industry_tags") or []
                ),
                "audience_experience": material.get(
                    "audience_experience"
                ),
                "url": material.get("url"),
                "payment_status": material.get(
                    "payment_status"
                ),
                "topics": material.get("topics", ""),
                "industries": material.get(
                    "industries", ""
                ),
                "similarity": round(
                    float(similarities[idx]), 4
                ),
                "score": round(
                    float(scores[idx]), 4
                ),
                "reasons": reasons,
                "next_step": (
                    "Откройте материал, чтобы "
                    "изучить рекомендации подробнее"
                ),
            })

        return recommendations


# ============================================================
# РУЧНАЯ ПРОВЕРКА
# ============================================================

if __name__ == "__main__":
    print("Loading materials from PostgreSQL...")

    materials = load_materials()

    print(f"Loaded {len(materials)} materials")
    print("Building TF-IDF index...")

    recommender = ContentBasedRecommender(materials)

    test_profiles = [
        {
            "goal": "Увеличить продажи",
            "industry": "розница",
            "preferred_formats": ["course"],
        },
        {
            "goal": (
                "Хочу открыть небольшую кофейню "
                "и привлечь первых клиентов"
            ),
            "industry": "кафе",
        },
        {
            "goal": (
                "Как сократить количество возвратов "
                "товаров в интернет-магазине?"
            ),
            "industry": "интернет-магазин",
        },
        {
            "goal": (
                "Как автоматизировать учет товаров "
                "и уменьшить ошибки на складе?"
            ),
            "industry": "розница",
        },
    ]

    for profile in test_profiles:
        print("\n" + "=" * 60)
        print(profile["goal"])
        print("=" * 60)

        recommendations = recommender.recommend(
            profile,
            top_k=10,
        )

        for position, item in enumerate(
            recommendations,
            start=1,
        ):
            print(
                f"{position}. {item['title']} "
                f"({item['material_type']})"
            )
