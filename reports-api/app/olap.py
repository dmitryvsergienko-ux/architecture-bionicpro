"""Чтение готовой витрины из ClickHouse.

Никаких тяжёлых вычислений в реальном времени: агрегаты уже посчитаны Airflow,
запрос читает один диапазон засечек по ключу (keycloak_username, report_date).
"""

from datetime import date

import clickhouse_connect

from .config import settings

DAILY_SQL = """
SELECT report_date, toString(prosthetic_id), model, serial_number, full_name, country,
       events_total, gestures_recognized, avg_confidence, avg_latency_ms,
       p95_latency_ms, max_latency_ms, slow_events, avg_battery_pct,
       min_battery_pct, errors_total, top_gesture
FROM {db}.report_user_daily FINAL
WHERE keycloak_username = {{username:String}}
  AND report_date BETWEEN {{d_from:Date}} AND {{d_to:Date}}
ORDER BY report_date, prosthetic_id
"""

DAILY_FIELDS = [
    "report_date", "prosthetic_id", "model", "serial_number", "full_name", "country",
    "events_total", "gestures_recognized", "avg_confidence", "avg_latency_ms",
    "p95_latency_ms", "max_latency_ms", "slow_events", "avg_battery_pct",
    "min_battery_pct", "errors_total", "top_gesture",
]


def _client():
    return clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=settings.clickhouse_db,
    )


def ping() -> bool:
    _client().command("SELECT 1")
    return True


def mart_ready_through() -> date | None:
    """До какой даты Airflow довёл витрину.

    Отчёты правее этой отметки не строятся: пользователь может запросить период,
    который ETL ещё не обработал, и отдавать за него пустоту как факт нельзя.
    """
    rows = _client().query(
        f"SELECT ready_through FROM {settings.clickhouse_db}.etl_watermark FINAL "
        "WHERE mart_name = 'report_user_daily'"
    ).result_rows
    if not rows:
        return None
    ready = rows[0][0]
    return ready if ready and ready.year > 1970 else None


def _weighted(rows: list[dict], field: str) -> float:
    total = sum(r["events_total"] for r in rows)
    if not total:
        return 0.0
    return round(sum(r[field] * r["events_total"] for r in rows) / total, 3)


def fetch_report(username: str, d_from: date, d_to: date) -> dict:
    sql = DAILY_SQL.format(db=settings.clickhouse_db)
    result = _client().query(
        sql, parameters={"username": username, "d_from": d_from, "d_to": d_to}
    )
    rows = [dict(zip(DAILY_FIELDS, r)) for r in result.result_rows]
    for row in rows:
        row["report_date"] = row["report_date"].isoformat()
        for key in ("avg_confidence", "avg_latency_ms", "p95_latency_ms", "avg_battery_pct"):
            row[key] = round(float(row[key]), 3)

    by_prosthetic: dict[str, dict] = {}
    for row in rows:
        item = by_prosthetic.setdefault(
            row["prosthetic_id"],
            {
                "prosthetic_id": row["prosthetic_id"],
                "model": row["model"],
                "serial_number": row["serial_number"],
                "days": 0,
                "events_total": 0,
                "slow_events": 0,
                "errors_total": 0,
                "max_latency_ms": 0,
                "min_battery_pct": 100,
                "_rows": [],
            },
        )
        item["days"] += 1
        item["events_total"] += row["events_total"]
        item["slow_events"] += row["slow_events"]
        item["errors_total"] += row["errors_total"]
        item["max_latency_ms"] = max(item["max_latency_ms"], row["max_latency_ms"])
        item["min_battery_pct"] = min(item["min_battery_pct"], row["min_battery_pct"])
        item["_rows"].append(row)

    for item in by_prosthetic.values():
        item_rows = item.pop("_rows")
        item["avg_latency_ms"] = _weighted(item_rows, "avg_latency_ms")
        item["avg_confidence"] = _weighted(item_rows, "avg_confidence")
        item["p95_latency_ms"] = round(max(r["p95_latency_ms"] for r in item_rows), 3)

    events_total = sum(r["events_total"] for r in rows)
    totals = {
        "events_total": events_total,
        "gestures_recognized": sum(r["gestures_recognized"] for r in rows),
        "slow_events": sum(r["slow_events"] for r in rows),
        "errors_total": sum(r["errors_total"] for r in rows),
        "avg_latency_ms": _weighted(rows, "avg_latency_ms"),
        "avg_confidence": _weighted(rows, "avg_confidence"),
        "p95_latency_ms": round(max((r["p95_latency_ms"] for r in rows), default=0.0), 3),
        "max_latency_ms": max((r["max_latency_ms"] for r in rows), default=0),
        "min_battery_pct": min((r["min_battery_pct"] for r in rows), default=0),
        "slow_events_share": (
            round(sum(r["slow_events"] for r in rows) / events_total, 4) if events_total else 0.0
        ),
    }

    profile = rows[0] if rows else {}
    return {
        "user": {
            "username": username,
            "full_name": profile.get("full_name", ""),
            "country": profile.get("country", ""),
        },
        "period": {"from": d_from.isoformat(), "to": d_to.isoformat()},
        "totals": totals,
        "prosthetics": sorted(by_prosthetic.values(), key=lambda i: i["serial_number"]),
        "daily": rows,
    }
