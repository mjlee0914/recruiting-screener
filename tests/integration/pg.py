"""통합 테스트용 Postgres: 개발 DB를 더럽히지 않도록 별도 DB를 쓴다.

- TEST_DATABASE_URL이 있으면 그것을 쓴다.
- 없으면 DATABASE_URL의 DB 이름 뒤에 `_test`를 붙인 DB(예: screener → screener_test)를 쓰고, 없으면 만든다.
- 접속할 수 없거나 테스트 DB가 개발 DB와 같으면 None → Postgres 테스트는 skip.
"""
import os
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

from src.shared.core.config import Settings


def _with_db(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{name}"))


@lru_cache
def pg_test_url() -> str | None:
    dev = Settings().database_url
    dev_url = dev.get_secret_value() if dev else None
    url = os.environ.get("TEST_DATABASE_URL")
    try:
        if url is None:
            if dev_url is None:
                return None
            name = urlsplit(dev_url).path.lstrip("/") + "_test"
            url = _with_db(dev_url, name)
            with psycopg.connect(dev_url, autocommit=True, connect_timeout=2) as conn:
                exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
                if not exists:
                    conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        if dev_url and urlsplit(url).path == urlsplit(dev_url).path and urlsplit(url).netloc == urlsplit(dev_url).netloc:
            return None  # 개발 DB에서는 돌리지 않는다
        psycopg.connect(url, connect_timeout=2).close()
    except psycopg.OperationalError:
        return None
    return url


def pg_settings() -> Settings | None:
    url = pg_test_url()
    if url is None:
        return None
    return Settings(
        database_url=url, llm_backend="fake", salary_backend="fake",
        resume_source="fake", card_publisher="fake", drive_inbox_folder_id=None,
    )
