from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .backup_views import superuser_only
from .models import Enrollment

LIMIT = 500
ONLINE_MIN = 5  # shuncha daqiqa ichida faol bo'lsa "onlayn" hisoblanadi


def _ago(dt, now):
    if not dt:
        return "hech qachon"
    s = int((now - dt).total_seconds())
    if s < 60:
        return "hozirgina"
    if s < 3600:
        return "%d daqiqa oldin" % (s // 60)
    if s < 86400:
        return "%d soat oldin" % (s // 3600)
    if s < 86400 * 30:
        return "%d kun oldin" % (s // 86400)
    return timezone.localtime(dt).strftime("%d.%m.%Y")


@superuser_only
def manage_students(request):
    """Barcha ro'yxatdan o'tgan o'quvchilar va kim onlayn (faqat bosh admin uchun)."""
    q = request.GET.get("q", "").strip()
    only_online = request.GET.get("onlayn") == "1"
    tg = request.GET.get("tg", "")
    if tg not in ("1", "0"):
        tg = ""
    now = timezone.now()
    edge = now - timedelta(minutes=ONLINE_MIN)

    base = User.objects.filter(is_staff=False, is_superuser=False)
    online_count = base.filter(last_login__gte=edge).count()
    tg_yes = base.filter(telegram__isnull=False).count()
    tg_no = base.filter(telegram__isnull=True).count()
    users = base

    # Telefon raqamlari (kursga yozilish so'rovlaridan)
    phones = {}
    for sid, phone in (
        Enrollment.objects.exclude(phone="").order_by("created_at").values_list("student_id", "phone")
    ):
        phones[sid] = phone

    if q:
        by_phone = [sid for sid, p in phones.items() if q.replace(" ", "") in (p or "").replace(" ", "")]
        by_tg = Q(telegram__telegram_id=int(q)) if q.isdigit() and len(q) <= 18 else Q(pk__in=[])
        users = users.filter(
            by_tg |
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(id__in=by_phone)
        )
    if only_online:
        users = users.filter(last_login__gte=edge)
    if tg == "1":
        users = users.filter(telegram__isnull=False)
    elif tg == "0":
        users = users.filter(telegram__isnull=True)

    users = users.select_related("telegram").annotate(n_tests=Count("attempts", distinct=True)).order_by("-last_login", "-date_joined")
    found = users.count()

    rows = []
    for u in users[:LIMIT]:
        acc = getattr(u, "telegram", None)
        rows.append({
            "tg": bool(acc),
            "tg_user": (acc.tg_username or "") if acc else "",
            "tg_id": acc.telegram_id if acc else "",
            "id": u.id,
            "name": ("%s %s" % (u.first_name, u.last_name)).strip() or "—",
            "username": u.username,
            "email": u.email,
            "phone": phones.get(u.id, ""),
            "joined": u.date_joined,
            "online": bool(u.last_login and u.last_login >= edge),
            "ago": _ago(u.last_login, now),
            "tests": u.n_tests,
        })

    return render(request, "academy/manage/students.html", {
        "rows": rows, "found": found, "limit": LIMIT, "q": q,
        "only_online": only_online, "online_count": online_count, "online_min": ONLINE_MIN,
        "tg": tg, "tg_yes": tg_yes, "tg_no": tg_no,
    })


@superuser_only
@require_POST
def manage_student_password(request, pk):
    """O'quvchiga yangi parol o'rnatish (eski parol hech qachon ko'rinmaydi)."""
    user = get_object_or_404(User, pk=pk, is_staff=False, is_superuser=False)
    new = (request.POST.get("password") or "").strip()
    back = reverse("manage_students")
    q = request.POST.get("q", "").strip()
    if q:
        back += "?q=" + q
    if len(new) < 4:
        messages.error(request, "Yangi parol kamida 4 ta belgidan iborat bo'lsin.")
        return redirect(back)
    user.set_password(new)
    user.save(update_fields=["password"])
    messages.success(request, f"«{user.username}» uchun yangi parol o'rnatildi: {new}")
    return redirect(back)
