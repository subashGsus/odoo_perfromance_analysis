# Odoo-side Expense API — Deploy Guide (Stage 4)

File: `kankriya_hrms/controllers/hrms_expense_api.py` (canonical copy in this
platform repo under `odoo_side/`; a copy was also placed in the local tree at
`D:\kankriya_test\kankriya_hrms\controllers\` and `controllers/__init__.py`
gained the single import line `from . import hrms_expense_api`).

Endpoints added (flat `{"status": ...}` envelope, Bearer token, employee from token only):
- `GET  /api/v1/hrms/expense-categories` → `{status, categories:[{id,name}]}` (products with `can_be_expensed=True`)
- `POST /api/v1/hrms/expenses/apply` `{description, date, category_id, amount}` → create `hr.expense` + `action_submit()` → `{id, state, total}` (400 + message on error)
- `GET  /api/v1/hrms/expenses` → own latest 50 `{id, description, date, category, amount, state}`
- `GET  /api/v1/hrms/leaves/types` → `{status, leave_types:[{id,name}]}`

Odoo 19 notes: amount uses `total_amount` (no `unit_amount`/`paid_by_employee`
in 19 CE `hr.expense`). If a test employee has no manager/expense-manager,
submit auto-validates → state `approved` instead of `submitted` (returned as-is).
Requires `hr_expense` installed (confirmed on local DB).

## Local deploy (already copied — run these)
```powershell
# 1) module upgrade (replace <DB> with your local HRMS database name)
odoo-bin -c odoo.conf -d <DB> -u kankriya_hrms --stop-after-init
# 2) restart your normal Odoo service/process
# 3) smoke test (get a token first via /api/v1/hrms/auth/login)
curl -s -H "Authorization: Bearer <token>" http://localhost:8023/api/v1/hrms/expenses
curl -s -H "Authorization: Bearer <token>" http://localhost:8023/api/v1/hrms/expense-categories
curl -s -H "Authorization: Bearer <token>" http://localhost:8023/api/v1/hrms/leaves/types
```
Generic copy form (if re-copying from the platform repo):
```powershell
copy odoo_side\kankriya_hrms\controllers\hrms_expense_api.py D:\kankriya_test\kankriya_hrms\controllers\
```

## Odoo.sh deploy
```bash
git add kankriya_hrms/controllers/hrms_expense_api.py kankriya_hrms/controllers/__init__.py
git commit -m "HRMS: expense API for performance platform"
git push origin <branch>   # odoo.sh auto-deploys
```
Then in the platform: activate the 4 expense endpoints in API Registry
(they seed inactive), and only change `ODOO_BASE_URL` in `.env` — no code change.
