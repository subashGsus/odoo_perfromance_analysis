import traceback
from datetime import date

emp = env['hr.employee'].sudo().search([('employee_code', '=', 'ANM001')], limit=1)
print('EMP', emp.id, emp.name, 'company=', emp.company_id.id if emp.company_id else None,
      'currency=', emp.company_id.currency_id.id if emp.company_id and emp.company_id.currency_id else None,
      'user_id=', emp.user_id.id if emp.user_id else None,
      'parent=', emp.parent_id.name if emp.parent_id else None,
      'parent_user=', emp.parent_id.user_id.id if emp.parent_id and emp.parent_id.user_id else None,
      'expense_manager=', emp.expense_manager_id.id if getattr(emp, 'expense_manager_id', None) else None)
product = env['product.product'].sudo().search([('can_be_expensed', '=', True), ('active', '=', True)], limit=1)
print('PRODUCT', product.id, product.name, 'can_be_expensed=', product.can_be_expensed)
company = emp.company_id
try:
    expense = env['hr.expense'].sudo().create({
        'name': 'DEBUG expense shell',
        'date': date.today().isoformat(),
        'product_id': product.id,
        'total_amount': 100.0,
        'quantity': 1,
        'employee_id': emp.id,
        'company_id': company.id,
        'currency_id': company.currency_id.id,
    })
    print('CREATED', expense.id, 'state=', expense.state, 'manager=', expense.manager_id.id if expense.manager_id else None, 'currency=', expense.currency_id.id if expense.currency_id else None)
    expense.sudo().action_submit()
    print('SUBMITTED state=', expense.state, 'approval_state=', expense.approval_state)
except Exception:
    traceback.print_exc()
