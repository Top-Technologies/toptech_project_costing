# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class ToptechProjectOverheadAllocation(models.Model):
    _name = 'toptech.project.overhead.allocation'
    _description = 'TopTech Overhead Project Allocation'
    _order = 'overhead_id desc, allocated_amount desc'

    overhead_id = fields.Many2one('toptech.project.overhead', string='Monthly Overhead Pool', required=True, ondelete='cascade')
    project_id = fields.Many2one('toptech.project.costing', string='Project', required=True, ondelete='cascade')
    currency_id = fields.Many2one('res.currency', related='overhead_id.currency_id', store=True, readonly=True)
    
    allocation_method = fields.Selection([
        ('equal', 'Equal by project'),
        ('duration', 'By project duration'),
        ('resource_cost', 'By resource cost (default)'),
        ('percentage', 'By project percentage'),
        ('manual', 'Manual allocation'),
    ], string='Allocation Method', default='resource_cost', required=True)

    allocation_percentage = fields.Float(string='Allocation %', default=0.0)
    allocated_amount = fields.Monetary(string='Allocated Amount', currency_field='currency_id', required=True, default=0.0)
    
    cost_type = fields.Selection([
        ('planned', 'Planned'),
        ('actual', 'Actual'),
        ('both', 'Both Planned & Actual'),
    ], string='Cost Type', default='actual', required=True)

    notes = fields.Text(string='Notes')

    @api.onchange('allocation_percentage', 'overhead_id', 'allocation_method')
    def _onchange_allocation_percentage(self):
        if self.overhead_id and self.allocation_percentage:
            self.allocated_amount = round(self.overhead_id.total_overhead * (self.allocation_percentage / 100.0), 2)

    @api.constrains('allocation_percentage')
    def _check_allocation_percentage_value(self):
        for rec in self:
            if rec.allocation_percentage > 100.0 or rec.allocation_percentage < 0.0:
                raise ValidationError(_(
                    "Overhead allocation %% must be between 0%% and 100%%."
                ))

    def _rebalance_overhead_allocation(self):
        """Ensure allocations within an overhead pool total exactly 100%.

        The record(s) in ``self`` are treated as the fixed reference; the
        remaining percentage is redistributed among the pool's other
        allocations proportionally to their previous shares. When no other
        allocations exist, the fixed records are normalized to sum to 100%.
        Allocated amounts are recomputed from the pool total.
        """
        if not self:
            return
        Allocation = self
        for overhead in self.mapped('overhead_id'):
            fixed = self.filtered(lambda r: r.overhead_id == overhead)
            lines = Allocation.search([('overhead_id', '=', overhead.id)])
            fixed &= lines
            if not fixed:
                continue

            others = lines - fixed
            fixed_sum = sum(fixed.mapped('allocation_percentage'))
            if fixed_sum > 100.0 + 1e-6:
                raise ValidationError(_(
                    "Over-Allocation Error for overhead pool '%s'!\n"
                    "The requested allocation of %.2f%% exceeds the maximum limit of 100.00%%."
                ) % (overhead.name, fixed_sum))

            final_pct = {line.id: line.allocation_percentage for line in fixed}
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
                    final_pct[other.id] = max(0.0, pct)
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
                    final_pct[line.id] = max(0.0, pct)

            pool_total = overhead.total_overhead
            for alloc_id, pct in final_pct.items():
                line = Allocation.browse(alloc_id)
                amount = round(pool_total * pct / 100.0, 2)
                vals = {}
                if abs(pct - line.allocation_percentage) > 1e-6:
                    vals['allocation_percentage'] = pct
                if abs(amount - line.allocated_amount) > 1e-6:
                    vals['allocated_amount'] = amount
                if vals:
                    line.with_context(skip_overhead_rebalance=True).write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self.env.context.get('skip_overhead_rebalance'):
            records._rebalance_overhead_allocation()
        return records

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('skip_overhead_rebalance'):
            if {'allocation_percentage', 'overhead_id'} & set(vals):
                self._rebalance_overhead_allocation()
        return res
