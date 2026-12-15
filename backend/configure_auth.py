from getpass import getpass
from pathlib import Path
import secrets
from dotenv import dotenv_values, set_key
from sqlalchemy.engine import make_url
from sqlalchemy import create_engine, text

path = Path(__file__).resolve().parents[1] / '.env'
config = dotenv_values(path)
base = make_url(config['DATABASE_URL'])
password = getpass('Existing markethub_auth password: ')
if not password:
    raise SystemExit('Password cannot be empty')
url = base.set(username='markethub_auth',password=password,database='markethub')
engine = create_engine(url,hide_parameters=True,connect_args={'connect_timeout':5})
try:
    with engine.connect() as c:
        row = c.execute(text('SELECT current_user,current_database(),rolsuper FROM pg_roles WHERE rolname=current_user')).one()
        if tuple(row)!=('markethub_auth','markethub',False):
            raise SystemExit('Unexpected authentication identity')
except Exception:
    raise SystemExit('Authentication connection failed; no configuration written') from None
finally:
    engine.dispose()
set_key(str(path),'AUTH_DATABASE_URL',url.render_as_string(hide_password=False))
if not config.get('AUTH_JWT_SECRET'):
    set_key(str(path),'AUTH_JWT_SECRET',secrets.token_hex(48))
print('Authentication settings saved in local .env; no credentials displayed.')
