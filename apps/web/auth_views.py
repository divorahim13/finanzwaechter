"""Safe internal staff login and CSRF-protected POST logout views."""

from __future__ import annotations

from django.contrib.auth import authenticate, login, logout
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.web.i18n import TRANSLATIONS, resolve_lang


def staff_login_view(request: HttpRequest) -> HttpResponse:
    """Authenticate internal staff users with safe internal redirect validation."""
    lang = resolve_lang(request.GET.get("lang") or request.POST.get("lang"))
    t = TRANSLATIONS[lang]
    raw_next = request.POST.get("next") or request.GET.get("next") or "/abgleich/"
    safe_next = (
        raw_next
        if url_has_allowed_host_and_scheme(
            url=raw_next,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
        else "/abgleich/"
    )

    error_message = ""
    username_value = ""
    status_code = 200

    if request.method == "POST":
        username_value = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""
        user = authenticate(request, username=username_value, password=password)
        if user is not None and user.is_active:
            login(request, user)
            return redirect(safe_next)
        error_message = t["login_error"]
        status_code = 401

    session_expired_notice = ""
    raw_get_next = request.GET.get("next") or ""
    if request.method == "GET" and raw_get_next.startswith(("/abgleich", "/importe", "/workspace")):
        session_expired_notice = t["session_expired_msg"]

    return render(
        request,
        "web/login.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "login",
            "is_demo_mode": True,
            "is_authenticated_staff": False,
            "next_url": safe_next,
            "username_value": username_value,
            "error_message": error_message,
            "session_expired_notice": session_expired_notice,
            "lang_de_url": f"/login/?lang=de&next={safe_next}",
            "lang_en_url": f"/login/?lang=en&next={safe_next}",
        },
        status=status_code,
    )


@require_POST
def staff_logout_view(request: HttpRequest) -> HttpResponse:
    """Terminate staff session via CSRF-protected POST and redirect to demo landing."""
    lang = resolve_lang(request.POST.get("lang"))
    logout(request)
    suffix = "&lang=en" if lang == "en" else ""
    return redirect(f"/?demo=1{suffix}")
