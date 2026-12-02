from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import Settings


class MySQLDatabase:
    def __init__(self, settings: Settings):
        self.engine = create_engine(
            settings.mysql_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_timeout=5,
            pool_recycle=1800,
            connect_args={"connect_timeout": 3, "read_timeout": 3, "write_timeout": 3},
        )
        # Future business requests must each open their own Session.
        # A Session is never shared between requests; commits are explicit.
        self.session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def probe(self) -> bool:
        with self.engine.connect() as connection:
            return connection.execute(text("SELECT 1")).scalar_one() == 1

    def close(self) -> None:
        self.engine.dispose()
