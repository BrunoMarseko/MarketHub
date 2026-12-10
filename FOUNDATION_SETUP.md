# MarketHub foundation migration

Extract into the existing C:\Projects\MarketHub folder, merging directories. No credentials or environment files are included. From the project root in PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current
Push-Location backend
.\.venv\Scripts\python.exe -m pytest tests\test_foundation.py -q
Pop-Location
```

The first migration creates seven tables and seeds currencies and roles. It also creates updated_at triggers. SQLAlchemy Core metadata is used for this initial layer; ORM mappings and API authorization follow later. The migration contains a frozen copy of the initial metadata; future changes must use new migrations. The SQL export is for inspection only, not a second installation path. No live exchange rates or real accounts are seeded. Tests use rollback and synthetic records; run only against the development database. Identity sequences may advance during tests. Seller-role enforcement and rate immutability are deferred until the relevant services and order tables exist. Current database user is the Docker bootstrap superuser; create a restricted runtime role before public deployment.

Validation performed during package creation: Python compilation and Alembic offline PostgreSQL SQL generation. Live PostgreSQL execution was not available in the authoring environment; apply and test on your laptop.
