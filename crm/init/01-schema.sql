-- Заглушка CRM-системы (в продуктиве — Битрикс24 поверх Oracle).
-- Источник для ETL: клиенты и выданные им протезы.

CREATE TABLE IF NOT EXISTS clients (
    client_id         UUID PRIMARY KEY,
    keycloak_username TEXT        NOT NULL UNIQUE,
    full_name         TEXT        NOT NULL,
    email             TEXT        NOT NULL,
    country           TEXT        NOT NULL DEFAULT 'RU',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS prosthetics (
    prosthetic_id  UUID PRIMARY KEY,
    client_id      UUID        NOT NULL REFERENCES clients (client_id),
    model          TEXT        NOT NULL,
    serial_number  TEXT        NOT NULL UNIQUE,
    activated_at   DATE        NOT NULL,
    telemetry_optin BOOLEAN    NOT NULL DEFAULT true,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_prosthetics_client ON prosthetics (client_id);
CREATE INDEX IF NOT EXISTS idx_clients_updated ON clients (updated_at);
CREATE INDEX IF NOT EXISTS idx_prosthetics_updated ON prosthetics (updated_at);
