"""Lightweight idempotent schema migration runner for SQLite & PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Engine, inspect, text

MIGRATIONS: list[tuple[str, list[tuple[str, str, str]]]] = [
    (
        "001_add_peer_matching_and_payment_ready",
        [
            ("user_profiles", "allow_peer_matching", "BOOLEAN NOT NULL DEFAULT TRUE"),
            ("group_order_members", "payment_ready", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
    ),
    (
        "002_add_p3_student_features",
        [
            ("user_profiles", "daily_budget_inr", "FLOAT NOT NULL DEFAULT 350.0"),
            ("user_profiles", "routine_mode", "VARCHAR(32) NOT NULL DEFAULT 'standard'"),
            ("user_profiles", "hostel_or_pg", "VARCHAR(120) NOT NULL DEFAULT 'Campus Hostel'"),
            ("user_profiles", "meal_timing_profile", "VARCHAR(32) NOT NULL DEFAULT 'standard'"),
            ("user_profiles", "allow_cross_college_circles", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("user_profiles", "healthy_streak_days", "INTEGER NOT NULL DEFAULT 1"),
            ("circles", "is_cross_college", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("group_orders", "invite_code", "VARCHAR(32)"),
            ("group_order_members", "payment_settled", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
    ),
]


def run_schema_migrations(engine: Engine) -> list[str]:
    """Ensure incremental columns exist on existing databases and record applied versions."""
    applied: list[str] = []
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version VARCHAR(128) PRIMARY KEY, "
                "applied_at VARCHAR(64) NOT NULL)"
            )
        )
        existing_versions = {
            row[0] for row in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        }
        inspector = inspect(conn)

        for version, column_specs in MIGRATIONS:
            # Always verify column presence so even partially migrated DBs heal cleanly
            for table_name, col_name, col_ddl in column_specs:
                if inspector.has_table(table_name):
                    cols = {c["name"] for c in inspector.get_columns(table_name)}
                    if col_name not in cols:
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))
                        applied.append(f"{table_name}.{col_name}")

            if version not in existing_versions:
                conn.execute(
                    text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :t)"),
                    {"v": version, "t": datetime.now(UTC).isoformat()},
                )
                applied.append(version)

        if inspector.has_table("group_orders"):
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_group_orders_invite_code ON group_orders (invite_code)"))
    return applied
