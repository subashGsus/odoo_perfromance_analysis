import traceback
from datetime import date

emp = env['hr.employee'].sudo().search([('employee_code', '=', 'ANM001')], limit=1)
product = env['product.product'].sudo().search([('can_be_expensed', '=', True), ('active', '=', True)], limit=1)
company = emp.company_id
public = env['res.users'].sudo().search([('login', '=', 'public')], limit=1)
print('PUBLIC USER', public.id, public.name)
vals = {
    'name': 'DEBUG2 expense public-env',
    'date': date.today().isoformat(),
    'product_id': product.id,
    'total_amount': 100.0,
    'quantity': 1,
    'employee_id': emp.id,
    'company_id': company.id,
    'currency_id': company.currency_id.id,
}

# Variant A: create + submit entirely as SUPERUSER env
print('--- Variant A: env(user=SUPERUSER) ---')
try:
    exp_a = env(user=1)['hr.expense'].create(dict(vals, name='DEBUG2-A superuser-env'))
    print('A CREATED', exp_a.id, exp_a.state)
    exp_a.action_submit()
    print('A SUBMITTED', exp_a.state, exp_a.approval_state)
except Exception:
    traceback.print_exc()

# Variant B: create sudo under public env (like HTTP controller), submit with_user(1)
print('--- Variant B: public-env sudo create, with_user(1) submit ---')
try:
    exp_b = env(user=public.id)['hr.expense'].sudo().create(dict(vals, name='DEBUG2-B public-sudo'))
    print('B CREATED', exp_b.id, exp_b.state)
    exp_b.with_user(1).action_submit()
    print('B SUBMITTED', exp_b.state, exp_b.approval_state)
except Exception:
    traceback.print_exc()
