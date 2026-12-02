from neo4j import READ_ACCESS, GraphDatabase, Query

from app.config import Settings


class Neo4jDatabase:
    def __init__(self, settings: Settings):
        self.database = settings.neo4j_database
        self.driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
            connection_timeout=3,
            connection_acquisition_timeout=5,
            max_connection_pool_size=10,
            max_transaction_retry_time=0,
        )

    def probe(self) -> bool:
        with self.driver.session(
            database=self.database, default_access_mode=READ_ACCESS
        ) as session:
            record = session.run(Query("RETURN 1 AS ok", timeout=3)).single(strict=True)
            return record["ok"] == 1

    def close(self) -> None:
        self.driver.close()
