import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=False)

def database_url():
    return os.environ['DATABASE_URL']

def make_engine():
    return create_engine(database_url(), pool_pre_ping=True, connect_args={'connect_timeout': 5})
