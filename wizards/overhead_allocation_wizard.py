# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


ALLOCATION_METHODS = [
    ('equal', 'Equal by project'),
    ('duration', 'By project duration'),
    ('resource_cost', 'By resource cost (default)'),
    ('percentage', 'By project percentage'),
    ('manual', 'Manual allocation'),
]

ALLOCATION_METHOD_NOTES = {
    'equal': "Equal allocation across %(count)s project(s).",
    'duration': "Allocated based on project duration share.",
    'resource_cost': "Allocated based on project resource cost share.",
    'percentage': "Allocated using the percentages entered per project.",
    'manual': "Allocated using the amounts entered per project.",
}


class ToptechOverheadAllocationWizard(models.TransientModel):
    _name = 'toptech.overhead.allocation.wizard'
    _description = 'Run Overhead Allocation Engine Wizard'

    overhead_id = fields.Many2one('toptech.project.overhead', string='Monthly Overhead Pool', required=True)
    currency_id = fields.Many2one('res.currency', related='overhead_id.currency_id', readonly=True)
    allocation_method = fields.Selection(ALLOCATION_METHODS, string='Allocation Method', default='resource_cost', required=True)
    project_ids = fields.Many2many(
        'toptech.project.costing', string='Target Projects',
        domain="[('status', 'in', ['cost_planning', 'approved', 'in_progress', 'support'])]",
    )
    line_ids = fields.One2many('toptech.overhead.allocation.wizard.line', 'wizard_id', string='Allocation Preview')
    cost_type = fields.Selection([
        ('planned', 'Planned'),
        ('actual', 'Actual'),
        ('both', 'Both Planned & Actual'),
    ], string='Cost Type', default='actual', required=True)

    @api.model
    def default_get(self, fields_list):
        """Pre-fill the target projects and the preview grid.

        Odoo does not trigger ``onchange`` for default values when a form opens,
        so the wizard would otherwise appear empty until the user edits a field.
        """
        res = super().default_get(fields_list)
        overhead_id = res.get('overhead_id')
        if not overhead_id:
            return res
        method = res.get('allocation_method', 'resource_cost')
        overhead = self.env['toptech.project.overhead'].browse(overhead_id)

        project_ids = res.get('project_ids')
        if 'project_ids' in fields_list and not project_ids:
            projects = self._default_projects()
            res['project_ids'] = [(6, 0, projects.ids)]
        if 'line_ids' in fields_list:
            projects = self._default_projects()
            res['line_ids'] = [
                (0, 0, {
                    'project_id': prj.id,
                    'allocation_percentage': pct,
                    'allocated_amount': amount,
                })
                for prj, pct, amount in self._compute_method_values(
                    projects, method, overhead.total_overhead
                )
            ]
        return res

    # Keep the editable preview in sync with the selected pool / projects / method.
    @api.onchange('overhead_id')
    def _onchange_overhead_id(self):
        if not self.project_ids:
            self.project_ids = self._default_projects()

    @api.onchange('overhead_id', 'allocation_method', 'project_ids')
    def _onchange_rebuild_lines(self):
        self._rebuild_lines()

    def _default_projects(self):
        return self.env['toptech.project.costing'].search([
            ('status', 'in', ['cost_planning', 'approved', 'in_progress', 'support'])
        ])

    def _get_projects(self):
        self.ensure_one()
        return self.project_ids or self._default_projects()

    def _compute_method_values(self, projects, method, pool_total):
        """Return ``[(project, percentage, amount), ...]`` for an automatic method.

        For ``percentage`` it seeds equally (the user then edits the %) and for
        ``manual`` it seeds equally (the user then edits the amounts).
        Absorbs fractional rounding into the final line to ensure exact 100.0% / pool_total.
        """
        projects = list(projects)
        count = len(projects)
        if not count:
            return []

        values = []
        if method in ('equal', 'percentage', 'manual'):
            assigned_pct = 0.0
            assigned_amt = 0.0
            for idx, prj in enumerate(projects):
                if idx == count - 1:
                    pct = round(100.0 - assigned_pct, 2)
                    amount = round(pool_total - assigned_amt, 2)
                else:
                    pct = round(100.0 / count, 2)
                    amount = round(pool_total / count, 2)
                    assigned_pct += pct
                    assigned_amt += amount
                values.append((prj, pct, amount))
            return values

        if method == 'duration':
            total = sum(prj.duration_months for prj in projects)
            if not total:
                # If durations are not configured, fallback to equal distribution
                return self._compute_method_values(projects, 'equal', pool_total)
            assigned_pct = 0.0
            assigned_amt = 0.0
            for idx, prj in enumerate(projects):
                share = prj.duration_months / total
                if idx == count - 1:
                    pct = round(100.0 - assigned_pct, 2)
                    amount = round(pool_total - assigned_amt, 2)
                else:
                    pct = round(share * 100.0, 2)
                    amount = round(pool_total * share, 2)
                    assigned_pct += pct
                    assigned_amt += amount
                values.append((prj, pct, amount))
        elif method == 'resource_cost':
            total = sum(prj.resource_cost for prj in projects)
            if not total:
                # If resource costs are not recorded yet, fallback to equal distribution
                return self._compute_method_values(projects, 'equal', pool_total)
            assigned_pct = 0.0
            assigned_amt = 0.0
            for idx, prj in enumerate(projects):
                share = prj.resource_cost / total
                if idx == count - 1:
                    pct = round(100.0 - assigned_pct, 2)
                    amount = round(pool_total - assigned_amt, 2)
                else:
                    pct = round(share * 100.0, 2)
                    amount = round(pool_total * share, 2)
                    assigned_pct += pct
                    assigned_amt += amount
                values.append((prj, pct, amount))
        return values

    def _rebuild_lines(self):
        self.ensure_one()
        pool_total = self.overhead_id.total_overhead if self.overhead_id else 0.0
        values = self._compute_method_values(self._get_projects(), self.allocation_method, pool_total)
        lines = [(5, 0, 0)]
        for prj, pct, amount in values:
            lines.append((0, 0, {
                'project_id': prj.id,
                'allocation_percentage': pct,
                'allocated_amount': amount,
            }))
        self.line_ids = lines

    def action_confirm_allocation(self):
        self.ensure_one()
        if not self.overhead_id:
            raise ValidationError(_("Please select an overhead pool."))

        projects = self._get_projects()
        if not projects:
            raise ValidationError(_("No active projects found to allocate overhead."))

        pool_total = self.overhead_id.total_overhead
        if pool_total <= 0:
            raise ValidationError(_("The total overhead pool amount is zero."))

        method = self.allocation_method

        if method in ('percentage', 'manual'):
            if not self.line_ids:
                self._rebuild_lines()
            project_set = set(projects.ids)
            lines = self.line_ids.filtered(lambda l: l.project_id.id in project_set)
            if not lines:
                raise ValidationError(_("Please enter an allocation for at least one project."))

            if method == 'percentage':
                total_pct = round(sum(lines.mapped('allocation_percentage')), 2)
                if total_pct > 100.01:
                    raise ValidationError(_(
                        "Total allocation percentage (%.2f%%) exceeds 100.00%%."
                    ) % total_pct)
            else:
                total_amt = round(sum(lines.mapped('allocated_amount')), 2)
                if total_amt > pool_total + 0.01:
                    raise ValidationError(_(
                        "Total allocated amount (%.2f) exceeds overhead pool total (%.2f)."
                    ) % (total_amt, pool_total))

            plan = []
            for line in lines:
                if method == 'percentage':
                    pct = line.allocation_percentage
                    amount = round(pool_total * pct / 100.0, 2)
                else:
                    amount = line.allocated_amount
                    pct = round(amount / pool_total * 100.0, 2) if pool_total else 0.0
                plan.append((line.project_id, pct, amount))
        else:
            plan = self._compute_method_values(projects, method, pool_total)

        self.overhead_id.allocation_ids.unlink()
        note = ALLOCATION_METHOD_NOTES.get(method, '')
        allocations = [(0, 0, {
            'overhead_id': self.overhead_id.id,
            'project_id': prj.id,
            'allocation_method': method,
            'allocation_percentage': pct,
            'allocated_amount': amount,
            'cost_type': self.cost_type,
            'notes': note % {'count': len(plan)},
        }) for prj, pct, amount in plan]

        self.overhead_id.with_context(skip_overhead_rebalance=True).write({'allocation_ids': allocations})
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'toptech.project.overhead',
            'res_id': self.overhead_id.id,
            'view_mode': 'form',
            'target': 'current',
        }


