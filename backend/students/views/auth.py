from django.contrib.auth import login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from ..security import (
    LOGIN_BLOCKED_MESSAGE,
    is_login_blocked,
    register_login_failure,
    reset_login_failures,
)
from ..serializers import LoginSerializer, UserSerializer


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    """로그인 전에 호출해서 csrftoken 쿠키를 받는다."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"detail": "ok"})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    # 로그인 전이라 세션 인증을 거치지 않음 → CSRF 는 아래에서 직접 검사
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        # 로그인 CSRF 방지: 다른 사이트가 피해자 브라우저를 공격자 계정으로 로그인시키지 못하게.
        SessionAuthentication().enforce_csrf(request)

        if is_login_blocked(request):
            return Response(
                {"detail": LOGIN_BLOCKED_MESSAGE},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        serializer = LoginSerializer(data=request.data, context={"request": request})
        if serializer.is_valid():
            user = serializer.validated_data["user"]
            login(request, user)
            reset_login_failures(request)
            return Response({"message": "로그인 성공", "user": UserSerializer(user).data})

        register_login_failure(request)

        errors = serializer.errors
        if "non_field_errors" in errors:
            error_message = errors["non_field_errors"][0]
        elif "username" in errors:
            error_message = errors["username"][0]
        elif "password" in errors:
            error_message = errors["password"][0]
        else:
            error_message = "로그인에 실패했습니다."

        return Response({"detail": error_message}, status=status.HTTP_400_BAD_REQUEST)


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"message": "로그아웃 성공"})
