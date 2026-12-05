"""Xatolarim: o'quvchi test ishlagandan keyin xato va tashlab ketgan savollarini qayta yechadi."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import Course, Question, QuizAttempt


def _is_right(q, sel):
    """Javob to'g'rimi (savol variantli yoki yoziladigan bo'lishidan qat'i nazar)."""
    sel = (sel or "").strip()
    if not sel:
        return False
    if q.is_open:
        return q.check_open_answer(sel)
    ok = next((c for c in q.choices.all() if c.is_correct), None)
    return bool(ok and str(ok.id) == sel)


def _correct_text(q):
    if q.is_open:
        return (q.answer_text or "").split("|")[0].strip()
    choices = sorted(q.choices.all(), key=lambda c: c.id)
    for j, c in enumerate(choices[:6]):
        if c.is_correct:
            return "ABCDEF"[j]
    return ""


@login_required
def test_mistakes(request, slug):
    course = get_object_or_404(Course, slug=slug)
    attempt = QuizAttempt.objects.filter(student=request.user, course=course).order_by("-created_at").first()
    if attempt is None:
        return redirect("course_detail", slug=slug)

    given = attempt.answers or {}
    rows = []
    questions = list(course.questions.prefetch_related("choices"))
    for n, q in enumerate(questions, start=1):
        sel = (given.get(str(q.id)) or "").strip()
        if _is_right(q, sel):
            continue
        passage, stem = "", q.text
        if "||" in q.text:
            passage, stem = [x.strip() for x in q.text.split("||", 1)]
        choices = sorted(q.choices.all(), key=lambda c: c.id)
        rows.append({
            "n": n, "id": q.id, "passage": passage, "stem": stem, "img": q.has_image,
            "open": q.is_open, "skipped": not sel,
            "choices": [{"id": c.id, "letter": "ABCDEF"[j], "text": c.text} for j, c in enumerate(choices[:6])],
        })

    back = reverse("direction_section", args=[course.category, course.section]) \
        if course.category in ("milliy", "attestatsiya", "sat") else reverse("home")
    return render(request, "academy/mistakes.html", {
        "course": course, "attempt": attempt, "rows": rows, "total": len(questions),
        "n_bad": sum(1 for r in rows if not r["skipped"]),
        "n_skip": sum(1 for r in rows if r["skipped"]),
        "back": back,
    })


@login_required
@require_POST
def check_mistake(request, pk):
    """Qayta yechilgan savolni tekshiradi (faqat shu testni ishlagan o'quvchi uchun)."""
    q = get_object_or_404(Question.objects.prefetch_related("choices"), pk=pk)
    if not request.user.is_staff and not QuizAttempt.objects.filter(student=request.user, course_id=q.course_id).exists():
        return JsonResponse({"error": "Ruxsat yo'q"}, status=403)
    ok = _is_right(q, request.POST.get("answer", ""))
    show = ok or request.POST.get("reveal") == "1"  # "Javobni ko'rish" bosilganda ham ochiladi
    return JsonResponse({
        "ok": ok,
        "correct": _correct_text(q) if show else "",
        "explanation": (q.explanation or "").strip() if show else "",
        "explanation_img": reverse("explanation_image", args=[q.id]) if (show and q.has_explanation_image) else "",
    })
