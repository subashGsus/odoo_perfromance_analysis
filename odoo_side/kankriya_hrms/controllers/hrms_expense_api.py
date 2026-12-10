"""HRMS Expense + Leave Types REST API for the Performance Testing Platform.

NEW self-contained controller (Stage 4 deliverable). Follows the exact pattern of
app_auth_api.py / hrms_rest_api.py: flat {"status": ...} envelope, Bearer-token
auth, employee taken ONLY from the token, sudo() ORM access. Existing controller
files are NOT modified; only `controllers/__init__.py` gains one import line.

Odoo 19 field notes (verified against addons/hr_expense/models/hr_expense.py):
- There is NO `unit_amount` and NO `paid_by_employee` field in Odoo 19 CE.
  Amount is set via `total_amount` (its inverse derives `price_unit` in draft).
- Category = product.product with `can_be_expensed=True` (hr.expense domain).
- `hr.expense.action_submit()` REQUIRES a product/category. If the employee has
  no manager/expense-manager it auto-validates -> state may be 'approved'
  instead of 'submitted'; the actual state is always returned honestly.
- Requires module `hr_expense` installed in the database (confirmed locally).
"""
import json
import logging

from odoo import SUPERUSER_ID, fields, http
from odoo.http import request

_logger = logging.getLogger(__name__)

from .app_auth_api import _extract_bearer_token, _json_response


def _require_emp():
    token = _extract_bearer_token()
    emp = request.env['hr.employee'].sudo().verify_app_token(token)
    if not emp:
        return None, _json_response({'status': 'error', 'message': 'Unauthorized: invalid or expired token.'}, status=401)
    return emp, None


def _parse_json_body():
    try:
        return json.loads(request.httprequest.get_data(as_text=True) or '{}'), None
    except Exception:
        return None, _json_response({'status': 'error', 'message': 'Invalid JSON payload.'}, status=400)


class KankriyaHrmsExpenseController(http.Controller):

    # GET /api/v1/hrms/expense-categories -> [{id, name}] expense-usable products
    @http.route('/api/v1/hrms/expense-categories', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def api_expense_categories(self, **kwargs):
        emp, err = _require_emp()
        if err:
            return err
        products = request.env['product.product'].sudo().search([
            ('can_be_expensed', '=', True),
            ('active', '=', True),
        ], order='name')
        return _json_response({
            'status': 'ok',
            'categories': [{'id': p.id, 'name': p.name} for p in products],
        })

    # POST /api/v1/hrms/expenses/apply {description, date, category_id, amount}
    @http.route('/api/v1/hrms/expenses/apply', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    def api_expenses_apply(self, **kwargs):
        emp, err = _require_emp()
        if err:
            return err
        body, berr = _parse_json_body()
        if berr:
            return berr
        description = (body.get('description') or '').strip()
        date_value = body.get('date')
        category_id = body.get('category_id')
        amount = body.get('amount')
        if not description or not date_value or not category_id or amount is None:
            return _json_response({'status': 'error', 'message': 'description, date, category_id and amount are required.'}, status=400)
        try:
            amount = float(amount)
            fields.Date.from_string(str(date_value))
        except Exception:
            return _json_response({'status': 'error', 'message': 'amount must be a number and date must be YYYY-MM-DD.'}, status=400)
        if amount <= 0:
            return _json_response({'status': 'error', 'message': 'amount must be greater than zero.'}, status=400)

        product = request.env['product.product'].sudo().browse(int(category_id))
        if not product.exists() or not product.can_be_expensed:
            return _json_response({'status': 'error', 'message': 'Invalid expense category.'}, status=400)

        expense = None
        try:
            company = emp.company_id or request.env.company
            # NOTE: under auth='none' the request env user is the public user; several
            # hr.expense computes expect a real user env ("Expected singleton: res.users()").
            # Run create+submit as SUPERUSER (explicit employee_id still scopes the record
            # to the token employee — verified in Odoo shell with public-env reproduction).
            env_as_super = request.env['hr.expense'].with_user(SUPERUSER_ID)
            expense = env_as_super.create({
                'name': description,
                'date': date_value,
                'product_id': product.id,
                'total_amount': amount,
                'quantity': 1,
                'employee_id': emp.id,
                'company_id': company.id,
                # currency_id is required+computed in 19 but stays null when the
                # sudo/API env company differs — set it explicitly from the company.
                'currency_id': company.currency_id.id,
            })
            expense.with_user(SUPERUSER_ID).action_submit()
        except Exception as exc:
            _logger.exception("hrms_expense apply failed for employee %s", emp.id)
            if expense:
                try:
                    expense.with_user(SUPERUSER_ID).unlink()
                except Exception:
                    pass
            return _json_response({'status': 'error', 'message': str(exc)}, status=400)
        return _json_response({
            'status': 'ok',
            'id': expense.id,
            'state': expense.state,
            'total': float(expense.total_amount or 0),
        })

    # GET /api/v1/hrms/expenses -> own latest 50
    @http.route('/api/v1/hrms/expenses', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def api_expenses_list(self, **kwargs):
        emp, err = _require_emp()
        if err:
            return err
        expenses = request.env['hr.expense'].sudo().search(
            [('employee_id', '=', emp.id)], order='date desc, id desc', limit=50)
        return _json_response({
            'status': 'ok',
            'expenses': [{
                'id': e.id,
                'description': e.name or '',
                'date': str(e.date or ''),
                'category': e.product_id.name or '',
                'amount': float(e.total_amount or 0),
                'state': e.state,
            } for e in expenses],
        })

    # GET /api/v1/hrms/leaves/types -> [{id, name}] dropdown source
    @http.route('/api/v1/hrms/leaves/types', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def api_leave_types(self, **kwargs):
        emp, err = _require_emp()
        if err:
            return err
        leave_types = request.env['hr.leave.type'].sudo().search([], order='name')
        return _json_response({
            'status': 'ok',
            'leave_types': [{'id': lt.id, 'name': lt.name} for lt in leave_types],
        })
