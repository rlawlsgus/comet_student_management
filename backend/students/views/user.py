from django.db import transaction
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .. import access
from ..models import User
from ..serializers import (
    ProfileUpdateSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
    check_password_strength,
)


def _forbidden(message):
    return Response({"detail": message}, status=status.HTTP_403_FORBIDDEN)


def _subject_ids_from_request(data):
    """요청의 subjects 값을 정수 ID 집합으로 (형식 오류는 serializer 가 처리)."""
    raw = data.get("subjects")
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)):
        raw = [raw]
    ids = set()
    for v in raw:
        if isinstance(v, dict):
            v = v.get("id")
        try:
            ids.add(int(v))
        except (TypeError, ValueError):
            pass
    return ids


class UserViewSet(viewsets.ModelViewSet):
    """
    회원 관리 권한
    - 관리자: 모든 회원 생성/수정/삭제
    - 선생님: 조교 계정만 생성/수정/삭제, 과목은 자기 과목 안에서만 부여/해제
    - 조교: 자기 정보 조회만
    """

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        elif self.action in ["update", "partial_update"]:
            return UserUpdateSerializer
        return UserSerializer

    def get_queryset(self):
        user = self.request.user
        queryset = User.objects.prefetch_related("subjects").order_by("id")
        if access.is_assistant(user):
            return queryset.filter(id=user.id)
        return queryset

    # ------------------------------------------------------------------
    # 선생님이 조교를 다룰 때 과목 변경 범위 검사
    # ------------------------------------------------------------------
    def _check_teacher_subject_change(self, requested_ids, current_ids):
        """선생님은 자기 과목만 추가/해제할 수 있다 (다른 과목은 그대로 둬야 함)."""
        own = access.subject_ids(self.request.user)
        changed = (requested_ids - current_ids) | (current_ids - requested_ids)
        return changed <= own

    def create(self, request, *args, **kwargs):
        actor = request.user
        if not (access.is_admin(actor) or access.is_teacher(actor)):
            return _forbidden("회원을 생성할 권한이 없습니다.")

        if access.is_teacher(actor) and not access.is_admin(actor):
            if request.data.get("role") != User.Role.ASSISTANT:
                return _forbidden("선생님은 조교 계정만 생성할 수 있습니다.")
            requested = _subject_ids_from_request(request.data) or set()
            if not self._check_teacher_subject_change(requested, set()):
                return _forbidden("자신의 과목만 부여할 수 있습니다.")

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def _update(self, request, partial):
        actor = request.user
        instance = self.get_object()

        if not access.can_manage_user(actor, instance):
            if access.is_assistant(actor):
                return _forbidden("조교는 회원을 수정할 수 없습니다.")
            if instance.role == User.Role.ADMIN:
                return _forbidden("관리자만 관리자 역할의 회원을 수정할 수 있습니다.")
            if instance.role == User.Role.ASSISTANT:
                return _forbidden("자신의 과목 조교만 수정할 수 있습니다.")
            return _forbidden("선생님은 조교 계정만 수정할 수 있습니다.")

        new_role = request.data.get("role")
        if not access.is_admin(actor):
            if new_role and new_role != User.Role.ASSISTANT:
                return _forbidden("조교의 역할은 관리자만 변경할 수 있습니다.")
            requested = _subject_ids_from_request(request.data)
            if requested is not None:
                current = set(instance.subjects.values_list("id", flat=True))
                if not self._check_teacher_subject_change(requested, current):
                    return _forbidden("자신의 과목만 부여하거나 해제할 수 있습니다.")

        data = request.data.copy()
        new_password = data.pop("new_password", None) or data.pop("password", None)
        if isinstance(new_password, list):  # QueryDict.pop 은 리스트를 돌려줌
            new_password = new_password[0] if new_password else None
        data.pop("password", None)

        if new_password and not access.can_take_over_user(actor, instance):
            return _forbidden(
                "다른 과목도 맡은 조교의 비밀번호는 관리자만 바꿀 수 있습니다."
            )

        serializer = self.get_serializer(instance, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)
        if new_password:
            check_password_strength(new_password, user=instance)

        # 검증이 모두 끝난 뒤에 비밀번호와 나머지 정보를 한 번에 저장
        with transaction.atomic():
            user = serializer.save()
            if new_password:
                user.set_password(new_password)
                user.save(update_fields=["password"])
        return Response(serializer.data)

    def update(self, request, *args, **kwargs):
        return self._update(request, partial=False)

    def partial_update(self, request, *args, **kwargs):
        return self._update(request, partial=True)

    def destroy(self, request, *args, **kwargs):
        actor = request.user
        if access.is_assistant(actor):
            return _forbidden("조교는 회원을 삭제할 수 없습니다.")

        instance = self.get_object()

        if instance.id == actor.id:
            return Response(
                {"detail": "자신을 삭제할 수 없습니다."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not access.can_take_over_user(actor, instance):
            if instance.role == User.Role.ADMIN:
                return _forbidden("관리자만 관리자 역할의 회원을 삭제할 수 있습니다.")
            if instance.role == User.Role.ASSISTANT:
                return _forbidden("다른 과목도 맡은 조교는 관리자만 삭제할 수 있습니다.")
            return _forbidden("선생님은 조교 계정만 삭제할 수 있습니다.")

        instance.delete()
        return Response(
            {"message": "회원이 성공적으로 삭제되었습니다."},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"])
    def profile(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)

    @action(detail=False, methods=["put", "patch"])
    def update_profile(self, request):
        user = request.user

        if access.is_assistant(user):
            return Response(
                {"error": "조교는 프로필 정보를 수정할 수 없습니다."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not access.is_admin(user):
            # 관리자가 아니면 이름만 바꿀 수 있다 (과목/역할을 스스로 바꾸는 권한 상승 방지).
            # 예전 화면이 현재 값 그대로 role/subjects 를 같이 보내는 건 허용하고, "바꾸려는" 경우만 막는다.
            requested_subjects = _subject_ids_from_request(request.data)
            role_changed = "role" in request.data and request.data.get("role") != user.role
            subjects_changed = requested_subjects is not None and requested_subjects != set(
                user.subjects.values_list("id", flat=True)
            )
            if role_changed or subjects_changed:
                return Response(
                    {"error": "역할과 담당 과목은 관리자만 변경할 수 있습니다."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            serializer = ProfileUpdateSerializer(user, data=request.data, partial=True)
        else:
            serializer = UserUpdateSerializer(user, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(UserSerializer(user).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=["post"])
    def change_password(self, request):
        user = request.user
        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        if not old_password or not new_password or not confirm_password:
            return Response(
                {"error": "모든 필드를 입력해주세요."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not user.check_password(old_password):
            return Response(
                {"error": "현재 비밀번호가 올바르지 않습니다."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_password != confirm_password:
            return Response(
                {"error": "새 비밀번호가 일치하지 않습니다."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            check_password_strength(new_password, user=user)
        except Exception as exc:  # serializers.ValidationError
            messages = getattr(exc, "detail", None) or ["비밀번호 규칙을 확인해주세요."]
            return Response(
                {"error": " ".join(str(m) for m in messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.save()
        # 비밀번호를 바꾼 본인은 로그아웃되지 않게 세션 해시 갱신 (다른 기기 세션은 끊김)
        from django.contrib.auth import update_session_auth_hash

        update_session_auth_hash(request, user)
        return Response({"message": "비밀번호가 변경되었습니다."})
