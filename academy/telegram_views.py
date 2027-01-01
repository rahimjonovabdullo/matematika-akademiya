"""Telegram orqali kirish va ro'yxatdan o'tish (@MathschoolUzBot).

Bot tokeni Railway'da TG_LOGIN_BOT_TOKEN o'zgaruvchisida turadi, kodda yo'q.
"""
import hashlib
import hmac
import os
import re
import time
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import Enrollment, QuizAttempt, TelegramAccount

BOT_USERNAME = "MathschoolUzBot"
SITE = "https://mathschool.uz"
MAX_AGE = 24 * 60 * 60  # Telegram ma'lumoti 1 kundan eski bo'lsa qabul qilinmaydi
TG_FIELDS = ("id", "first_name", "last_name", "username", "photo_url", "auth_date")

# --- Ism tekshiruvi ---------------------------------------------------------
NAME_WORD = re.compile(r"[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳ]+(['-][A-Za-zА-Яа-яЁёЎўҚқҒғҲҳ]+)*'?")
BAD_NAMES = {
    "test", "admin", "user", "qwerty", "asdf", "asd", "qwe", "xxx", "yoq", "yo'q", "none", "null",
    "ism", "familiya", "name", "ok", "hello", "salom", "abc", "aaa", "bot", "anonim", "noname",
}


def check_full_name(raw):
    """(to'g'rilangan_ism, xato) qaytaradi. Xato bo'lmasa xato = None."""
    name = " ".join((raw or "").split())
    for a in "ʻʼ‘’`´":
        name = name.replace(a, "'")
    words = name.split(" ") if name else []
    if len(words) < 2:
        return None, "Ism va familiyangizni to'liq yozing. Masalan: Ali Valiyev"
    if len(words) > 4:
        return None, "Faqat ism va familiyangizni yozing."
    for w in words:
        if not NAME_WORD.fullmatch(w):
            return None, "Ism va familiyada faqat harflar bo'lsin (raqam, belgi va smayliklarsiz)."
        if len(w.replace("'", "").replace("-", "")) < 2:
            return None, "Ism va familiya kamida 2 ta harfdan iborat bo'lsin."
        if re.search(r"(.)\1\1", w.lower()) or w.lower() in BAD_NAMES:
            return None, "Haqiqiy ism va familiyangizni yozing."
    fixed = " ".join("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")) for w in words)
    return fixed, None


def _set_name(user, full):
    first, _, last = full.partition(" ")
    user.first_name = first[:150]
    user.last_name = last[:150]


# --- Telegram ma'lumotini tekshirish -----------------------------------------
def _token():
    return os.environ.get("TG_LOGIN_BOT_TOKEN", "").strip()


def _bot_id():
    t = _token()
    return t.split(":", 1)[0] if ":" in t else ""


def _verify(params):
    """Telegram yuborgan ma'lumot haqiqiymi — bot tokeni bilan tekshiradi."""
    token = _token()
    got_hash = params.get("hash", "")
    data = {k: params[k] for k in TG_FIELDS if params.get(k) not in (None, "")}
    if not token or not got_hash or "id" not in data or "auth_date" not in data:
        return None
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hashlib.sha256(token.encode()).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got_hash):
        return None
    try:
        if time.time() - int(data["auth_date"]) > MAX_AGE:
            return None
        data["id"] = int(data["id"])
    except (TypeError, ValueError):
        return None
    return data


def telegram_auth_url():
    """Telegram'ning rasmiy kirish sahifasi manzili (to'liq sahifa, popup emas)."""
    q = urlencode({
        "bot_id": _bot_id(),
        "origin": SITE,
        "request_access": "write",
        "return_to": SITE + reverse("telegram_return"),
    })
    return "https://oauth.telegram.org/auth?" + q


def tg_context(request):
    """Shablonlarda {{ TG_AUTH_URL }} ishlatish uchun."""
    return {"TG_AUTH_URL": telegram_auth_url() if _token() else "", "TG_BOT_USERNAME": BOT_USERNAME}


# --- Sahifalar ----------------------------------------------------------------
RETURN_HTML = """<!doctype html><html lang="uz"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Kirilmoqda…</title>
<style>body{font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;
min-height:100vh;margin:0;color:#16281d;background:#f6f7f4}</style></head>
<body><p id="m">Telegram orqali kirilmoqda…</p>
<script>
(function () {
  var m = document.getElementById('m');
  var h = location.hash.match(/tgAuthResult=([^&]+)/);
  if (!h) { m.innerHTML = 'Kirish bekor qilindi. <a href="__LOGIN__">Qaytish</a>'; return; }
  try {
    var b = h[1].replace(/-/g, '+').replace(/_/g, '/');
    while (b.length % 4) b += '=';
    var d = JSON.parse(decodeURIComponent(escape(atob(b))));
    location.replace('__DONE__?' + new URLSearchParams(d).toString());
  } catch (e) {
    m.innerHTML = 'Xatolik yuz berdi. <a href="__LOGIN__">Qaytadan urinib ko\\'ring</a>';
  }
})();
</script></body></html>"""


def telegram_return(request):
    """Telegram shu sahifaga qaytaradi; ma'lumot manzilning # qismida keladi."""
    html = RETURN_HTML.replace("__LOGIN__", reverse("login")).replace("__DONE__", reverse("telegram_done"))
    return HttpResponse(html)


