from rest_framework import permissions, status, viewsets
from rest_framework.response import Response

from .. import access
from ..models import Subject
from ..serializers import SubjectSerializer


class SubjectViewSet(viewsets.ModelViewSet):
    """과목: 조회는 로그인한 모두, 생성/수정/삭제는 관리자만."""

    queryset = Subject.objects.all().order_by("id")
    serializer_class = SubjectSerializer
    permission_classes = [permissions.IsAuthenticated]

    def _deny_unless_admin(self, request, verb):
        if not access.is_admin(request.user):
            return Response(
                {"detail": f"관리자만 과목을 {verb}할 수 있습니다."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def create(self, request, *args, **kwargs):
        return self._deny_unless_admin(request, "생성") or super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        return self._deny_unless_admin(request, "수정") or super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        return self._deny_unless_admin(request, "수정") or super().partial_update(
            request, *args, **kwargs
        )

    def destroy(self, request, *args, **kwargs):
        denied = self._deny_unless_admin(request, "삭제")
        if denied:
            return denied

        instance = self.get_object()
        if instance.class_set.exists():
            return Response(
                {
                    "detail": "해당 과목으로 등록된 반이 존재하여 삭제할 수 없습니다. 반을 먼저 삭제하거나 변경해주세요."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return super().destroy(request, *args, **kwargs)
