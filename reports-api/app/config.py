import os


class Settings:
    # Внутренний адрес Keycloak — по нему сервис ходит за JWKS.
    keycloak_internal_url: str = os.environ.get("KEYCLOAK_INTERNAL_URL", "http://keycloak:8080")
    # Issuer в том виде, в каком он попадает в токен (внешний адрес).
    issuer: str = os.environ.get(
        "KEYCLOAK_ISSUER", "http://localhost:8080/realms/reports-realm"
    )
    realm: str = os.environ.get("KEYCLOAK_REALM", "reports-realm")
    audience: str = os.environ.get("EXPECTED_AUDIENCE", "reports-api")
    required_role: str = os.environ.get("REQUIRED_ROLE", "prothetic_user")

    clickhouse_host: str = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
    clickhouse_port: int = int(os.environ.get("CLICKHOUSE_PORT", "8123"))
    clickhouse_user: str = os.environ.get("CLICKHOUSE_USER", "default")
    clickhouse_password: str = os.environ.get("CLICKHOUSE_PASSWORD", "")
    clickhouse_db: str = os.environ.get("CLICKHOUSE_DB", "bionicpro")

    default_period_days: int = int(os.environ.get("REPORT_DEFAULT_DAYS", "30"))
    cors_origins: list[str] = [
        o for o in os.environ.get("CORS_ORIGINS", "").split(",") if o
    ]

    @property
    def jwks_url(self) -> str:
        return (
            f"{self.keycloak_internal_url}/realms/{self.realm}"
            "/protocol/openid-connect/certs"
        )


settings = Settings()
