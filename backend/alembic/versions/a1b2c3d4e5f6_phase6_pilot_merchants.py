"""phase6_pilot_merchants

Revision ID: a1b2c3d4e5f6
Revises: 5226d86df5fa
Create Date: 2026-12-26 21:55:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import Text
from sqlalchemy.dialects import postgresql


revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '5226d86df5fa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql')

    op.create_table(
        'pilot_merchants',
        sa.Column('id', sa.String(length=24), nullable=False),
        sa.Column('owner_user_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('legal_entity_name', sa.String(length=200), nullable=False),
        sa.Column('fssai_license', sa.String(length=32), nullable=False),
        sa.Column('gstin', sa.String(length=24), nullable=True),
        sa.Column('contact_phone', sa.String(length=24), nullable=False),
        sa.Column('city', sa.String(length=64), nullable=False),
        sa.Column('cuisine', sa.String(length=64), nullable=False),
        sa.Column('address_line', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('lat', sa.Float(), nullable=False),
        sa.Column('lng', sa.Float(), nullable=False),
        sa.Column('open_hours', sa.String(length=32), nullable=False),
        sa.Column('is_open', sa.Boolean(), nullable=False),
        sa.Column('price_band', sa.Integer(), nullable=False),
        sa.Column('merchant_classification', sa.String(length=48), nullable=False),
        sa.Column('verification_status', sa.String(length=32), nullable=False),
        sa.Column('is_commercial_verified', sa.Boolean(), nullable=False),
        sa.Column('verified_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('verification_notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_pilot_merchants_city', 'pilot_merchants', ['city'], unique=False)
    op.create_index('ix_pilot_merchants_cuisine', 'pilot_merchants', ['cuisine'], unique=False)
    op.create_index('ix_pilot_merchants_is_commercial_verified', 'pilot_merchants', ['is_commercial_verified'], unique=False)
    op.create_index('ix_pilot_merchants_is_open', 'pilot_merchants', ['is_open'], unique=False)
    op.create_index('ix_pilot_merchants_name', 'pilot_merchants', ['name'], unique=False)
    op.create_index('ix_pilot_merchants_owner_user_id', 'pilot_merchants', ['owner_user_id'], unique=False)
    op.create_index('ix_pilot_merchants_verification_status', 'pilot_merchants', ['verification_status'], unique=False)
    op.create_index('ix_pilot_merchants_city_verified_open', 'pilot_merchants', ['city', 'is_commercial_verified', 'is_open'], unique=False)

    op.create_table(
        'pilot_dishes',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('merchant_id', sa.String(length=24), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('veg_type', sa.String(length=16), nullable=False),
        sa.Column('jain_friendly', sa.Boolean(), nullable=False),
        sa.Column('spice_level', sa.Integer(), nullable=False),
        sa.Column('price', sa.Integer(), nullable=False),
        sa.Column('previous_price', sa.Integer(), nullable=True),
        sa.Column('prep_minutes', sa.Integer(), nullable=False),
        sa.Column('is_available', sa.Boolean(), nullable=False),
        sa.Column('ingredients', json_type, nullable=False),
        sa.Column('allergens', json_type, nullable=False),
        sa.Column('shared_equipment_risks', json_type, nullable=False),
        sa.Column('kitchen_certified', sa.Boolean(), nullable=False),
        sa.Column('certificate_ref', sa.String(length=120), nullable=True),
        sa.Column('declaration_verified', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id'], ['pilot_merchants.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_pilot_dishes_is_available', 'pilot_dishes', ['is_available'], unique=False)
    op.create_index('ix_pilot_dishes_merchant_id', 'pilot_dishes', ['merchant_id'], unique=False)
    op.create_index('ix_pilot_dishes_merchant_avail', 'pilot_dishes', ['merchant_id', 'is_available'], unique=False)

    op.create_table(
        'pilot_orders',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('merchant_id', sa.String(length=24), nullable=False),
        sa.Column('customer_user_id', sa.String(length=36), nullable=False),
        sa.Column('confirmation_id', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('subtotal', sa.Integer(), nullable=False),
        sa.Column('tax_amount', sa.Integer(), nullable=False),
        sa.Column('delivery_fee', sa.Integer(), nullable=False),
        sa.Column('total_amount', sa.Integer(), nullable=False),
        sa.Column('safety_status', sa.String(length=16), nullable=False),
        sa.Column('cross_contamination_status', sa.String(length=16), nullable=False),
        sa.Column('delivery_city', sa.String(length=64), nullable=False),
        sa.Column('delivery_address', sa.String(length=255), nullable=False),
        sa.Column('items_snapshot', json_type, nullable=False),
        sa.Column('status_history', json_type, nullable=False),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['customer_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['merchant_id'], ['pilot_merchants.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('confirmation_id'),
    )
    op.create_index('ix_pilot_orders_customer_user_id', 'pilot_orders', ['customer_user_id'], unique=False)
    op.create_index('ix_pilot_orders_merchant_id', 'pilot_orders', ['merchant_id'], unique=False)
    op.create_index('ix_pilot_orders_status', 'pilot_orders', ['status'], unique=False)
    op.create_index('ix_pilot_orders_merchant_status', 'pilot_orders', ['merchant_id', 'status'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_pilot_orders_merchant_status', table_name='pilot_orders')
    op.drop_index('ix_pilot_orders_status', table_name='pilot_orders')
    op.drop_index('ix_pilot_orders_merchant_id', table_name='pilot_orders')
    op.drop_index('ix_pilot_orders_customer_user_id', table_name='pilot_orders')
    op.drop_table('pilot_orders')

    op.drop_index('ix_pilot_dishes_merchant_avail', table_name='pilot_dishes')
    op.drop_index('ix_pilot_dishes_merchant_id', table_name='pilot_dishes')
    op.drop_index('ix_pilot_dishes_is_available', table_name='pilot_dishes')
    op.drop_table('pilot_dishes')

    op.drop_index('ix_pilot_merchants_city_verified_open', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_verification_status', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_owner_user_id', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_name', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_is_open', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_is_commercial_verified', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_cuisine', table_name='pilot_merchants')
    op.drop_index('ix_pilot_merchants_city', table_name='pilot_merchants')
    op.drop_table('pilot_merchants')
