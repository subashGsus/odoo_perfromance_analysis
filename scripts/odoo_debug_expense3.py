import traceback
from datetime import date

emp = env['hr.employee'].sudo().search([('employee_code', '=', 'ANM001')], limit=1)
product = env['product.product'].sudo().search([('can_be_expensed', '=', True), ('active', '=', True)], limit=1)
company = emp.company_id
vals = {
    'date': date.today().isoformat(), 'product_id': product.id, 'total_amount': 100.0,
    'quantity': 1, 'employee_id': emp.id, 'company_id': company.id,
    'currency_id': company.currency_id.id,
}
try:
    pub = env.ref('base.public_user')
    print('PUBLIC_REF', pub.id, pub.login, 'company=', pub.company_id.id if pub.company_id else None)
except Exception:
    pub = None
    print('PUBLIC_REF_NOT_FOUND')
    traceback.print_exc()

if pub:
    print('--- Reproduce HTTP: env(user=public).sudo() create + sudo submit ---')
    try:
        exp = env(user=pub.id)['hr.expense'].sudo().create(dict(vals, name='DEBUG3 public-sudo'))
        print('CREATED', exp.id, exp.state, 'manager=', exp.manager_id)
        exp.sudo().action_submit()
        print('SUBMITTED', exp.state)
    except Exception:
        traceback.print_exc()
    print('--- Fix candidate: sudo create, then with_user(SUPERUSER) submit ---')
    try:
        exp2 = env(user=pub.id)['hr.expense'].sudo().create(dict(vals, name='DEBUG3 with_user1'))
        print('CREATED2', exp2.id, exp2.state)
        exp2.with_user(1).action_submit()
        print('SUBMITTED2', exp2.state, exp2.approval_state)
    except Exception:
        traceback.print_exc()
