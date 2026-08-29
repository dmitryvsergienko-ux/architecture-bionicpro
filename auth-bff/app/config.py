import os


class Settings:
    # Публичный адрес Keycloak — по нему браузер уходит на страницу входа.
    kc_public_url: str = os.environ.get("KEYCLOAK_PUBLIC_URL", "http://localhost:8080")
    # Внутренний адрес — по нему BFF ходит по back-channel за токенами.
    kc_internal_url: str = os.environ.get("KEYCLOAK_INTERNAL_URL", "http://keycloak:8080")
    realm: str = os.environ.get("KEYCLOAK_REALM", "reports-realm")
    client_id: str = os.environ.get("OIDC_CLIENT_ID", "reports-bff")
    client_secret: str = os.environ.get("OIDC_CLIENT_SECRET", "")
    scope: str = os.environ.get("OIDC_SCOPE", "openid profile email")

    bff_public_url: str = os.environ.get("BFF_PUBLIC_URL", "http://localhost:8001")
    frontend_url: str = os.environ.get("FRONTEND_URL", "http://localhost:3000")
    reports_api_url: str = os.environ.get("REPORTS_API_URL", "http://reports-api:8000")

    redis_url: str = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    session_ttl: int = int(os.environ.get("SESSION_TTL_SECONDS", "3600"))
    login_ttl: int = int(os.environ.get("LOGIN_STATE_TTL_SECONDS", "300"))

    cookie_session: str = os.environ.get("COOKIE_SESSION_NAME", "__Host-bp_session")
    cookie_csrf: str = os.environ.get("COOKIE_CSRF_NAME", "__Host-bp_csrf")
    cookie_secure: bool = os.environ.get("COOKIE_SECURE", "true").lower() == "true"
    cookie_samesite: str = os.environ.get("COOKIE_SAMESITE", "lax")

    @property
    def redirect_uri(self) -> str:
        return f"{self.bff_public_url}/auth/callback"

    @property
    def authorize_endpoint(self) -> str:
        return f"{self.kc_public_url}/realms/{self.realm}/protocol/openid-connect/auth"

    @property
    def token_endpoint(self) -> str:
        return f"{self.kc_internal_url}/realms/{self.realm}/protocol/openid-connect/token"

    @property
    def logout_endpoint(self) -> str:
        return f"{self.kc_public_url}/realms/{self.realm}/protocol/openid-connect/logout"


settings = Settings()
