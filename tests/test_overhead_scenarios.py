# -*- coding: utf-8 -*-
from datetime import date
from dateutil.relativedelta import relativedelta
from odoo.tests.common import TransactionCase, tagged
from odoo.exceptions import ValidationError


@tagged('post_install', '-at_install')
class TestProjectCostingScenarios(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.currency = cls.env.company.currency_id

        # Create test projects
        cls.project_a = cls.env['toptech.project.costing'].create({
            'name': 'Project Alpha',
            'client_name': 'Client A',
            'contract_value': 500000.0,
            'status': 'in_progress',
            'start_date': date(2026, 1, 1),
            'planned_end_date': date(2026, 3, 1),  # 2 months
        })
        cls.project_b = cls.env['toptech.project.costing'].create({
            'name': 'Project Beta',
            'client_name': 'Client B',
            'contract_value': 750000.0,
            'status': 'in_progress',
            'start_date': date(2026, 1, 1),
            'planned_end_date': date(2026, 5, 1),  # 4 months
        })
        cls.project_c = cls.env['toptech.project.costing'].create({
            'name': 'Project Gamma',
            'client_name': 'Client C',
            'contract_value': 1000000.0,
            'status': 'in_progress',
            'start_date': date(2026, 1, 1),
            'planned_end_date': date(2026, 7, 1),  # 6 months
        })

        # Create test employee
        cls.employee = cls.env['hr.employee'].create({
            'name': 'John Doe',
        })

        # Add resources to projects for resource cost scenario
        cls.res_a = cls.env['toptech.project.resource'].create({
            'project_id': cls.project_a.id,
            'employee_id': cls.employee.id,
            'monthly_cost': 10000.0,
            'allocation_percentage': 100.0,
            'number_of_months': 2.0,  # planned_cost = 20,000
            'actual_cost': 20000.0,
            'cost_type': 'both',
        })
        cls.res_b = cls.env['toptech.project.resource'].create({
            'project_id': cls.project_b.id,
            'employee_id': cls.employee.id,
            'monthly_cost': 10000.0,
            'allocation_percentage': 100.0,
            'number_of_months': 3.0,  # planned_cost = 30,000
            'actual_cost': 30000.0,
            'cost_type': 'both',
            'allow_over_allocation': True,
        })
        cls.res_c = cls.env['toptech.project.resource'].create({
            'project_id': cls.project_c.id,
            'employee_id': cls.employee.id,
            'monthly_cost': 10000.0,
            'allocation_percentage': 100.0,
            'number_of_months': 5.0,  # planned_cost = 50,000
            'actual_cost': 50000.0,
            'cost_type': 'both',
            'allow_over_allocation': True,
        })

        # Create an overhead pool of $120,000
        cls.overhead_pool = cls.env['toptech.project.overhead'].create({
            'name': 'Overhead October 2026',
            'date_start': date(2026, 10, 1),
            'date_end': date(2026, 10, 31),
            'rent': 60000.0,
            'electricity': 20000.0,
            'internet': 10000.0,
            'office_expenses': 15000.0,
            'administration': 10000.0,
            'management': 5000.0,
            # Total = 120,000.0
        })

    def test_01_allocation_equal(self):
        """Scenario 1: Overhead Allocation - Equal by project"""
        self.assertEqual(self.overhead_pool.total_overhead, 120000.0)

        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'equal',
            'cost_type': 'actual',
            'project_ids': [(6, 0, [self.project_a.id, self.project_b.id, self.project_c.id])],
        })
        wizard.action_confirm_allocation()

        # 120,000 / 3 = 40,000 each
        allocations = self.overhead_pool.allocation_ids
        self.assertEqual(len(allocations), 3)
        self.assertAlmostEqual(self.overhead_pool.allocated_total, 120000.0, places=2)
        self.assertAlmostEqual(self.overhead_pool.unallocated_balance, 0.0, places=2)

        for alloc in allocations:
            self.assertAlmostEqual(alloc.allocated_amount, 40000.0, places=2)
            self.assertEqual(alloc.allocation_method, 'equal')
            self.assertEqual(alloc.cost_type, 'actual')

        # Check project costing reflects the overhead
        self.assertAlmostEqual(self.project_a.actual_overhead_cost, 40000.0, places=2)
        self.assertAlmostEqual(self.project_b.actual_overhead_cost, 40000.0, places=2)
        self.assertAlmostEqual(self.project_c.actual_overhead_cost, 40000.0, places=2)

    def test_02_allocation_duration(self):
        """Scenario 2: Overhead Allocation - By project duration"""
        # Durations: Alpha = 2, Beta = 4, Gamma = 6 (Total = 12)
        # Expected shares: 2/12 = 16.67%, 4/12 = 33.33%, 6/12 = 50.00%
        # Expected amounts: Alpha = 20,000, Beta = 40,000, Gamma = 60,000
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'duration',
            'cost_type': 'actual',
            'project_ids': [(6, 0, [self.project_a.id, self.project_b.id, self.project_c.id])],
        })
        wizard.action_confirm_allocation()

        self.assertAlmostEqual(self.overhead_pool.allocated_total, 120000.0, places=2)
        self.assertAlmostEqual(self.overhead_pool.unallocated_balance, 0.0, places=2)

        alloc_a = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_a)
        alloc_b = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_b)
        alloc_c = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_c)

        self.assertAlmostEqual(alloc_a.allocated_amount, 20000.0, places=2)
        self.assertAlmostEqual(alloc_b.allocated_amount, 40000.0, places=2)
        self.assertAlmostEqual(alloc_c.allocated_amount, 60000.0, places=2)

    def test_03_allocation_resource_cost(self):
        """Scenario 3: Overhead Allocation - By resource cost (default)"""
        # Resource costs: Alpha = 20,000, Beta = 30,000, Gamma = 50,000 (Total = 100,000)
        # Expected shares: Alpha = 20%, Beta = 30%, Gamma = 50%
        # Pool $120,000 -> Alpha = 24,000, Beta = 36,000, Gamma = 60,000
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'resource_cost',
            'cost_type': 'actual',
            'project_ids': [(6, 0, [self.project_a.id, self.project_b.id, self.project_c.id])],
        })
        wizard.action_confirm_allocation()

        self.assertAlmostEqual(self.overhead_pool.allocated_total, 120000.0, places=2)
        self.assertAlmostEqual(self.overhead_pool.unallocated_balance, 0.0, places=2)

        alloc_a = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_a)
        alloc_b = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_b)
        alloc_c = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_c)

        self.assertAlmostEqual(alloc_a.allocated_amount, 24000.0, places=2)
        self.assertAlmostEqual(alloc_b.allocated_amount, 36000.0, places=2)
        self.assertAlmostEqual(alloc_c.allocated_amount, 60000.0, places=2)

    def test_04_allocation_percentage(self):
        """Scenario 4: Overhead Allocation - By project percentage"""
        # Custom shares: Alpha = 25%, Beta = 35%, Gamma = 40% (Total = 100%)
        # Expected amounts: Alpha = 30,000, Beta = 42,000, Gamma = 48,000
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'percentage',
            'cost_type': 'actual',
            'project_ids': [(6, 0, [self.project_a.id, self.project_b.id, self.project_c.id])],
            'line_ids': [
                (0, 0, {'project_id': self.project_a.id, 'allocation_percentage': 25.0}),
                (0, 0, {'project_id': self.project_b.id, 'allocation_percentage': 35.0}),
                (0, 0, {'project_id': self.project_c.id, 'allocation_percentage': 40.0}),
            ]
        })
        wizard.action_confirm_allocation()

        self.assertAlmostEqual(self.overhead_pool.allocated_total, 120000.0, places=2)

        alloc_a = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_a)
        alloc_b = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_b)
        alloc_c = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_c)

        self.assertAlmostEqual(alloc_a.allocated_amount, 30000.0, places=2)
        self.assertAlmostEqual(alloc_b.allocated_amount, 42000.0, places=2)
        self.assertAlmostEqual(alloc_c.allocated_amount, 48000.0, places=2)

    def test_05_allocation_manual(self):
        """Scenario 5: Overhead Allocation - Manual allocation"""
        # Custom amounts: Alpha = 50,000, Beta = 50,000, Gamma = 20,000 (Total = 120,000)
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'manual',
            'cost_type': 'actual',
            'project_ids': [(6, 0, [self.project_a.id, self.project_b.id, self.project_c.id])],
            'line_ids': [
                (0, 0, {'project_id': self.project_a.id, 'allocated_amount': 50000.0}),
                (0, 0, {'project_id': self.project_b.id, 'allocated_amount': 50000.0}),
                (0, 0, {'project_id': self.project_c.id, 'allocated_amount': 20000.0}),
            ]
        })
        wizard.action_confirm_allocation()

        self.assertAlmostEqual(self.overhead_pool.allocated_total, 120000.0, places=2)

        alloc_a = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_a)
        alloc_b = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_b)
        alloc_c = self.overhead_pool.allocation_ids.filtered(lambda a: a.project_id == self.project_c)

        self.assertAlmostEqual(alloc_a.allocated_amount, 50000.0, places=2)
        self.assertAlmostEqual(alloc_b.allocated_amount, 50000.0, places=2)
        self.assertAlmostEqual(alloc_c.allocated_amount, 20000.0, places=2)

    def test_06_cost_type_planned_vs_actual(self):
        """Scenario 6: Overhead Allocation - Cost Type separation"""
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'equal',
            'cost_type': 'planned',
            'project_ids': [(6, 0, [self.project_a.id])],
        })
        wizard.action_confirm_allocation()

        # Project Alpha planned overhead must reflect 120,000, actual must remain 0
        self.assertAlmostEqual(self.project_a.planned_overhead_cost, 120000.0, places=2)
        self.assertAlmostEqual(self.project_a.actual_overhead_cost, 0.0, places=2)

        # Re-allocate with cost_type 'both'
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'equal',
            'cost_type': 'both',
            'project_ids': [(6, 0, [self.project_a.id])],
        })
        wizard.action_confirm_allocation()

        self.assertAlmostEqual(self.project_a.planned_overhead_cost, 120000.0, places=2)
        self.assertAlmostEqual(self.project_a.actual_overhead_cost, 120000.0, places=2)

    def test_07_validation_errors(self):
        """Scenario 7: Allocation Validations and Guardrails"""
        # Empty pool amount
        empty_pool = self.env['toptech.project.overhead'].create({
            'name': 'Empty Pool',
            'date_start': date(2026, 1, 1),
            'date_end': date(2026, 1, 31),
        })
        wizard = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': empty_pool.id,
            'allocation_method': 'equal',
            'project_ids': [(6, 0, [self.project_a.id])],
        })
        with self.assertRaises(ValidationError):
            wizard.action_confirm_allocation()

        # Percentage exceeding 100%
        wizard_over_pct = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'percentage',
            'project_ids': [(6, 0, [self.project_a.id, self.project_b.id])],
            'line_ids': [
                (0, 0, {'project_id': self.project_a.id, 'allocation_percentage': 70.0}),
                (0, 0, {'project_id': self.project_b.id, 'allocation_percentage': 50.0}),
            ]
        })
        with self.assertRaises(ValidationError):
            wizard_over_pct.action_confirm_allocation()

        # Manual amount exceeding pool total
        wizard_over_amt = self.env['toptech.overhead.allocation.wizard'].create({
            'overhead_id': self.overhead_pool.id,
            'allocation_method': 'manual',
            'project_ids': [(6, 0, [self.project_a.id])],
            'line_ids': [
                (0, 0, {'project_id': self.project_a.id, 'allocated_amount': 200000.0}),
            ]
        })
        with self.assertRaises(ValidationError):
            wizard_over_amt.action_confirm_allocation()

    def test_08_direct_expense_performance(self):
        """Scenario 8: Direct Expenses and Performance Percentage"""
        exp_hw = self.env['toptech.project.expense'].create({
            'project_id': self.project_a.id,
            'expense_type': 'hardware',
            'description': 'Server installation',
            'cost_type': 'both',
            'planned_amount': 50000.0,
            'actual_amount': 60000.0,
        })
        exp_trans = self.env['toptech.project.expense'].create({
            'project_id': self.project_a.id,
            'expense_type': 'transportation',
            'description': 'Transport to site',
            'cost_type': 'both',
            'planned_amount': 40000.0,
            'actual_amount': 45000.0,
        })

        # Decimal ratio for widget="percentage": 60,000 / 50,000 = 1.20 (120%)
        self.assertAlmostEqual(exp_hw.performance_percentage, 1.20, places=4)
        # 45,000 / 40,000 = 1.125 (112.5%)
        self.assertAlmostEqual(exp_trans.performance_percentage, 1.125, places=4)

        # Check project rollup
        self.assertAlmostEqual(self.project_a.planned_expense_cost, 90000.0, places=2)
        self.assertAlmostEqual(self.project_a.actual_expense_cost, 105000.0, places=2)
        self.assertAlmostEqual(self.project_a.expense_cost_variance, 15000.0, places=2)

    def test_09_post_implementation_support_and_ltv(self):
        """Scenario 9: Post-Implementation Support and Lifetime Financials"""
        support = self.env['toptech.project.support'].create({
            'project_id': self.project_a.id,
            'name': 'Annual SLA 2027',
            'support_start_date': date(2027, 1, 1),
            'support_end_date': date(2027, 12, 31),
            'number_of_months': 12.0,
            'monthly_support_revenue': 25000.0,       # Total 12 * 25,000 = 300,000
            'support_employee_monthly_cost': 5000.0,  # Total 12 * 5,000 = 60,000
            'support_allocation_percentage': 100.0,
        })
        self.assertAlmostEqual(support.total_support_revenue, 300000.0, places=2)
        self.assertAlmostEqual(support.total_support_cost, 60000.0, places=2)
        self.assertAlmostEqual(support.support_profit, 240000.0, places=2)
        self.assertAlmostEqual(support.support_margin, 80.0, places=2)

        # Check Lifetime financials rollup on Project Alpha
        # Implementation contract = 500,000, Support revenue = 300,000 -> Lifetime Revenue = 800,000
        self.assertAlmostEqual(self.project_a.lifetime_revenue, 800000.0, places=2)
        self.assertAlmostEqual(self.project_a.support_revenue, 300000.0, places=2)
        self.assertAlmostEqual(self.project_a.support_cost, 60000.0, places=2)
        self.assertAlmostEqual(self.project_a.support_profit, 240000.0, places=2)
