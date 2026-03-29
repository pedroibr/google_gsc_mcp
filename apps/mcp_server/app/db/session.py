from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import Base


def normalize_database_url(database_url: str) -> str:
    if database_url.startswith("postgresql+"):
        return database_url
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


def _ensure_schema_compat(engine: Engine) -> None:
    inspector = inspect(engine)
    tenant_columns = {column["name"] for column in inspector.get_columns("tenants")} if inspector.has_table("tenants") else set()
    if "default_country_codes" in tenant_columns:
        return

    with engine.begin() as connection:
        if engine.dialect.name.startswith("postgres"):
            connection.execute(
                text(
                    "ALTER TABLE tenants "
                    "ADD COLUMN default_country_codes JSON NOT NULL DEFAULT '[]'::json"
                )
            )
        else:
            connection.execute(
                text(
                    "ALTER TABLE tenants "
                    "ADD COLUMN default_country_codes JSON NOT NULL DEFAULT '[]'"
                )
            )


def create_session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_engine(normalize_database_url(settings.database_url), future=True)
    Base.metadata.create_all(engine)
    _ensure_schema_compat(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def session_dependency(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
