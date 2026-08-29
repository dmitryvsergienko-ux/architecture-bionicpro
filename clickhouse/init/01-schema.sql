CREATE DATABASE IF NOT EXISTS bionicpro;

-- Сырая телеметрия. В продуктиве пишется потоком с чипов через API Gateway,
-- в стенде наполняется сервисом telemetry-seeder.
CREATE TABLE IF NOT EXISTS bionicpro.telemetry_raw
(
    event_time    DateTime64(3),
    prosthetic_id UUID,
    gesture       LowCardinality(String),
    confidence    Float32,
    latency_ms    UInt16,
    battery_pct   UInt8,
    emg_noise     Float32,
    error_code    LowCardinality(String)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(event_time)
ORDER BY (prosthetic_id, event_time)
TTL toDateTime(event_time) + INTERVAL 18 MONTH;

-- Справочники, которые наполняет Airflow из CRM.
CREATE TABLE IF NOT EXISTS bionicpro.crm_clients
(
    client_id         UUID,
    keycloak_username String,
    full_name         String,
    email             String,
    country           LowCardinality(String),
    updated_at        DateTime
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY client_id;

CREATE TABLE IF NOT EXISTS bionicpro.crm_prosthetics
(
    prosthetic_id   UUID,
    client_id       UUID,
    model           String,
    serial_number   String,
    activated_at    Date,
    telemetry_optin UInt8,
    updated_at      DateTime
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY prosthetic_id;

-- Витрина отчётности. Ключ сортировки начинается с keycloak_username,
-- поэтому выборка «отчёт по одному пользователю» читает один диапазон засечек.
CREATE TABLE IF NOT EXISTS bionicpro.report_user_daily
(
    keycloak_username   String,
    report_date         Date,
    prosthetic_id       UUID,
    client_id           UUID,
    full_name           String,
    country             LowCardinality(String),
    model               String,
    serial_number       String,
    events_total        UInt64,
    gestures_recognized UInt64,
    avg_confidence      Float32,
    avg_latency_ms      Float32,
    p95_latency_ms      Float32,
    max_latency_ms      UInt16,
    slow_events         UInt64,
    avg_battery_pct     Float32,
    min_battery_pct     UInt8,
    errors_total        UInt64,
    top_gesture         String,
    built_at            DateTime
)
ENGINE = ReplacingMergeTree(built_at)
PARTITION BY toYYYYMM(report_date)
ORDER BY (keycloak_username, report_date, prosthetic_id);

-- Граница готовности витрины: по какую дату Airflow довёл расчёт.
-- Сервис отчётов не отдаёт данные за период правее этой отметки.
CREATE TABLE IF NOT EXISTS bionicpro.etl_watermark
(
    mart_name     String,
    ready_through Date,
    updated_at    DateTime
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY mart_name;
