import os
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker

if os.getenv("POSTGRES_HOST"):
    database_url = URL.create("postgresql+psycopg", username=os.getenv("POSTGRES_USER", "opspilot"), password=os.environ["POSTGRES_PASSWORD"], host=os.environ["POSTGRES_HOST"], database=os.getenv("POSTGRES_DB", "opspilot"))
else:
    database_url = os.getenv("DATABASE_URL", "sqlite:///./opspilot.db")
engine = create_engine(database_url, connect_args={"check_same_thread": False} if str(database_url).startswith("sqlite") else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    with SessionLocal() as session:
        yield session
