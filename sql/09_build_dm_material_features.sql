CREATE OR REPLACE VIEW analytics.dm_material_features AS

WITH normalized AS (
    SELECT
        m.material_id,
        m.material_type,
        m.title,
        m.topics,
        m.tags,
        m.industries,
        m.payment_status,

        -- 1. Нормализация отраслей
        ARRAY(
            SELECT DISTINCT BTRIM(value)
            FROM regexp_split_to_table(
                COALESCE(m.industries, ''),
                ','
            ) AS value
            WHERE BTRIM(value) IN (
                'ECom',
                'Розница',
                'Услуги',
                'Строительство и недвижимость',
                'HoReСa',
                'Транспорт и логистика',
                'B2B',
                'Производство',
                'Оптовая торговля',
                'B2G'
            )
            ORDER BY BTRIM(value)
        ) AS industry_tags,

        -- 2. Определение уровня опыта
        CASE
            -- Сохраняем исходную разметку курсов
            WHEN m.material_type = 'course'
                 AND m.industries ILIKE '%Без опыта%'
                THEN 'beginner'

            WHEN m.material_type = 'course'
                 AND m.industries ILIKE '%С опытом%'
                THEN 'experienced'

            -- Материалы для опытных предпринимателей
            WHEN CONCAT_WS(' ', m.title, m.tags) ILIKE ANY (
                ARRAY[
                    '%масштабирован%',
                    '%оптимизац%',
                    '%юнит-экономик%',
                    '%юнит экономик%',
                    '%когортн%',
                    '%стратегическ%',
                    '%прогнозирован%'
                ]
            )
                THEN 'experienced'

            -- Материалы для начинающих предпринимателей
            WHEN CONCAT_WS(' ', m.title, m.tags) ILIKE ANY (
                ARRAY[
                    '%для начинающих%',
                    '%для новичков%',
                    '%с нуля%',
                    '%пошагов%',
                    '%основы %',
                    '%азбука %',
                    '%как открыть%',
                    '%как начать%',
                    '%что такое%'
                ]
            )
                THEN 'beginner'

            -- Недостаточно информации для классификации
            ELSE NULL
        END AS audience_experience,

        -- 3. Признак нового материала
        CASE
            WHEN m.industries LIKE '%NEW%'
                THEN TRUE
            ELSE FALSE
        END AS is_new

    FROM analytics.dm_materials m
)

SELECT *
FROM normalized;