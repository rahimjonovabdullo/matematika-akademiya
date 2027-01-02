"""Shablon uchun: foydalanuvchining shu testda saqlangan (tugallanmagan) javoblari soni."""
from django import template

from ..models import QuizDraft

register = template.Library()


@register.simple_tag(takes_context=True)
def draft_count(context, course):
    """Saqlangan javoblar soni. Saqlangan test bo'lmasa — 0."""
    request = context.get("request")
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or getattr(course, "section", "") != "mavzu":
        return 0
    d = QuizDraft.objects.filter(student=user, course=course).only("answers").first()
    if not d:
        return 0
    a = d.answers or {}
    if "state" in a:
        return len((a.get("state") or {}).get("a") or {}) or 1
    return len(a)
