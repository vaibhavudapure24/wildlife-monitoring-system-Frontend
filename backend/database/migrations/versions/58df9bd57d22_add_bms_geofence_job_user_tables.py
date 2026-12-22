"""add_bms_geofence_job_user_tables

Revision ID: 58df9bd57d22
Revises: 9b66b05e4c67
Create Date: 2026-12-01 23:01:15.060988

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "58df9bd57d22"
down_revision: Union[str, None] = "9b66b05e4c67"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "cameras" in existing_tables:
        cam_cols = {c["name"] for c in inspector.get_columns("cameras")}
        if "meters_per_pixel" not in cam_cols:
            op.add_column("cameras", sa.Column("meters_per_pixel", sa.Float(), nullable=True, server_default="0.05"))
        if "status" not in cam_cols:
            op.add_column("cameras", sa.Column("status", sa.String(length=32), nullable=True, server_default="stopped"))

    if "battery_telemetry" not in existing_tables:
        op.create_table(
            "battery_telemetry",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("device_id", sa.String(length=100), nullable=False),
            sa.Column("ts", sa.DateTime(), nullable=False),
            sa.Column("pack_v", sa.Float(), nullable=False),
            sa.Column("cell_1_v", sa.Float(), nullable=False),
            sa.Column("cell_2_v", sa.Float(), nullable=False),
            sa.Column("cell_3_v", sa.Float(), nullable=False),
            sa.Column("cell_4_v", sa.Float(), nullable=False),
            sa.Column("current_a", sa.Float(), nullable=False),
            sa.Column("power_w", sa.Float(), nullable=False),
            sa.Column("temperatures_json", sa.Text(), nullable=True),
            sa.Column("max_temp_c", sa.Float(), nullable=True),
            sa.Column("soc", sa.Float(), nullable=False),
            sa.Column("soh", sa.Float(), nullable=True),
            sa.Column("balancing_flags_json", sa.Text(), nullable=True),
            sa.Column("fault_flags_json", sa.Text(), nullable=True),
            sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index("ix_battery_telemetry_device_id", "battery_telemetry", ["device_id"])
        op.create_index("ix_battery_telemetry_ts", "battery_telemetry", ["ts"])
        op.create_index("ix_battery_telemetry_simulated", "battery_telemetry", ["simulated"])

    if "geofences" not in existing_tables:
        op.create_table(
            "geofences",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(length=120), nullable=False, unique=True),
            sa.Column("zone_type", sa.String(length=40), nullable=False),
            sa.Column("polygon_json", sa.Text(), nullable=False),
            sa.Column("center_lat", sa.Float(), nullable=True),
            sa.Column("center_lon", sa.Float(), nullable=True),
            sa.Column("radius_m", sa.Float(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_geofences_name", "geofences", ["name"], unique=True)

    if "jobs" not in existing_tables:
        op.create_table(
            "jobs",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("job_type", sa.String(length=40), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("filename", sa.String(length=255), nullable=True),
            sa.Column("file_path", sa.String(length=500), nullable=True),
            sa.Column("progress_pct", sa.Float(), nullable=False, server_default="0"),
            sa.Column("result_json", sa.Text(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_jobs_job_type", "jobs", ["job_type"])
        op.create_index("ix_jobs_status", "jobs", ["status"])
        op.create_index("ix_jobs_created_at", "jobs", ["created_at"])

    if "users" not in existing_tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("username", sa.String(length=80), nullable=False, unique=True),
            sa.Column("email", sa.String(length=150), nullable=True, unique=True),
            sa.Column("hashed_password", sa.String(length=255), nullable=False),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_users_username", "users", ["username"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for tbl in ("users", "jobs", "geofences", "battery_telemetry"):
        if tbl in existing_tables:
            op.drop_table(tbl)

    if "cameras" in existing_tables:
        cam_cols = {c["name"] for c in inspector.get_columns("cameras")}
        if "status" in cam_cols:
            op.drop_column("cameras", "status")
        if "meters_per_pixel" in cam_cols:
            op.drop_column("cameras", "meters_per_pixel")
