from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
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


def _ensure_json_column(engine, table_name: str, column_name: str) -> None:
    with engine.begin() as connection:
        if engine.dialect.name.startswith("postgres"):
            connection.execute(
                text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} JSON NOT NULL DEFAULT '[]'::json")
            )
        else:
            connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} JSON NOT NULL DEFAULT '[]'"))


def _ensure_column(engine, inspector, table_name: str, column_name: str, column_type: str) -> None:
    columns = {column["name"] for column in inspector.get_columns(table_name)}
    if column_name in columns:
        return
    with engine.begin() as connection:
        connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"))


def ensure_runtime_columns(engine) -> None:
    inspector = inspect(engine)
    if inspector.has_table("tenants"):
        tenant_columns = {column["name"] for column in inspector.get_columns("tenants")}
        if "default_country_codes" not in tenant_columns:
            _ensure_json_column(engine, "tenants", "default_country_codes")
            tenant_columns.add("default_country_codes")
        _ensure_column(engine, inspector, "tenants", "description", "TEXT")
        _ensure_column(engine, inspector, "tenants", "bearer_token_hash", "VARCHAR(255)")
        _ensure_column(engine, inspector, "tenants", "public_token_hash", "VARCHAR(255)")
        _ensure_column(engine, inspector, "tenants", "public_enabled", "BOOLEAN DEFAULT false")
        _ensure_column(engine, inspector, "tenants", "last_used_at", "TIMESTAMP")
        _ensure_column(engine, inspector, "tenants", "last_public_used_at", "TIMESTAMP")

    if inspector.has_table("tenant_asset_policies"):
        policy_columns = {column["name"] for column in inspector.get_columns("tenant_asset_policies")}
        _ensure_column(engine, inspector, "tenant_asset_policies", "source_id", "INTEGER")
        if "country_codes" not in policy_columns:
            _ensure_json_column(engine, "tenant_asset_policies", "country_codes")

    if inspector.has_table("asset_directory"):
        _ensure_column(engine, inspector, "asset_directory", "source_id", "INTEGER")


def create_session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_engine(normalize_database_url(settings.database_url), future=True)
    Base.metadata.create_all(engine)
    ensure_runtime_columns(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def session_dependency(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
