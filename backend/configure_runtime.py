from getpass import getpass
from pathlib import Path
from dotenv import dotenv_values, set_key
from sqlalchemy.engine import make_url

path = Path(__file__).resolve().parents[1] / '.env'
base = make_url(dotenv_values(path)['DATABASE_URL'])
password = getpass('Existing markethub_app password: ')
if not password:
    raise SystemExit('Password cannot be empty')
url = base.set(username='markethub_app', password=password, database='markethub')
set_key(str(path), 'APP_DATABASE_URL', url.render_as_string(hide_password=False))
print('APP_DATABASE_URL configured in local .env; no credentials displayed.')
