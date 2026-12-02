# -*- coding: utf-8 -*-
import logging
from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return

    # Direct Expense: performance_percentage stores decimal ratio (1.0 = 100%) for widget="percentage".
    # Rescale legacy rows that were multiplied by 100 before storing.
    cr.execute("""
        UPDATE toptech_project_expense
        SET performance_percentage = round((performance_percentage / 100.0)::numeric, 4)
        WHERE performance_percentage > 2.0;
    """)

    env = api.Environment(cr, SUPERUSER_ID, {})
    expenses = env['toptech.project.expense'].search([])
    if expenses:
        expenses._compute_performance()
        env.flush_all()
        _logger.info("Toptech migration: recomputed performance percentage for %s expense lines", len(expenses))
