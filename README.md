# BionicPRO — безопасность SSO и сервис отчётов

Учебный проект курса «Архитектор ПО». Компания BionicPRO производит бионические
протезы; после утечки персональных данных требуется закрыть уязвимость SSO и дать
пилотам протезов возможность скачивать отчёт о работе своего протеза.

## Задания

| Каталог | Содержание |
|---|---|
| [Task1](Task1) | Управление учётными данными: Auth BFF, брокеринг внешних удостоверяющих служб, региональные контуры. Диаграммы контекста, контейнеров и последовательности входа |
| [Task2](Task2) | Сервис отчётов: ETL на Airflow, витрина в ClickHouse, `reports-api`, ограничение доступа, кнопка в UI |

## Состав стенда

| Компонент | Каталог | Роль |
|---|---|---|
| Портал отчётов | [frontend](frontend) | React 18 + TypeScript, не является OAuth-клиентом |
| Auth BFF | [auth-bff](auth-bff) | FastAPI, конфиденциальный клиент Keycloak, сессии в Redis |
| Сервис отчётов | [reports-api](reports-api) | FastAPI, ресурс-сервер OAuth 2.0, читает витрину ClickHouse |
| ETL | [airflow](airflow) | DAG `crm_to_olap_report_mart` |
| OLAP | [clickhouse](clickhouse) | Сырая телеметрия, справочники из CRM, витрина отчётности |
| Заглушка CRM | [crm](crm) | PostgreSQL: клиенты и выданные протезы |
| Генератор телеметрии | [telemetry-seeder](telemetry-seeder) | Синтетические события за 30 суток |
| Keycloak | [keycloak](keycloak) | Realm `reports-realm` |

## Запуск

```bash
docker compose up -d --build
```

| Сервис | Адрес | Учётные данные |
|---|---|---|
| Портал отчётов | http://localhost:3000 | `prothetic1` / `prothetic123` |
| Keycloak | http://localhost:8080 | `admin` / `admin` |
| Airflow | http://localhost:8082 | `admin` / `admin` |
| reports-api | http://localhost:8000/docs | Bearer-токен |
| ClickHouse | http://localhost:8123 | `default`, без пароля |

Учётные записи для проверки: `prothetic1` (два протеза), `prothetic2`, `prothetic3` —
роль `prothetic_user`, отчёты доступны; `user1` / `password123` — роль `user`,
отчёты недоступны.

Все пароли и секреты в репозитории стендовые и предназначены только для локального
запуска.
