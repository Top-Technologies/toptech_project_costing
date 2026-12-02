# -*- coding: utf-8 -*-
import logging

from odoo import api, SUPERUSER_ID

from odoo.addons.toptech_project_costing.models.project_costing import (
    ACTIVE_PROJECT_STATUSES,
)

_logger = logging.getLogger(__name__)


def _rebalance_allocations(env):
    """Normalize every employee's allocations across active projects to 100%.

    Mirrors the runtime rule (proportional redistribution) but, unlike the model
    helper, treats *all* of an employee's lines as adjustable instead of pinning
    one of them, which is what an upgrade needs.
    """
    Resource = env['toptech.project.resource']
    lines = Resource.search([
        ('allow_over_allocation', '=', False),
        ('project_id.status', 'in', ACTIVE_PROJECT_STATUSES),
    ])
    for employee, recs in lines.grouped('employee_id').items():
        recs = recs.sorted('id')
        count = len(recs)
        if not count:
            continue
        total = sum(recs.mapped('allocation_percentage'))
        shares = (
            [rec.allocation_percentage / total for rec in recs]
            if total > 0 else [1.0 / count] * count
        )
        assigned = 0.0
        for index, rec in enumerate(recs):
            if index == count - 1:
                pct = round(100.0 - assigned, 2)
            else:
                pct = round(100.0 * shares[index], 2)
                assigned += pct
            pct = max(0.0, pct)
            if abs(rec.allocation_percentage - pct) > 1e-6:
                rec.with_context(skip_resource_rebalance=True).write(
                    {'allocation_percentage': pct}
                )


def migrate(cr, version):
    """Recompute stored cost fields after the resource/expense redesign.

    ``planned_cost`` is now ``monthly_cost * number_of_months`` (the allocation
    percentage no longer applies) and ``resource_cost`` mirrors ``actual_cost``.
    Existing stored values were produced by the old formula, so they must be
    refreshed, and legacy allocations are normalized to 100% per employee.
    """
    if not version:
        return

    env = api.Environment(cr, SUPERUSER_ID, {})

    resources = env['toptech.project.resource'].search([])
    if resources:
        resources._compute_costs()
        resources._compute_resource_cost()
        env.flush_all()

    projects = env['toptech.project.costing'].search([])
    if projects:
        projects._compute_cost_and_profitability()
        env.flush_all()

    _rebalance_allocations(env)

    _logger.info(
        "Toptech migration: recomputed cost fields for %s resource line(s) / %s project(s) and rebalanced allocations",
        len(resources), len(projects),
    )
