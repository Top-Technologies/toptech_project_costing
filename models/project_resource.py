# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

from dateutil.relativedelta import relativedelta

from .project_costing import ACTIVE_PROJECT_STATUSES


class ToptechProjectResource(models.Model):
    _name = 'toptech.project.resource'
    _description = 'TopTech Project Resource Planning'
    _order = 'project_id desc, id asc'

    project_id = fields.Many2one('toptech.project.costing', string='Project', required=True, ondelete='cascade')
    currency_id = fields.Many2one('res.currency', related='project_id.currency_id', store=True, readonly=True)
    employee_id = fields.Many2one('hr.employee', string='Resource Name', required=True, ondelete='restrict')
    name = fields.Char(string='Employee Name', related='employee_id.name', store=True, readonly=True)
    position = fields.Char(string='Position / Role')
    monthly_cost = fields.Monetary(string='Monthly Salary/Cost', currency_field='currency_id', required=True, default=0.0)
    allocation_percentage = fields.Float(string='Allocation %', required=True, default=100.0)
    
    start_date = fields.Date(string='Start Date')
    end_date = fields.Date(string='End Date')
    number_of_months = fields.Float(string='Number of Months', compute='_compute_number_of_months', store=True, readonly=False, default=1.0)
    
    cost_type = fields.Selection([
        ('planned', 'Planned'),
        ('actual', 'Actual'),
        ('both', 'Both Planned & Actual'),
    ], string='Cost Type', default='both', required=True)

    planned_cost = fields.Monetary(string='Planned Cost', compute='_compute_costs', store=True, currency_field='currency_id')
    actual_cost = fields.Monetary(string='Actual Cost', currency_field='currency_id', default=0.0)
    resource_cost = fields.Monetary(string='Resource Cost', compute='_compute_resource_cost', store=True, currency_field='currency_id')
    
    allow_over_allocation = fields.Boolean(string='Admin Override Allocation Limit', default=False, help="Allow total resource allocation across active projects to exceed 100%.")
    notes = fields.Text(string='Notes')

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        for rec in self:
            if not rec.employee_id:
                continue
            employee = rec.employee_id.sudo()
            if not rec.position:
                rec.position = employee.job_title or ''
            if not rec.monthly_cost:
                wage = employee.wage if 'wage' in employee._fields else 0.0
                rec.monthly_cost = wage or 0.0

    @api.depends('start_date', 'end_date', 'project_id.duration_months')
    def _compute_number_of_months(self):
        for rec in self:
            if rec.start_date and rec.end_date:
                delta = relativedelta(rec.end_date, rec.start_date)
                months = delta.years * 12 + delta.months + (delta.days / 30.0)
                rec.number_of_months = round(max(0.1, months), 2)
            elif rec.project_id and rec.project_id.duration_months:
                rec.number_of_months = rec.project_id.duration_months
            elif not rec.number_of_months:
                rec.number_of_months = 1.0

    @api.depends('monthly_cost', 'allocation_percentage', 'number_of_months')
    def _compute_costs(self):
        for rec in self:
            alloc_factor = (rec.allocation_percentage or 0.0) / 100.0
            rec.planned_cost = round(rec.monthly_cost * alloc_factor * (rec.number_of_months or 0.0), 2)

    @api.onchange('planned_cost')
    def _onchange_planned_cost(self):
        for rec in self:
            if not rec.actual_cost and (not rec.project_id or rec.project_id.status in ('draft', 'cost_planning')):
                rec.actual_cost = rec.planned_cost

    @api.depends('planned_cost', 'actual_cost', 'cost_type', 'project_id.status')
    def _compute_resource_cost(self):
        for rec in self:
            if rec.cost_type == 'planned':
                rec.resource_cost = rec.planned_cost
            elif rec.cost_type == 'actual':
                rec.resource_cost = rec.actual_cost
            else:  # 'both'
                if rec.project_id.status in ['in_progress', 'completed', 'support', 'closed']:
                    rec.resource_cost = rec.actual_cost
                else:
                    rec.resource_cost = rec.planned_cost

    @api.constrains('allocation_percentage')
    def _check_allocation_percentage_value(self):
        for rec in self:
            if rec.allow_over_allocation:
                continue
            if rec.allocation_percentage > 100.0 or rec.allocation_percentage < 0.0:
                raise ValidationError(_(
                    "Allocation %% for resource '%s' must be between 0%% and 100%%."
                ) % (rec.employee_id.name or ''))

    def _rebalance_resource_allocation(self):
        """Ensure each employee's total allocation across active projects equals 100%.

        The record(s) in ``self`` are treated as the fixed reference; the
        remaining allocation is redistributed among the employee's other active
        project lines proportionally to their previous shares. When no other
        lines exist, the fixed records are normalized to sum to 100%.
        """
        if not self:
            return
        Resource = self
        for employee in self.mapped('employee_id'):
            fixed = self.filtered(lambda r: r.employee_id == employee)
            lines = Resource.search([
                ('employee_id', '=', employee.id),
                ('allow_over_allocation', '=', False),
                ('project_id.status', 'in', ACTIVE_PROJECT_STATUSES),
            ])
            fixed &= lines
            if not fixed:
                continue

            others = lines - fixed
            fixed_sum = sum(fixed.mapped('allocation_percentage'))
            if fixed_sum > 100.0 + 1e-6:
                raise ValidationError(_(
                    "Over-Allocation Error for resource '%s'!\n"
                    "The requested allocation of %.2f%% exceeds the maximum limit of 100.00%%."
                ) % (employee.name, fixed_sum))

            target = {}
            if others:
                remaining = round(100.0 - fixed_sum, 2)
                others_total = sum(others.mapped('allocation_percentage'))
                if others_total > 0:
                    shares = [other.allocation_percentage / others_total for other in others]
                else:
                    shares = [1.0 / len(others)] * len(others)

                assigned = 0.0
                for idx, other in enumerate(others):
                    if idx == len(others) - 1:
                        pct = round(remaining - assigned, 2)
                    else:
                        pct = round(remaining * shares[idx], 2)
                        assigned += pct
                    target[other.id] = max(0.0, pct)
            else:
                assigned = 0.0
                fixed_list = list(fixed)
                for idx, line in enumerate(fixed_list):
                    if idx == len(fixed_list) - 1:
                        pct = round(100.0 - assigned, 2)
                    elif fixed_sum > 0:
                        pct = round(100.0 * line.allocation_percentage / fixed_sum, 2)
                        assigned += pct
                    else:
                        pct = round(100.0 / len(fixed_list), 2)
                        assigned += pct
                    target[line.id] = max(0.0, pct)

            for resource_id, pct in target.items():
                line = Resource.browse(resource_id)
                if abs(line.allocation_percentage - pct) > 1e-6:
                    line.with_context(skip_resource_rebalance=True).write({'allocation_percentage': pct})

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'actual_cost' not in vals:
                monthly = vals.get('monthly_cost', 0.0)
                alloc = vals.get('allocation_percentage', 100.0) / 100.0
                months = vals.get('number_of_months', 1.0)
                vals['actual_cost'] = round(monthly * alloc * months, 2)
        records = super().create(vals_list)
        if not self.env.context.get('skip_resource_rebalance'):
            records._rebalance_resource_allocation()
        return records

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('skip_resource_rebalance'):
            if {'allocation_percentage', 'employee_id', 'project_id'} & set(vals):
                self._rebalance_resource_allocation()
        return res
