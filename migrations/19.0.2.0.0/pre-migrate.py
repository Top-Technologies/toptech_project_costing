# -*- coding: utf-8 -*-
import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)

_TYPE_DEFAULT = {
    'character varying': "''",
    'character': "''",
    'text': "''",
    'boolean': 'false',
    'smallint': '0',
    'integer': '0',
    'bigint': '0',
    'numeric': '0',
    'double precision': '0',
    'real': '0',
}


def _temp_defaults_for_missing_partner_columns(cr, env):
    """Return the list of ``res.partner`` columns given a temporary DB default.

    During a *targeted* module upgrade the registry only contains the modules
    that belong to the upgrade graph. Required columns contributed by other
    installed modules (for example ``group_rfq`` / ``group_on`` from
    ``purchase_stock``) are unknown to the ORM, which therefore omits them from
    the INSERT and triggers a NOT NULL violation. Giving those columns a benign
    database default lets ORM-created partners (and thus employees) succeed.
    """
    known_fields = set(env['res.partner']._fields)
    cr.execute("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = 'res_partner'
          AND is_nullable = 'NO'
          AND column_default IS NULL
          AND column_name <> 'id'
    """)
    patched = []
    for column, data_type in cr.fetchall():
        if column in known_fields:
            continue
        literal = _TYPE_DEFAULT.get(data_type)
        if not literal:
            continue
        cr.execute('ALTER TABLE res_partner ALTER COLUMN "%s" SET DEFAULT %s' % (column, literal))
        patched.append(column)
    return patched


def _drop_temp_defaults(cr, columns):
    for column in columns:
        cr.execute('ALTER TABLE res_partner ALTER COLUMN "%s" DROP DEFAULT' % column)


def migrate(cr, version):
    """Backfill the new required ``employee_id`` on legacy resource lines.

    This runs *before* the model schema update so that the new required
    ``employee_id`` column can be safely set to ``NOT NULL`` afterwards.
    """
    if not version:
        return

    cr.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_name = 'toptech_project_resource'
          AND column_name = 'employee_id'
    """)
    if cr.fetchone():
        return

    cr.execute("ALTER TABLE toptech_project_resource ADD COLUMN employee_id integer")

    env = api.Environment(cr, SUPERUSER_ID, {})
    Employee = env['hr.employee']

    cr.execute("""
        SELECT id, name FROM toptech_project_resource
        WHERE name IS NOT NULL AND name <> ''
    """)
    rows = cr.fetchall()

    patched_columns = []
    try:
        for res_id, raw_name in rows:
            raw_name = (raw_name or '').strip()
            if not raw_name:
                continue
            employee = Employee.search([('name', '=ilike', raw_name)], limit=1)
            if not employee:
                for token in raw_name.split():
                    if len(token) < 4:
                        continue
                    employee = Employee.search([('name', 'ilike', token)], limit=1)
                    if employee:
                        break
            if not employee:
                if not patched_columns:
                    patched_columns = _temp_defaults_for_missing_partner_columns(cr, env)
                employee = Employee.create({'name': raw_name})
                _logger.info("Toptech migration: created employee '%s'", raw_name)
            cr.execute(
                "UPDATE toptech_project_resource SET employee_id = %s WHERE id = %s",
                (employee.id, res_id),
            )

        cr.execute("SELECT count(*) FROM toptech_project_resource WHERE employee_id IS NULL")
        remaining = cr.fetchone()[0]
        if remaining:
            if not patched_columns:
                patched_columns = _temp_defaults_for_missing_partner_columns(cr, env)
            fallback = Employee.create({'name': 'Unassigned Resource'})
            cr.execute(
                "UPDATE toptech_project_resource SET employee_id = %s WHERE employee_id IS NULL",
                (fallback.id,),
            )
            _logger.info("Toptech migration: assigned %s resource(s) to a fallback employee", remaining)
    finally:
        _drop_temp_defaults(cr, patched_columns)

    cr.execute("""
        UPDATE toptech_project_resource r
        SET name = e.name
        FROM hr_employee e
        WHERE r.employee_id = e.id
    """)
    _logger.info("Toptech migration: linked %s resource line(s) to employees", len(rows))
