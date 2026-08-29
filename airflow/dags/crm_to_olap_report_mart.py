"""ETL: CRM (PostgreSQL) -> ClickHouse, сборка витрины отчётности по пользователям.

Телеметрия с протезов уже лежит в OLAP (bionicpro.telemetry_raw) — её пишет поток
с устройств. DAG забирает из CRM справочники клиентов и протезов, кладёт их рядом
в ClickHouse и пересобирает витрину report_user_daily, объединяя телеметрию с CRM.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta

import clickhouse_connect
import pendulum
import psycopg2
from airflow.decorators import dag, task

log = logging.getLogger(__name__)

CRM_DSN = os.environ.get(
    "CRM_DSN", "host=postgres_crm port=5432 dbname=crm user=crm_user password=crm_password"
)
CH_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
CH_PORT = int(os.environ.get("CLICKHOUSE_PORT", "8123"))
CH_USER = os.environ.get("CLICKHOUSE_USER", "default")
CH_PASSWORD = os.environ.get("CLICKHOUSE_PASSWORD", "")
CH_DB = os.environ.get("CLICKHOUSE_DB", "bionicpro")

# Глубина пересборки витрины: телеметрия может доезжать с задержкой,
# поэтому каждый запуск переписывает хвост, а не только текущие сутки.
LOOKBACK_DAYS = int(os.environ.get("MART_LOOKBACK_DAYS", "7"))


def ch_client():
    return clickhouse_connect.get_client(
        host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASSWORD, database=CH_DB
    )


DDL = [
    f"CREATE DATABASE IF NOT EXISTS {CH_DB}",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.crm_clients
        (client_id UUID, keycloak_username String, full_name String, email String,
         country LowCardinality(String), updated_at DateTime)
        ENGINE = ReplacingMergeTree(updated_at) ORDER BY client_id""",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.crm_prosthetics
        (prosthetic_id UUID, client_id UUID, model String, serial_number String,
         activated_at Date, telemetry_optin UInt8, updated_at DateTime)
        ENGINE = ReplacingMergeTree(updated_at) ORDER BY prosthetic_id""",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.report_user_daily
        (keycloak_username String, report_date Date, prosthetic_id UUID, client_id UUID,
         full_name String, country LowCardinality(String), model String, serial_number String,
         events_total UInt64, gestures_recognized UInt64, avg_confidence Float32,
         avg_latency_ms Float32, p95_latency_ms Float32, max_latency_ms UInt16,
         slow_events UInt64, avg_battery_pct Float32, min_battery_pct UInt8,
         errors_total UInt64, top_gesture String, built_at DateTime)
        ENGINE = ReplacingMergeTree(built_at)
        PARTITION BY toYYYYMM(report_date)
        ORDER BY (keycloak_username, report_date, prosthetic_id)""",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.etl_watermark
        (mart_name String, ready_through Date, updated_at DateTime)
        ENGINE = ReplacingMergeTree(updated_at) ORDER BY mart_name""",
]

MART_COLUMNS = (
    "keycloak_username, report_date, prosthetic_id, client_id, full_name, country, model, "
    "serial_number, events_total, gestures_recognized, avg_confidence, avg_latency_ms, "
    "p95_latency_ms, max_latency_ms, slow_events, avg_battery_pct, min_battery_pct, "
    "errors_total, top_gesture, built_at"
)

MART_SQL = f"""
INSERT INTO {CH_DB}.report_user_daily ({MART_COLUMNS})
SELECT
    c.keycloak_username,
    toDate(t.event_time)                    AS report_date,
    t.prosthetic_id,
    p.client_id,
    c.full_name,
    c.country,
    p.model,
    p.serial_number,
    count()                                 AS events_total,
    countIf(t.confidence >= 0.6)            AS gestures_recognized,
    avg(t.confidence)                       AS avg_confidence,
    avg(t.latency_ms)                       AS avg_latency_ms,
    quantileExact(0.95)(t.latency_ms)       AS p95_latency_ms,
    max(t.latency_ms)                       AS max_latency_ms,
    countIf(t.latency_ms > 100)             AS slow_events,
    avg(t.battery_pct)                      AS avg_battery_pct,
    min(t.battery_pct)                      AS min_battery_pct,
    countIf(t.error_code != '')             AS errors_total,
    topK(1)(t.gesture)[1]                   AS top_gesture,
    now()                                   AS built_at
FROM {CH_DB}.telemetry_raw AS t
INNER JOIN (SELECT * FROM {CH_DB}.crm_prosthetics FINAL) AS p
        ON p.prosthetic_id = t.prosthetic_id
