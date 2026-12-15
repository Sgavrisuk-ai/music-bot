"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

BigIntPK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _now() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("username", sa.String(64)),
        sa.Column("first_name", sa.String(128)),
        sa.Column("language_code", sa.String(16)),
        sa.Column("is_blocked", sa.Boolean(), server_default="0", nullable=False),
        _now(),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "sources",
        sa.Column("id", BigIntPK, autoincrement=True, nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("base_url", sa.String(500)),
        sa.Column("terms_url", sa.String(500)),
        sa.Column("enabled", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("terms_checked_at", sa.DateTime(timezone=True)),
        sa.Column("notes", sa.Text()),
        _now(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "tracks",
        sa.Column("id", BigIntPK, autoincrement=True, nullable=False),
        sa.Column("source_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("artist", sa.String(500), nullable=False),
        sa.Column("album", sa.String(500)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("cover_url", sa.String(1000)),
        sa.Column("source_url", sa.String(1000)),
        sa.Column("audio_url", sa.String(1000)),
        sa.Column("dedupe_key", sa.String(600), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True)),
        sa.Column("disabled_reason", sa.String(500)),
        _now(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "external_id", name="uq_tracks_source_external"),
    )
    op.create_index("ix_tracks_dedupe_key", "tracks", ["dedupe_key"])
    op.create_table(
        "licenses",
        sa.Column("id", BigIntPK, autoincrement=True, nullable=False),
        sa.Column("track_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("spdx_id", sa.String(64), nullable=False),
        sa.Column("license_url", sa.String(500)),
        sa.Column("rights_holder", sa.String(500)),
        sa.Column("attribution_text", sa.Text()),
        sa.Column("allowed_uses", sa.JSON(), nullable=False),
        sa.Column("evidence_url", sa.String(1000)),
        sa.Column("evidence_snapshot", sa.Text()),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("verified_by", sa.String(128)),
        _now(),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("track_id"),
    )
    op.create_table(
        "searches",
        sa.Column("id", BigIntPK, autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("query", sa.String(300), nullable=False),
        sa.Column("query_norm", sa.String(300), nullable=False),
        sa.Column("results_count", sa.Integer(), nullable=False),
        sa.Column("cache_hit", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("track_ids", sa.JSON(), nullable=False),
        _now(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_searches_query_norm", "searches", ["query_norm"])
    op.create_table(
        "search_cache",
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _now(),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index("ix_search_cache_expires_at", "search_cache", ["expires_at"])
    op.create_table(
        "favorites",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("track_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        _now(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"]),
        sa.PrimaryKeyConstraint("user_id", "track_id"),
    )
    op.create_table(
        "downloads",
        sa.Column("id", BigIntPK, autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("track_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("license_snapshot", sa.JSON(), nullable=False),
        _now(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "statistics",
        sa.Column("id", BigIntPK, autoincrement=True, nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("day", "metric", name="uq_statistics_day_metric"),
    )


def downgrade() -> None:
    op.drop_table("statistics")
    op.drop_table("downloads")
    op.drop_table("favorites")
    op.drop_index("ix_search_cache_expires_at", table_name="search_cache")
    op.drop_table("search_cache")
    op.drop_index("ix_searches_query_norm", table_name="searches")
    op.drop_table("searches")
    op.drop_table("licenses")
    op.drop_index("ix_tracks_dedupe_key", table_name="tracks")
    op.drop_table("tracks")
    op.drop_table("sources")
    op.drop_table("users")
