# -*- coding: utf-8 -*-
from odoo import models, fields, api


class ToptechProjectExpense(models.Model):
    _name = 'toptech.project.expense'
    _description = 'TopTech Direct Project Expenses'
    _order = 'date desc, id desc'

    project_id = fields.Many2one('toptech.project.costing', string='Project', required=True, ondelete='cascade')
    currency_id = fields.Many2one('res.currency', related='project_id.currency_id', store=True, readonly=True)
    
    expense_type = fields.Selection([
        ('travel', 'Travel'),
        ('transportation', 'Transportation'),
        ('accommodation', 'Accommodation'),
        ('communication', 'Communication'),
        ('client_meeting', 'Client meeting'),
        ('training', 'Training'),
        ('software', 'Software'),
        ('hardware', 'Hardware'),
        ('subcontractor', 'Subcontractor'),
        ('other', 'Other'),
    ], string='Expense Type', required=True, default='other')

    description = fields.Char(string='Description', required=True)
    date = fields.Date(string='Expense Date', default=fields.Date.today, required=True)

    cost_type = fields.Selection([
        ('planned', 'Planned'),
        ('actual', 'Actual'),
        ('both', 'Both Planned & Actual'),
    ], string='Cost Type', default='both')

    amount = fields.Monetary(
        string='Amount',
        currency_field='currency_id',
        compute='_compute_amount',
        inverse='_inverse_amount',
        store=True,
    )

    planned_amount = fields.Monetary(string='Planned Amount', currency_field='currency_id', default=0.0)
    actual_amount = fields.Monetary(string='Actual Amount', currency_field='currency_id', default=0.0)
    performance_percentage = fields.Float(string='Performance %', compute='_compute_performance', store=True)

    notes = fields.Text(string='Notes')

    @api.depends('planned_amount', 'actual_amount')
    def _compute_amount(self):
        for rec in self:
            rec.amount = rec.actual_amount or rec.planned_amount or 0.0

    def _inverse_amount(self):
        for rec in self:
            if rec.cost_type == 'planned':
                rec.planned_amount = rec.amount
            elif rec.cost_type == 'actual':
                rec.actual_amount = rec.amount
            else:
                if not rec.planned_amount:
                    rec.planned_amount = rec.amount
                rec.actual_amount = rec.amount

    @api.depends('planned_amount', 'actual_amount')
    def _compute_performance(self):
        for rec in self:
            rec.performance_percentage = round(
                (rec.actual_amount / rec.planned_amount) if rec.planned_amount else 0.0, 4
            )
