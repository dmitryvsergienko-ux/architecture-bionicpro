"""Наполняет bionicpro.telemetry_raw синтетической телеметрией.

В продуктиве эти данные пишет поток с чипов протезов через API Gateway.
Для стенда генерируем историю за последние N суток по каждому протезу из CRM.
"""

import os
import random
import time
from datetime import datetime, timedelta

import clickhouse_connect

CH_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
CH_PORT = int(os.environ.get("CLICKHOUSE_PORT", "8123"))
CH_DB = os.environ.get("CLICKHOUSE_DB", "bionicpro")
DAYS = int(os.environ.get("SEED_DAYS", "30"))
FORCE = os.environ.get("SEED_FORCE", "0") == "1"

PROSTHETICS = [
    "a1000000-0000-4000-8000-000000000001",
    "a1000000-0000-4000-8000-000000000002",
    "a1000000-0000-4000-8000-000000000003",
    "a1000000-0000-4000-8000-000000000004",
]
GESTURES = ["grip", "pinch", "point", "open", "rotate", "hold", "release"]
ERRORS = ["", "", "", "", "", "", "", "", "E_NOISE", "E_BATT_LOW", "E_ACTUATOR"]


def connect(retries=30, delay=2):
    for attempt in range(retries):
        try:
            client = clickhouse_connect.get_client(host=CH_HOST, port=CH_PORT, database=CH_DB)
            client.command("SELECT 1")
            return client
        except Exception as exc:  # ClickHouse ещё поднимается
            print(f"ClickHouse недоступен ({exc}), попытка {attempt + 1}/{retries}", flush=True)
            time.sleep(delay)
    raise RuntimeError("ClickHouse так и не ответил")


def generate(prosthetic_id, day):
    """События одного протеза за одни сутки."""
    rows = []
    # У каждого протеза свой характер: разное качество сигнала и износ батареи.
    seed = int(prosthetic_id[-1])
    random.seed(f"{prosthetic_id}{day.isoformat()}")
    base_latency = 52 + seed * 6
    noise_level = 0.05 + seed * 0.02
    events = random.randint(180, 620)
    battery = random.randint(88, 100)

    for i in range(events):
        moment = datetime.combine(day, datetime.min.time()) + timedelta(
            hours=random.uniform(7, 23), seconds=random.uniform(0, 3600)
        )
        latency = max(18, int(random.gauss(base_latency, 14)))
        if random.random() < 0.04:            # редкие всплески задержки
            latency += random.randint(40, 120)
        confidence = min(0.99, max(0.2, random.gauss(0.86 - noise_level, 0.12)))
        battery = max(5, battery - random.random() * 0.18)
        rows.append((
            moment,
            prosthetic_id,
            random.choice(GESTURES),
            round(confidence, 3),
            latency,
            int(battery),
            round(max(0.0, random.gauss(noise_level, 0.03)), 4),
            random.choice(ERRORS) if random.random() < 0.06 else "",
        ))
    return rows


def main():
    client = connect()
    existing = client.query(f"SELECT count() FROM {CH_DB}.telemetry_raw").result_rows[0][0]
    if existing and not FORCE:
        print(f"В telemetry_raw уже {existing} строк, генерация пропущена", flush=True)
        return

    if FORCE:
        client.command(f"TRUNCATE TABLE {CH_DB}.telemetry_raw")

    columns = ["event_time", "prosthetic_id", "gesture", "confidence",
               "latency_ms", "battery_pct", "emg_noise", "error_code"]
    today = datetime.utcnow().date()
    total = 0
    for offset in range(DAYS):
        day = today - timedelta(days=offset)
        batch = []
        for prosthetic_id in PROSTHETICS:
            batch.extend(generate(prosthetic_id, day))
        client.insert(f"{CH_DB}.telemetry_raw", batch, column_names=columns)
        total += len(batch)
        print(f"{day}: записано {len(batch)} событий", flush=True)

    print(f"Готово, всего событий: {total}", flush=True)


if __name__ == "__main__":
    main()
