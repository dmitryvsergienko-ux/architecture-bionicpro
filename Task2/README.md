# Задание 2. Разработка сервиса отчётов

Пилот протеза получает отчёт о работе своего протеза. Отчёт собирается заранее:
Airflow объединяет телеметрию с датчиков и данные о клиентах из CRM в витрину
ClickHouse, а `reports-api` отдаёт из неё готовые агрегаты.

## Задача 1. Архитектура решения

| Файл | Что показывает |
|---|---|
| [reports-architecture.drawio](reports-architecture.drawio) · [SVG](reports-architecture.svg) | Контур отчётности целиком: источники, ETL, OLAP, сервис отчётов, путь пользователя |
| [etl-flow.drawio](etl-flow.drawio) · [SVG](etl-flow.svg) | Задачи DAG, их источники и приёмники, свойства расписания |

![Контур отчётности](reports-architecture.svg)

![Поток ETL](etl-flow.svg)

Зелёным выделено то, что добавлено этим заданием.

Ключевая идея: **в момент запроса никаких вычислений не происходит**. Телеметрия
пишется в `telemetry_raw` потоком с устройств, Airflow раз в час подтягивает из CRM
справочники и пересобирает витрину `report_user_daily`, а `reports-api` на запрос
пользователя читает один диапазон засечек по ключу и отдаёт готовые числа.

## Задача 2. Airflow DAG и витрина

DAG: [`airflow/dags/crm_to_olap_report_mart.py`](../airflow/dags/crm_to_olap_report_mart.py)

| Задача | Что делает |
|---|---|
| `ensure_schema` | `CREATE TABLE IF NOT EXISTS` для всех таблиц OLAP |
| `extract_crm_clients` | CRM (PostgreSQL) → `crm_clients` |
| `extract_crm_prosthetics` | CRM (PostgreSQL) → `crm_prosthetics` |
| `build_report_mart` | `INSERT ... SELECT`: телеметрия за окно, `JOIN` со справочниками, агрегация по суткам и протезу |
| `check_mart` | Витрина непуста, у каждой строки заполнен пользователь |
| `publish_watermark` | Публикует границу готовности витрины |

**Расписание:** `0 * * * *` — каждый час, `catchup = false`, `max_active_runs = 1`.
Витрина суточная, но пересобирается чаще, чтобы отчёт за текущие сутки не отставал.

**Окно пересборки — 7 суток.** Телеметрия может доезжать с задержкой (протез был вне
сети), поэтому каждый запуск переписывает хвост, а не только текущий день.

**Идемпотентность.** `report_user_daily` — `ReplacingMergeTree(built_at)` с ключом
`(keycloak_username, report_date, prosthetic_id)`. Повторный запуск вставляет строки
с тем же ключом и более новым `built_at`, затем `OPTIMIZE ... FINAL` схлопывает дубли.
Мутации `ALTER ... DELETE` не нужны.

**Согласие на сбор данных.** В витрину попадают только протезы с `telemetry_optin = 1`:
пользователь, отключивший сбор, из отчётности исчезает.

### Структура витрины

```sql
CREATE TABLE bionicpro.report_user_daily
(
    keycloak_username   String,        -- связь с субъектом токена
    report_date         Date,
    prosthetic_id       UUID,
    client_id           UUID,
    full_name           String,
    country             LowCardinality(String),
    model               String,
    serial_number       String,
    events_total        UInt64,
    gestures_recognized UInt64,        -- confidence >= 0.6
    avg_confidence      Float32,
    avg_latency_ms      Float32,
    p95_latency_ms      Float32,
    max_latency_ms      UInt16,
    slow_events         UInt64,        -- задержка > 100 мс, целевой порог протеза
    avg_battery_pct     Float32,
    min_battery_pct     UInt8,
    errors_total        UInt64,
    top_gesture         String,
    built_at            DateTime
)
ENGINE = ReplacingMergeTree(built_at)
PARTITION BY toYYYYMM(report_date)
ORDER BY (keycloak_username, report_date, prosthetic_id);
```

