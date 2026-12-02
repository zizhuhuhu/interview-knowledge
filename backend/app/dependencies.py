from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.databases["mysql"].session_factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise


Db = Annotated[Session, Depends(get_db)]
