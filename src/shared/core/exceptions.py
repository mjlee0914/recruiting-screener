"""공통 예외.

메시지에는 이력서 내용·이름·희망 연봉을 넣지 않는다. 그래프 노드는 PortError를 잡아서
상태의 errors에 코드만 기록하고 폴백 경로로 간다 (크래시 없음).
"""


class PortError(Exception):
    """외부 연동 실패의 공통 부모. code는 errors에 그대로 기록해도 안전한 짧은 문자열."""

    code = "PORT_ERROR"


class InboxUploadError(PortError):
    code = "INBOX_UPLOAD_ERROR"  # 화면에서 첨부한 파일을 Drive 접수함에 올리지 못함 (쓰기 권한 없음 포함)


class ResumeSourceError(PortError):
    code = "RESUME_SOURCE_ERROR"  # Drive에서 파일을 못 읽음


class SalaryBandError(PortError):
    code = "SALARY_BAND_ERROR"  # 연봉 밴드 MCP 실패 → SalaryPosition.UNKNOWN


class CardPublishError(PortError):
    code = "CARD_PUBLISH_ERROR"  # Notion 발행 실패


# ── 애플리케이션 예외 → main.py에서 HTTP 응답으로 바꾼다 ──
class AppError(Exception):
    status_code = 400
    code = "BAD_REQUEST"
    message = "잘못된 요청입니다."


class InvalidUpload(AppError):
    """첨부 파일 검사 실패. code만 바꿔 쓴다 (파일 이름·내용은 넣지 않음)."""

    code = "INVALID_UPLOAD"
    message = "첨부 파일을 확인하세요."

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ThreadNotFound(AppError):
    """없는 thread와 '남의' thread를 같은 404로 응답한다 (존재 여부를 노출하지 않음, IDOR 방지)."""

    status_code = 404
    code = "THREAD_NOT_FOUND"
    message = "심사 기록을 찾을 수 없습니다."


class NotAwaitingApproval(AppError):
    status_code = 409
    code = "NOT_AWAITING_APPROVAL"
    message = "지금은 승인할 수 있는 단계가 아닙니다."
