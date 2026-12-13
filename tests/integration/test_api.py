"""API 통합 테스트 (§9 '재시작 후 복구', 소유권 404, 승인 409).

메모리 모드: 항상 실행. Postgres 모드: DATABASE_URL로 접속되면 실행, 아니면 skip.
재시작 테스트는 앱을 닫았다가 같은 DB로 새 앱을 띄워 같은 thread를 이어서 승인한다.
"""
import asyncio

import psycopg
import pytest
from fastapi.testclient import TestClient

from src.main import create_app
from src.shared.core.config import Settings

BODY = {
    "candidate_alias": "C001",
    "resume_files": ["resumes/C001.pdf"],
    "application": {"declared_years_of_exp": 4.9, "desired_salary": 5400, "available_in_weeks": 4},
}
ALICE, BOB = {"X-User-Id": "alice"}, {"X-User-Id": "bob"}


def _pg_settings() -> Settings | None:
    s = Settings(llm_backend="fake", salary_backend="fake")
    if s.database_url is None:
        return None
    try:
        psycopg.connect(s.database_url.get_secret_value(), connect_timeout=2).close()
    except psycopg.OperationalError:
        return None
    return s


def wait_until_ready(client: TestClient, thread_id: str) -> dict:
    service = client.app.state.screening_service
    client.portal.call(service.wait, thread_id)  # 백그라운드 심사 완료까지 대기
    return client.get(f"/v1/candidate/{thread_id}/dossier", headers=ALICE).json()


@pytest.fixture
def memory_client():
    with TestClient(create_app(Settings(database_url=None, llm_backend="fake", salary_backend="fake"))) as c:
        yield c


def test_screen_returns_server_uuid_and_reaches_approval(memory_client):
    r = memory_client.post("/v1/candidate/screen", json=BODY, headers=ALICE)
    assert r.status_code == 202
    thread_id = r.json()["thread_id"]
    dossier = wait_until_ready(memory_client, thread_id)
    assert dossier["status"] == "awaiting_approval"
    assert dossier["ai_recommendation"] == "PASS"
    assert "5400" not in r.text + str(dossier)  # 희망 연봉이 응답에 없음


def test_other_user_gets_404_and_invalid_id_422(memory_client):
    thread_id = memory_client.post("/v1/candidate/screen", json=BODY, headers=ALICE).json()["thread_id"]
    wait_until_ready(memory_client, thread_id)
    assert memory_client.get(f"/v1/candidate/{thread_id}/dossier", headers=BOB).status_code == 404
    r = memory_client.post(f"/v1/candidate/{thread_id}/approval", json={"action": "approve"}, headers=BOB)
    assert r.status_code == 404
    assert memory_client.get("/v1/candidate/not-a-uuid/dossier", headers=ALICE).status_code == 422
    assert memory_client.get(f"/v1/candidate/{thread_id}/dossier").status_code == 401


def test_double_approval_is_409(memory_client):
    thread_id = memory_client.post("/v1/candidate/screen", json=BODY, headers=ALICE).json()["thread_id"]
    wait_until_ready(memory_client, thread_id)
    first = memory_client.post(f"/v1/candidate/{thread_id}/approval", json={"action": "approve"}, headers=ALICE)
    assert first.status_code == 200 and first.json()["status"] == "published"
    second = memory_client.post(f"/v1/candidate/{thread_id}/approval", json={"action": "approve"}, headers=ALICE)
    assert second.status_code == 409


def test_validation_error_does_not_echo_salary(memory_client):
    bad = {**BODY, "application": {**BODY["application"], "desired_salary": -987654}}
    r = memory_client.post("/v1/candidate/screen", json=bad, headers=ALICE)
    assert r.status_code == 422 and "987654" not in r.text


def test_html_pages_render(memory_client):
    memory_client.cookies.set("demo_user", "alice")
    r = memory_client.post("/candidates", data={"sample": "C003"}, follow_redirects=False)
    assert r.status_code == 303
    thread_id = r.headers["location"].rsplit("/", 1)[-1]
    wait_until_ready(memory_client, thread_id)
    page = memory_client.get(f"/candidates/{thread_id}")
    assert page.status_code == 200 and "승인하고 Notion에 발행" in page.text
    assert "6800" not in page.text
    assert memory_client.get("/candidates").status_code == 200


@pytest.mark.skipif(_pg_settings() is None, reason="Postgres(DATABASE_URL)에 접속할 수 없음")
def test_restart_recovery_with_postgres():
    settings = _pg_settings()
    with TestClient(create_app(settings)) as app1:
        thread_id = app1.post("/v1/candidate/screen", json=BODY, headers=ALICE).json()["thread_id"]
        before = wait_until_ready(app1, thread_id)
        assert before["status"] == "awaiting_approval"
    # ── 앱 종료 (메모리 상태 전부 사라짐) → 같은 DB로 새 앱 ──
    with TestClient(create_app(settings)) as app2:
        after = app2.get(f"/v1/candidate/{thread_id}/dossier", headers=ALICE).json()
        assert after["status"] == "awaiting_approval"
        assert after["conflicts"] == before["conflicts"]
        assert app2.get(f"/v1/candidate/{thread_id}/dossier", headers=BOB).status_code == 404
        done = app2.post(f"/v1/candidate/{thread_id}/approval", json={"action": "approve"}, headers=ALICE)
        assert done.status_code == 200 and done.json()["status"] == "published"

    # 체크포인트(바이너리 msgpack)에 희망 연봉 칸 자체가 없는지 직접 확인.
    # 숫자는 바이너리로 저장돼 문자열 검색이 무의미하므로 키 이름으로 찾는다.
    async def checkpoint_contains(needle: bytes) -> bool:
        async with await psycopg.AsyncConnection.connect(settings.database_url.get_secret_value()) as conn:
            hits = 0
            for sql in (
                "SELECT count(*) FROM checkpoint_writes WHERE thread_id = %s AND position(%s in blob) > 0",
                "SELECT count(*) FROM checkpoint_blobs WHERE thread_id = %s AND position(%s in blob) > 0",
                "SELECT count(*) FROM checkpoints WHERE thread_id = %s AND position(%s in convert_to(checkpoint::text, 'UTF8')) > 0",
            ):
                cur = await conn.execute(sql, (thread_id, needle))
                hits += (await cur.fetchone())[0]
            return hits > 0

    assert asyncio.run(checkpoint_contains(b"candidate_alias"))  # 검사 방법이 동작하는지 (양성 대조)
    assert not asyncio.run(checkpoint_contains(b"desired_salary"))
