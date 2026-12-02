# -*- coding: utf-8 -*-


def migrate(cr, version):
    if not version:
        return

    # Direct Expense: make amount and cost_type nullable if they exist in legacy tables
    cr.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='toptech_project_expense' AND column_name='amount') THEN
                ALTER TABLE toptech_project_expense ALTER COLUMN amount DROP NOT NULL;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='toptech_project_expense' AND column_name='cost_type') THEN
                ALTER TABLE toptech_project_expense ALTER COLUMN cost_type DROP NOT NULL;
            END IF;
        END $$;
    """)