Ключ сортировки начинается с `keycloak_username` — именно по нему приходит запрос
«отчёт по одному пользователю». Первичный индекс ClickHouse разреженный и строится
по префиксу ключа сортировки, поэтому такой запрос читает один непрерывный диапазон
засечек вместо полного сканирования. `report_date` вторым полем даёт дешёвое сужение
по периоду, `PARTITION BY toYYYYMM` отсекает лишние месяцы целиком.

Витрина денормализована сознательно: ФИО, модель и серийный номер лежат прямо в
строке, чтобы отчёт не требовал соединений в момент запроса.

## Задача 3. Бэкенд `reports-api`

Python 3.12, FastAPI — [`reports-api/`](../reports-api).

| Метод | Назначение |
|---|---|
| `GET /reports?days=30&format=json` | Отчёт по владельцу токена в JSON |
| `GET /reports?days=30&format=csv` | Тот же отчёт файлом CSV (с BOM, открывается в Excel) |
| `GET /reports/me` | Чем сервис считает вызывающего: username, роли, `region`, `prosthetic_ids` |
| `GET /healthz` | Живость сервиса и доступность OLAP |

Ответ содержит блок `totals` (сводка за период), `prosthetics` (разрез по каждому
протезу) и `daily` (посуточные строки витрины).

Запрос к ClickHouse — параметризованный `SELECT` из витрины, без соединений и
пересчётов: [`reports-api/app/olap.py`](../reports-api/app/olap.py).

### Отчёт только за обработанный ETL период

Пользователь может запросить период, которого в OLAP ещё нет. Отдавать за него
пустоту нельзя — это выглядит как «протез не работал».

Последняя задача DAG пишет в `etl_watermark` дату, до которой витрина доведена.
`reports-api` перед запросом читает эту отметку и:

* усекает верхнюю границу периода до `ready_through`, добавляя в ответ поле `notice`
  с объяснением и `data_ready_through`;
* если запрошенный период целиком правее отметки — возвращает пустой отчёт с явным
  пояснением, а не молча ноль;
* если отметки нет вообще (DAG ещё ни разу не отработал успешно) — отвечает `503`,
  а не пустым отчётом.

В ответе одновременно присутствуют `requested_period` (что просил пользователь) и
`period` (за что реально построен отчёт).

## Задача 4. Ограничение доступа

Три независимых рубежа:

1. **Аутентификация.** `reports-api` — ресурс-сервер OAuth 2.0. Токен проверяется по
   JWKS Keycloak: подпись RS256, `iss`, `aud = reports-api`, `exp`. Без токена или с
   некорректным токеном — `401`.
2. **Авторизация по роли.** Нужна realm-роль `prothetic_user`. У `user1` и `admin1`
   её нет — они получают `403`.
3. **Владение ресурсом.** Личность берётся **только** из `preferred_username`
   подписанного токена. Параметр запроса не может её изменить: если передать
   `?username=` с чужим именем, сервис возвращает `403` и пишет предупреждение в лог.
   Молчаливой подмены на свой отчёт нет — иначе попытка доступа к чужим данным
   осталась бы незаметной.

Административного обхода нет: роль `administrator` не даёт доступа к чужим отчётам.

Реализация: [`reports-api/app/auth.py`](../reports-api/app/auth.py),
[`reports-api/app/main.py`](../reports-api/app/main.py).

## Задача 5. Кнопка в UI

[`frontend/src/components/ReportPage.tsx`](../frontend/src/components/ReportPage.tsx):

* выбор периода — 7, 30 или 90 дней;
* **«Сформировать отчёт»** — вызывает эндпоинт и показывает сводку: события, средняя
  и p95 задержка, доля событий медленнее 100 мс, разрез по протезам;
* **«Скачать CSV»** — тот же эндпоинт с `format=csv`, файл сохраняется через Blob;
* если у пользователя нет роли `prothetic_user`, кнопки не показываются и выводится
  пояснение;
* если период усечён по готовности витрины, показывается баннер с `notice`.

Фронтенд не является OAuth-клиентом: `keycloak-js` удалён, запросы идут в Auth BFF
с сессионной cookie и заголовком `X-CSRF-Token`.

## Как запустить

```bash
docker compose up -d --build
```

