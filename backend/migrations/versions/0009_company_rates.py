from alembic import op

revision = "0009_company_rates"
down_revision = "0008_current_reward"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        -- 调查公司主管维护本公司调查员的报酬：报酬表的行级策略放开到本机构主管，跨机构仍不可见、不可写。
        DROP POLICY investigator_rate_manage ON work.investigator_rates;
        CREATE POLICY investigator_rate_manage ON work.investigator_rates USING (
            identity.has_role('platform_admin')
            OR (identity.has_role('supervisor') AND identity.local_org(organization_id))
        );
    """)


def downgrade():
    op.execute("""
        DROP POLICY investigator_rate_manage ON work.investigator_rates;
        CREATE POLICY investigator_rate_manage ON work.investigator_rates USING (identity.has_role('platform_admin'));
    """)
