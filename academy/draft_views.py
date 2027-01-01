"""Mavzu testlarini saqlash va davom ettirish (istalgan qurilmadan).

Faqat "Mavzu bo'yicha test" bo'limi uchun ishlaydi (Milliy, Attestatsiya, SAT).
To'liq imtihonlarda (mock) saqlanmaydi.
"""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .models import Course, QuizDraft

MAX_ANSWERS = 500
MAX_STATE = 60000  # SAT holati uchun belgilar chegarasi


def _int(v, default=0):
    try:
        return max(0, int(float(v)))
    except (TypeError, ValueError):
        return default


@login_required
@require_http_methods(["GET", "POST"])
def quiz_draft(request, slug):
    course = get_object_or_404(Course, slug=slug)
    if course.section != "mavzu":
        return JsonResponse({})

    if request.method == "GET":
        d = QuizDraft.objects.filter(student=request.user, course=course).first()
        if not d:
            return JsonResponse({})
        return JsonResponse({"answers": d.answers, "cur": d.current, "sec": d.seconds})

    if request.POST.get("reset"):
        QuizDraft.objects.filter(student=request.user, course=course).delete()
        return JsonResponse({"ok": True})

    state = request.POST.get("state")
    if state:
        # SAT: butun holat (modul, javoblar, belgilar, qolgan vaqt) saqlanadi
        if len(state) > MAX_STATE:
            return JsonResponse({"ok": False}, status=400)
        try:
            answers = {"state": json.loads(state)}
        except ValueError:
            return JsonResponse({"ok": False}, status=400)
    else:
        try:
            raw = json.loads(request.POST.get("answers") or "{}")
        except ValueError:
            raw = {}
        answers = {}
        if isinstance(raw, dict):
            for k, v in list(raw.items())[:MAX_ANSWERS]:
                if str(k).isdigit() and v not in (None, ""):
                    answers[str(k)] = str(v)[:200]
    QuizDraft.objects.update_or_create(
        student=request.user, course=course,
        defaults={"answers": answers, "current": _int(request.POST.get("cur")),
                  "seconds": _int(request.POST.get("sec"))},
    )
    return JsonResponse({"ok": True})