INNER JOIN (SELECT * FROM {CH_DB}.crm_clients FINAL) AS c
        ON c.client_id = p.client_id
WHERE toDate(t.event_time) >= today() - {{lookback:UInt16}}
  AND p.telemetry_optin = 1
GROUP BY c.keycloak_username, report_date, t.prosthetic_id, p.client_id,
         c.full_name, c.country, p.model, p.serial_number
"""


@dag(
    dag_id="crm_to_olap_report_mart",
    description="CRM -> ClickHouse и пересборка витрины отчётности по пользователям",
    schedule="0 * * * *",
    start_date=pendulum.datetime(2026, 8, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
    tags=["bionicpro", "etl", "reports"],
)
def crm_to_olap_report_mart():

    @task
    def ensure_schema() -> None:
        client = ch_client()
        for stmt in DDL:
            client.command(stmt)
        log.info("Схема OLAP готова")

    @task
    def extract_crm_clients() -> int:
        with psycopg2.connect(CRM_DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT client_id, keycloak_username, full_name, email, country, updated_at "
                "FROM clients"
            )
            rows = [
                (str(r[0]), r[1], r[2], r[3], r[4], r[5].replace(tzinfo=None))
                for r in cur.fetchall()
            ]
        if rows:
            ch_client().insert(
                f"{CH_DB}.crm_clients",
                rows,
                column_names=["client_id", "keycloak_username", "full_name", "email",
                              "country", "updated_at"],
            )
        log.info("Клиентов перенесено: %s", len(rows))
        return len(rows)

    @task
    def extract_crm_prosthetics() -> int:
        with psycopg2.connect(CRM_DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT prosthetic_id, client_id, model, serial_number, activated_at, "
                "telemetry_optin, updated_at FROM prosthetics"
            )
            rows = [
                (str(r[0]), str(r[1]), r[2], r[3], r[4], int(r[5]), r[6].replace(tzinfo=None))
                for r in cur.fetchall()
            ]
        if rows:
            ch_client().insert(
                f"{CH_DB}.crm_prosthetics",
                rows,
                column_names=["prosthetic_id", "client_id", "model", "serial_number",
                              "activated_at", "telemetry_optin", "updated_at"],
            )
        log.info("Протезов перенесено: %s", len(rows))
        return len(rows)

    @task
    def build_report_mart() -> None:
        client = ch_client()
        client.command(MART_SQL, parameters={"lookback": LOOKBACK_DAYS})
        # ReplacingMergeTree: схлопываем строки, переписанные повторным запуском.
        client.command(f"OPTIMIZE TABLE {CH_DB}.report_user_daily FINAL")
        log.info("Витрина пересобрана за последние %s дней", LOOKBACK_DAYS)

    @task
    def check_mart() -> None:
        client = ch_client()
        rows, users = client.query(
            f"SELECT count(), uniqExact(keycloak_username) FROM {CH_DB}.report_user_daily FINAL "
            f"WHERE report_date >= today() - {LOOKBACK_DAYS}"
        ).result_rows[0]
        if rows == 0:
            raise ValueError("Витрина пуста за отчётный период — проверьте телеметрию и CRM")
        orphans = client.query(
            f"SELECT count() FROM {CH_DB}.report_user_daily FINAL WHERE keycloak_username = ''"
        ).result_rows[0][0]
        if orphans:
            raise ValueError(f"В витрине {orphans} строк без пользователя")
        log.info("Проверка пройдена: строк %s, пользователей %s", rows, users)

    @task
    def publish_watermark() -> str:
        """Отметка «витрина доведена до этой даты».

        Сервис отчётов опирается на неё, чтобы не отдавать пользователю период,
        который Airflow ещё не обработал.
        """
        client = ch_client()
        ready = client.query(
            f"SELECT max(report_date) FROM {CH_DB}.report_user_daily FINAL"
        ).result_rows[0][0]
        if ready is None or ready.year <= 1970:
            raise ValueError("Витрина пуста, отметку готовности публиковать нечего")

        client.insert(
            f"{CH_DB}.etl_watermark",
            [("report_user_daily", ready, datetime.utcnow().replace(microsecond=0))],
            column_names=["mart_name", "ready_through", "updated_at"],
        )
        client.command(f"OPTIMIZE TABLE {CH_DB}.etl_watermark FINAL")
        log.info("Витрина готова по %s", ready)
        return str(ready)

    schema = ensure_schema()
    clients = extract_crm_clients()
    prosthetics = extract_crm_prosthetics()
    mart = build_report_mart()

    schema >> [clients, prosthetics] >> mart >> check_mart() >> publish_watermark()


crm_to_olap_report_mart()