class ToptechOverheadAllocationWizardLine(models.TransientModel):
    _name = 'toptech.overhead.allocation.wizard.line'
    _description = 'Overhead Allocation Wizard Line'

    wizard_id = fields.Many2one('toptech.overhead.allocation.wizard', required=True, ondelete='cascade')
    currency_id = fields.Many2one('res.currency', related='wizard_id.currency_id')
    project_id = fields.Many2one('toptech.project.costing', string='Project', required=True)

    allocation_method = fields.Selection(related='wizard_id.allocation_method')
    overhead_total = fields.Monetary(related='wizard_id.overhead_id.total_overhead', currency_field='currency_id')

    duration_months = fields.Float(string='Duration (Months)', related='project_id.duration_months')
    resource_cost = fields.Monetary(string='Resource Cost', related='project_id.resource_cost', currency_field='currency_id')

    allocation_percentage = fields.Float(string='Allocation %')
    allocated_amount = fields.Monetary(string='Allocated Amount', currency_field='currency_id')

    @api.onchange('allocation_percentage')
    def _onchange_allocation_percentage(self):
        for line in self:
            if line.overhead_total:
                line.allocated_amount = round(line.overhead_total * line.allocation_percentage / 100.0, 2)

    @api.onchange('allocated_amount')
    def _onchange_allocated_amount(self):
        for line in self:
            if line.overhead_total:
                line.allocation_percentage = round(line.allocated_amount / line.overhead_total * 100.0, 2)