def _is_auto_account(user):
    """Telegram orqali avtomatik ochilgan oddiy o'quvchi hisobimi (login-paroli yo'q)."""
    return (user.username.startswith("tg") and not user.has_usable_password()
            and not user.is_staff and not user.is_superuser)


@transaction.atomic
def _merge_into(src, dst):
    """src hisobidagi natija, kurs va guruhlarni dst hisobiga o'tkazib, src ni o'chiradi."""
    QuizAttempt.objects.filter(student=src).update(student=dst)
    for e in Enrollment.objects.filter(student=src):
        same = Enrollment.objects.filter(student=dst, course=e.course).first()
        if same:
            if e.is_active and not same.is_active:
                same.is_active = True
                same.save(update_fields=["is_active"])
            e.delete()
        else:
            e.student = dst
            e.save(update_fields=["student"])
    for g in src.study_groups.all():
        g.members.add(dst)
    src.delete()


def _telegram_only(request):
    """Telegram ulangan o'quvchi endi faqat Telegram orqali kiradi (login-parol o'chadi).
    Admin (xodim) uchun login-parol ham qoladi."""
    user = request.user
    if user.is_staff or user.is_superuser or not user.has_usable_password():
        return
    if TelegramAccount.objects.filter(user=user).exists():
        user.set_unusable_password()
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)  # hozirgi kirish uzilib qolmasin


def telegram_done(request):
    data = _verify(request.GET)
    if not data:
        messages.error(request, "Telegram orqali kirib bo'lmadi. Qaytadan urinib ko'ring.")
        return redirect("login")

    tid = data["id"]
    acc = TelegramAccount.objects.select_related("user").filter(telegram_id=tid).first()

    # 1) Kirgan foydalanuvchi o'z hisobiga Telegramni ulayapti
    if request.user.is_authenticated:
        mine = TelegramAccount.objects.filter(user=request.user).first()
        if acc and acc.user_id != request.user.id and not mine and _is_auto_account(acc.user):
            # Telegram avval o'zi ochgan hisobga ulangan: uni shu hisobga qo'shib yuboramiz
            _merge_into(acc.user, request.user)
            TelegramAccount.objects.create(user=request.user, telegram_id=tid,
                                           tg_username=data.get("username", "")[:64])
            messages.success(request, "Telegram ulandi! Endi Telegram orqali bir bosishda kirasiz.")
        elif acc and acc.user_id != request.user.id:
            messages.error(request, "Bu Telegram hisobi boshqa foydalanuvchiga ulangan.")
        elif mine and mine.telegram_id != tid:
            messages.error(request, "Hisobingizga boshqa Telegram allaqachon ulangan.")
        elif not mine:
            TelegramAccount.objects.create(user=request.user, telegram_id=tid,
                                           tg_username=data.get("username", "")[:64])
            messages.success(request, "Telegram ulandi! Endi Telegram orqali bir bosishda kirasiz.")
        else:
            messages.info(request, "Telegram allaqachon ulangan.")
        _telegram_only(request)
        return redirect("dashboard")

    # 2) Bu Telegram bilan avval kirgan — shunchaki kiritamiz
    if acc:
        if not acc.user.is_active:
            messages.error(request, "Hisobingiz o'chirilgan. Admin bilan bog'laning.")
            return redirect("login")
        login(request, acc.user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("telegram_name" if not acc.name_ok else "dashboard")

    # 3) Yangi o'quvchi — hisob ochamiz
    full, err = check_full_name(f"{data.get('first_name', '')} {data.get('last_name', '')}")
    try:
        with transaction.atomic():
            user = User(username=f"tg{tid}")
            if full:
                _set_name(user, full)
            user.set_unusable_password()
            user.save()
            TelegramAccount.objects.create(user=user, telegram_id=tid,
                                           tg_username=data.get("username", "")[:64], name_ok=bool(full))
    except IntegrityError:
        messages.error(request, "Hisob ochishda xatolik. Qaytadan urinib ko'ring.")
        return redirect("login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    if not full:
        return redirect("telegram_name")
    messages.success(request, f"Xush kelibsiz, {user.first_name}!")
    return redirect("dashboard")


class NameForm(forms.Form):
    full_name = forms.CharField(
        label="Ism va familiya", max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Masalan: Ali Valiyev", "autocomplete": "name"}),
    )

    def clean_full_name(self):
        full, err = check_full_name(self.cleaned_data["full_name"])
        if err:
            raise forms.ValidationError(err)
        return full


@login_required
def telegram_name(request):
    acc = TelegramAccount.objects.filter(user=request.user).first()
    if not acc or acc.name_ok:
        return redirect("dashboard")
    form = NameForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        _set_name(request.user, form.cleaned_data["full_name"])
        request.user.save(update_fields=["first_name", "last_name"])
        acc.name_ok = True
        acc.save(update_fields=["name_ok"])
        messages.success(request, f"Xush kelibsiz, {request.user.first_name}!")
        return redirect("dashboard")
    return render(request, "academy/telegram_name.html", {"form": form})


class NameRequiredMiddleware:
    """Ismi tekshirilmagan Telegram o'quvchisi avval ism-familiyasini yozadi."""

    ALLOWED = ("/telegram/", "/chiqish/", "/static/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not user.is_staff \
                and not request.path.startswith(self.ALLOWED):
            if TelegramAccount.objects.filter(user_id=user.id, name_ok=False).exists():
                return redirect("telegram_name")
        return self.get_response(request)
