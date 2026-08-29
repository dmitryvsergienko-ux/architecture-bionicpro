"""reports-api — сервис отчётов по работе протеза.

Ресурс-сервер OAuth 2.0: принимает access-токен Keycloak, проверяет подпись,
издателя, получателя и роль, после чего отдаёт отчёт ИСКЛЮЧИТЕЛЬНО по тому
пользователю, чья личность указана в токене.
"""

import csv
import io
import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware

from . import olap
from .auth import Principal, report_reader
from .config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("reports-api")

app = FastAPI(title="BionicPRO Reports API", version="1.0.0")

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["Authorization"],
    )


@app.get("/healthz")
def healthz():
    try:
        olap.ping()
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"OLAP недоступен: {exc}")
    return {"status": "ok"}


@app.get("/reports")
def get_report(
    principal: Principal = Depends(report_reader),
    days: int = Query(default=settings.default_period_days, ge=1, le=365),
    fmt: str = Query(default="json", pattern="^(json|csv)$", alias="format"),
    username: str | None = Query(
        default=None,
        description="Служебный параметр. Допустим только если совпадает с владельцем токена",
    ),
):
    # Задача 4: отчёт только про себя. Любая попытка запросить чужой отчёт —
    # это 403, а не молчаливая подмена на свой: так утечка видна в логах.
    if username is not None and username != principal.username:
        log.warning(
            "Отказ в доступе: %s пытался получить отчёт пользователя %s",
            principal.username, username,
        )
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Доступ разрешён только к собственному отчёту",
        )

    # Отчёт строится только за период, доведённый Airflow. Отметку публикует
    # последняя задача DAG, поэтому «запросили сегодня, а ETL ещё не отработал» —
    # это явное усечение периода, а не тихо пустой отчёт.
    ready_through = olap.mart_ready_through()
    if ready_through is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Витрина ещё не построена: дождитесь первого успешного запуска ETL",
        )

    requested_to = date.today()
    d_from = requested_to - timedelta(days=days - 1)
    d_to = min(requested_to, ready_through)

    notice = None
    if d_to < requested_to:
        notice = (
            f"Данные обработаны ETL по {d_to.isoformat()} включительно, "
            f"поэтому период усечён с {requested_to.isoformat()}"
        )

    if d_from > d_to:
        log.info("Запрошен период вне готовых данных: %s..%s, витрина по %s",
                 d_from, requested_to, ready_through)
        report = {
            "user": {"username": principal.username, "full_name": "", "country": ""},
            "period": {"from": d_from.isoformat(), "to": d_to.isoformat()},
            "totals": {}, "prosthetics": [], "daily": [],
            "notice": "За запрошенный период витрина ещё не рассчитана",
        }
    else:
        report = olap.fetch_report(principal.username, d_from, d_to)
        if notice:
            report["notice"] = notice

    report["requested_period"] = {"from": d_from.isoformat(), "to": requested_to.isoformat()}
    report["data_ready_through"] = ready_through.isoformat()
    report["generated_at"] = datetime.now(timezone.utc).isoformat()

    if not report["daily"]:
        log.info("Витрина пуста для пользователя %s за %s дней", principal.username, days)

    if fmt == "json":
        return report

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([
        "Дата", "Протез", "Модель", "Событий", "Распознано", "Средняя уверенность",
        "Средняя задержка, мс", "p95 задержки, мс", "Максимум задержки, мс",
        "Событий медленнее 100 мс", "Средний заряд, %", "Минимальный заряд, %",
        "Ошибок", "Частый жест",
    ])
    for row in report["daily"]:
        writer.writerow([
            row["report_date"], row["serial_number"], row["model"], row["events_total"],
            row["gestures_recognized"], row["avg_confidence"], row["avg_latency_ms"],
            row["p95_latency_ms"], row["max_latency_ms"], row["slow_events"],
            row["avg_battery_pct"], row["min_battery_pct"], row["errors_total"],
            row["top_gesture"],
        ])

    filename = f"bionicpro-report-{principal.username}-{d_from}_{d_to}.csv"
    return Response(
        content="﻿" + buffer.getvalue(),   # BOM, чтобы Excel понял кодировку
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/reports/me")
def whoami(principal: Principal = Depends(report_reader)):
    """Чем сервис считает вызывающего — удобно для проверки ограничения доступа."""
    return {
        "username": principal.username,
        "subject": principal.subject,
        "roles": principal.roles,
        "region": principal.region,
        "prosthetic_ids": principal.prosthetic_ids,
    }
