# MarketHub migration 002 — catalogue and inventory

Prerequisite: verified migration `0001_foundation`. Extract into the project root; only `backend/app/models.py` replaces an existing file. Existing migration 001 and credentials remain untouched. Review local changes before overwriting.

From `C:\Projects\MarketHub` in PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current
cd backend
.\.venv\Scripts\python.exe -m pytest tests -v | Tee-Object -FilePath ..\test_results\catalogue_tests.txt
```

Expected: revision 0002_catalogue, 13 business tables plus alembic_version, 14 passing tests (4 foundation and 10 catalogue). Tests roll back data changes; identity sequences may advance.

Use `adjust_inventory` for all stock changes, not direct UPDATE statements. It locks the inventory row and writes the movement in the same transaction. The development role can bypass this convention; restricted privileges and actor authorization are future work. The order_item_id reference is deferred until migration 003 creates order_items. Publishing rules, store currency immutability, price audit, full-text search and actual concurrent checkout tests are deferred. Category cycle validation is designed for READ COMMITTED; concurrency testing remains pending. Seed categories are bilingual synthetic examples. The SQL export is reference only: use Alembic to apply changes, not both paths.

Validation in authoring environment: Python compilation and Alembic offline SQL generation succeeded. No live PostgreSQL execution performed here. Avoid downgrading a populated database because downgrade removes the six tables and their data.
