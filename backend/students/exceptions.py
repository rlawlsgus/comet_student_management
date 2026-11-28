"""
DRF 공통 예외 처리.

- Django 모델의 ValidationError 를 500 이 아니라 400 으로 돌려준다.
- 처리되지 않은 예외는 서버 로그에만 자세히 남기고, 응답에는 내부 정보를 넣지 않는다.
  (DEBUG=True 인 로컬 개발에서는 Django 기본 에러 화면을 그대로 보여준다.)
"""

import logging

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("students")

GENERIC_ERROR_MESSAGE = "서버 오류가 발생했습니다. 잠시 후 다시 시도해주세요."


def _django_validation_detail(exc: DjangoValidationError):
    if hasattr(exc, "message_dict"):
        return exc.message_dict
    return {"detail": exc.messages[0] if len(exc.messages) == 1 else exc.messages}


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        return response

    if isinstance(exc, DjangoValidationError):
        return Response(_django_validation_detail(exc), status=status.HTTP_400_BAD_REQUEST)

    view = context.get("view")
    logger.exception("Unhandled API error in %s", view.__class__.__name__ if view else "?")
    if settings.DEBUG:
        return None  # 개발 중에는 traceback 화면
    return Response(
        {"detail": GENERIC_ERROR_MESSAGE}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
    )