| Сервис | Адрес | Учётные данные |
|---|---|---|
| Портал отчётов | http://localhost:3000 | `prothetic1` / `prothetic123` |
| Keycloak | http://localhost:8080 | `admin` / `admin` |
| Airflow | http://localhost:8082 | `admin` / `admin` |
| reports-api | http://localhost:8000/docs | требуется Bearer-токен |
| ClickHouse | http://localhost:8123 | `default`, без пароля |

Телеметрия за 30 суток генерируется контейнером `telemetry-seeder` при первом старте,
DAG включён и отрабатывает сам по ближайшему расписанию.

Пользователи для проверки: `prothetic1` (два протеза), `prothetic2`, `prothetic3` —
роль `prothetic_user`; `user1` — роль `user`, отчёты недоступны.

## Проверка

Стенд прогонялся целиком. Что подтверждено на работающем окружении:

| Проверка | Результат |
|---|---|
| Телеметрия сгенерирована | 45 876 событий за 30 суток по 4 протезам |
| DAG отработал по расписанию, без ручного запуска | `success`, 6 задач |
| Витрина построена | 32 строки: 8 суток × 4 протеза |
| Отметка готовности опубликована | `etl_watermark.ready_through = 2026-08-29` |
| Вход через BFF | обмен кода по back-channel, `Сессия открыта для prothetic1` |
| Отчёт в UI за 7, 30 и 90 дней | `GET /reports` → `200` |
| Выгрузка CSV | `GET /reports?format=csv` → `200`, файл скачивается |
| `/reports` без токена | `401` |
| `/reports` с некорректным токеном | `401`, токен отклонён на проверке подписи |
| `/api/reports` без сессии | `401` |
| Вход под `user1` без роли `prothetic_user` | кнопки отчёта не отрисованы, показано пояснение |
| Прямой вызов эндпоинта из-под `user1` в обход интерфейса | `403`; запрос прошёл BFF и отклонён ресурс-сервером: `Отказ по роли: user1, роли ['user']` |
| Запрос чужого отчёта из-под `prothetic1` (`?username=prothetic2`) | `403`; в логе `Отказ в доступе: prothetic1 пытался получить отчёт пользователя prothetic2` |

Все три рубежа — аутентификация, роль и владение ресурсом — подтверждены на работающем
стенде, причём отказы приходят от `reports-api`, а не от интерфейса: скрытие кнопок в UI
является удобством, а не механизмом защиты.

Команды для повторной проверки:

```bash
docker compose exec clickhouse clickhouse-client -q "SELECT keycloak_username, count() FROM bionicpro.report_user_daily FINAL GROUP BY keycloak_username"
```

```bash
curl -i http://localhost:8000/reports
```

```bash
curl -i http://localhost:8001/api/reports
```

Проверка запрета на чужой отчёт — в консоли браузера при открытой сессии:

```javascript
fetch('http://localhost:8001/api/reports?format=json&days=30&username=prothetic2',{credentials:'include',headers:{'X-CSRF-Token':document.cookie.match(/__Host-bp_csrf=([^;]*)/)[1]}}).then(r=>console.log(r.status))
```

Ожидаемый ответ — `403`, в логах `reports-api` появляется предупреждение с именем
инициатора и запрошенного пользователя.

Проверка ограничения по роли: войти под `user1` / `password123` — кнопки отчёта не
показываются, а прямой запрос к эндпоинту возвращает `403`.

## Ограничения

* CRM представлена заглушкой на PostgreSQL: у Битрикс24 забор данных шёл бы через REST
  или реплику, но структура источника и логика ETL от этого не меняются.
* Телеметрия в стенде генерируется скриптом; в продуктиве это поток с устройств через
  API Gateway.
* Секрет клиента `reports-bff` лежит в `docker-compose.yaml` и realm-файле открытым
  текстом — это стендовое значение. В рабочем контуре секрет выдаётся из хранилища
  секретов и не попадает в репозиторий.
* `fullScopeAllowed = true` у клиентов оставлен ради простоты стенда; следующий шаг
  ужесточения — явные `scopeMappings` вместо полного набора ролей в токене.
