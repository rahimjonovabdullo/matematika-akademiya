from django.db.models import Count
from django.http import Http404
from django.shortcuts import render

from .models import Course, QuizAttempt

# Har bir yo'nalish va uning ichidagi 3 ta bo'lim
YONALISHLAR = {
    "milliy": {
        "name": "Milliy Sertifikat", "cls": "ms", "tag": "MILLIY",
        "sub": "A+ darajaga olib boradigan tizimli tayyorgarlik.",
        "names": {"darslar": "Mavzular bo'yicha video darslar", "mavzu": "Mavzu bo'yicha testlar",
                  "mock": "To'liq imtihon variantlari"},
    },
    "attestatsiya": {
        "name": "Attestatsiya", "cls": "at", "tag": "USTOZLAR",
        "sub": "O'qituvchilar toifasini oshirish uchun tayyorgarlik.",
        "names": {"darslar": "Mavzular bo'yicha video darslar", "mavzu": "Mavzu bo'yicha testlar",
                  "mock": "Spetsifikatsiya test"},
    },
    "sat": {
        "name": "SAT", "cls": "st", "tag": "BLUEBOOK",
        "sub": "Haqiqiy imtihon muhitida mashq qiling.",
        "names": {"darslar": "Mavzular bo'yicha video darslar", "mavzu": "Mavzu bo'yicha testlar",
                  "mock": "Full Mock Exam"},
    },
}

QISMLAR = [
    ("darslar", "Mavzularni video orqali o'rganing.", "video"),
    ("mavzu", "Har bir mavzuni alohida mashq qiling.", "list"),
    ("mock", "To'liq imtihonni vaqt bilan ishlang.", "clock"),
]


def _items(bolim, qism):
    base = Course.objects.filter(is_published=True, category=bolim)
    if qism == "darslar":
        return base.filter(kind="kurs").annotate(lessons_count=Count("lessons", distinct=True))
    return base.filter(kind="test", parent__isnull=True, section=qism).annotate(
        questions_count=Count("questions", distinct=True))


def direction(request, bolim, qism=""):
    y = YONALISHLAR.get(bolim)
    if not y:
        raise Http404("Bunday yo'nalish yo'q")

    if not qism:
        cards = []
        for code, desc, icon in QISMLAR:
            cards.append({"code": code, "name": y["names"][code], "desc": desc, "icon": icon,
                          "count": _items(bolim, code).count()})
        return render(request, "academy/direction.html", {
            "bolim": bolim, "y": y, "cards": cards, "qism": "",
        })

    if qism not in y["names"]:
        raise Http404("Bunday bo'lim yo'q")
    items = list(_items(bolim, qism))
    if qism != "darslar":
        rows = QuizAttempt.objects.filter(
            course__in=items, student__is_staff=False, student__is_superuser=False
        ).values_list("course_id").annotate(
            n=Count("student", distinct=True))
        part = {cid: n for cid, n in rows}
        done = set()
        if request.user.is_authenticated:
            done = set(QuizAttempt.objects.filter(student=request.user, course__in=items)
                       .values_list("course_id", flat=True))
        for c in items:
            c.participants = part.get(c.id, 0)
            c.done = c.id in done  # o'quvchi bu testni ishlaganmi ("Xatolarim" tugmasi uchun)
    tabs = [{"code": code, "name": y["names"][code]} for code, _d, _i in QISMLAR]
    return render(request, "academy/direction.html", {
        "bolim": bolim, "y": y, "qism": qism, "qism_name": y["names"][qism],
        "items": items, "tabs": tabs,
    })
