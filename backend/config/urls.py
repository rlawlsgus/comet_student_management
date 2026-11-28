"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from functools import wraps

from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse
from django.urls import path, include

from students.security import (
    LOGIN_BLOCKED_MESSAGE,
    is_login_blocked,
    register_login_failure,
    reset_login_failures,
)


def _rate_limited_admin_login(login_view):
    """관리자 로그인도 /api/login/ 과 같은 실패 횟수 제한을 적용한다."""

    @wraps(login_view)
    def wrapper(request, extra_context=None):
        if request.method == "POST":
            if is_login_blocked(request):
                return HttpResponse(LOGIN_BLOCKED_MESSAGE, status=429)
            response = login_view(request, extra_context)
            if request.user.is_authenticated:
                reset_login_failures(request)
            else:
                register_login_failure(request)
            return response
        return login_view(request, extra_context)

    return wrapper


admin.site.login = _rate_limited_admin_login(admin.site.login)

urlpatterns = [
    path("api/", include("students.urls")),
]

if settings.ADMIN_ENABLED:
    urlpatterns.insert(0, path(settings.ADMIN_URL, admin.site.urls))
