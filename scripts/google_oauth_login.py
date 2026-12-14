"""Google OAuth 최초 로그인 (한 번만). refresh token을 .secrets/google_token.json에 저장한다.

실행: uv run python scripts/google_oauth_login.py
- 브라우저에서 Google 로그인 → 두 권한 허용
  · drive.readonly: 접수함에 사람이 직접 올린 이력서 읽기 (D8: 서류 검증은 읽기만)
  · drive.file: 화면에서 첨부한 서류를 접수함에 올리기. 이 앱이 만든 파일에만 쓸 수 있다
    (drive.file만으로는 사람이 직접 올린 파일을 읽을 수 없어 readonly를 함께 받는다)
- 리디렉트 주소: http://127.0.0.1:8085/callback
  (웹 애플리케이션 클라이언트라면 Google Cloud 콘솔의 '승인된 리디렉션 URI'에 이 주소를 추가해야 한다)
"""
import base64
import hashlib
import json
import os
import secrets
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.shared.core.config import REPO_ROOT, get_settings
from src.shared.infra.google_auth import DRIVE_FILE, DRIVE_READONLY, TOKEN_URL

PORT = 8085
REDIRECT_URI = f"http://127.0.0.1:{PORT}/callback"
TOKEN_PATH = REPO_ROOT / ".secrets" / "google_token.json"


def main() -> None:
    s = get_settings()
    if not (s.google_cloud_client_id and s.google_cloud_client_secret):
        sys.exit(".env에 GOOGLE_CLOUD_CLIENT_ID / GOOGLE_CLOUD_CLIENT_SECRET이 필요합니다.")

    state = secrets.token_urlsafe(24)  # CSRF 방지
    verifier = secrets.token_urlsafe(64)  # PKCE
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": s.google_cloud_client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": f"{DRIVE_READONLY} {DRIVE_FILE}",
        "access_type": "offline",  # refresh token 받기
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })

    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("로그인 처리 완료. 이 창을 닫고 터미널을 확인하세요.".encode())

        def log_message(self, *args):  # 요청 URL(code 포함)을 콘솔에 찍지 않음
            pass

    print("브라우저에서 Google 로그인을 진행하세요. 자동으로 안 열리면 아래 주소를 여세요:\n")
    print(url, "\n", flush=True)
    webbrowser.open(url)
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    while "code" not in result and "error" not in result:
        server.handle_request()

    if result.get("error"):
        sys.exit(f"로그인 실패: {result['error']}")
    if result.get("state") != state:
        sys.exit("state 불일치: 로그인을 다시 시도하세요.")

    r = httpx.post(TOKEN_URL, data={
        "client_id": s.google_cloud_client_id,
        "client_secret": s.google_cloud_client_secret.get_secret_value(),
        "code": result["code"],
        "code_verifier": verifier,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }, timeout=15)
    data = r.json()
    if r.status_code != 200 or "refresh_token" not in data:
        sys.exit(f"토큰 교환 실패: {r.status_code} {data.get('error', '')} {data.get('error_description', '')}")

    TOKEN_PATH.parent.mkdir(mode=0o700, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps({"refresh_token": data["refresh_token"], "scope": data.get("scope")}))
    os.chmod(TOKEN_PATH, 0o600)
    print(f"저장 완료: {TOKEN_PATH.relative_to(REPO_ROOT)} (권한: {data.get('scope')})")


if __name__ == "__main__":
    main()
