import json
import math

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Max, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import EnrollRequestForm, RegisterForm
from .sat import _review_rows, _sat_modules, _sat_scores, _sat_stats, sat_percentile
from .models import Choice, Course, Enrollment, Group, PaymentSettings, QuizAttempt


def _open_free_access(user, course):
    """Bepul kurs/test: kirish darrov ochiladi (to'lov va so'rov kerak emas)."""
    enrollment, _ = Enrollment.objects.get_or_create(
        student=user, course=course, defaults={"is_active": True}
    )
    if not enrollment.is_active:
        enrollment.is_active = True
        enrollment.save(update_fields=["is_active"])
    return enrollment


def home(request):
    # Bosh sahifada faqat darsi bor kurslar chiqadi. Darssiz (faqat test) kurslar
    # "Testlar" bo'limida ko'rinadi.
    courses = (
        Course.objects.filter(is_published=True)
        .annotate(lesson_total=Count("lessons"))
        .filter(lesson_total__gt=0)
    )
    bolim = request.GET.get("bolim", "")
    if bolim in ("milliy", "attestatsiya", "sat"):
        courses = courses.filter(category=bolim)
    else:
        bolim = ""
    ctx = {"courses": courses, "bolim": bolim}
    if request.user.is_authenticated:
        ctx.update(_home_dashboard(request.user))
    return render(request, "academy/home.html", ctx)


def _home_dashboard(user):
    """Telefondagi bosh sahifa uchun: oxirgi test, yo'nalishlar bo'yicha holat va so'nggi natijalar."""
    attempts = list(
        QuizAttempt.objects.filter(student=user).select_related("course").order_by("-created_at")[:200]
    )
    last = attempts[0] if attempts else None
    names = {"milliy": "Milliy Sertifikat", "attestatsiya": "Attestatsiya", "sat": "SAT"}
    totals = dict(
        Course.objects.filter(is_published=True, kind="test", parent__isnull=True)
        .values_list("category").annotate(n=Count("id"))
    )
    dirs = []
    for code in ("milliy", "attestatsiya", "sat"):
        mine = [a for a in attempts if a.course.category == code]
        done = len({a.course_id for a in mine})
        avg = round(sum(a.percent for a in mine) / len(mine)) if mine else 0
        total = totals.get(code, 0)
        dirs.append({
            "code": code, "name": names[code], "done": done, "total": total, "avg": avg,
            "bar": min(100, round(done * 100 / total)) if total else 0,
        })
    return {
        "last": last,
        "last_off": round(150.8 * (1 - (last.percent if last else 0) / 100.0), 1),
        "dirs": dirs,
        "recent": attempts[1:4],
        "n_tests": len({a.course_id for a in attempts}),
    }


def register(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Xush kelibsiz! Ro'yxatdan muvaffaqiyatli o'tdingiz.")
            return redirect("dashboard")
    else:
        form = RegisterForm()
    return render(request, "registration/register.html", {"form": form})


@login_required
def dashboard(request):
    enrollments = Enrollment.objects.filter(student=request.user).select_related("course")
    attempts = QuizAttempt.objects.filter(student=request.user).select_related("course")[:10]
    return render(
        request,
        "academy/dashboard.html",
        {"enrollments": enrollments, "attempts": attempts},
    )


def course_detail(request, slug):
    course = get_object_or_404(Course, slug=slug, is_published=True)
    is_free = course.price == 0
    enrollment = None
    if request.user.is_authenticated:
        if is_free:
            enrollment = _open_free_access(request.user, course)
        else:
            enrollment = Enrollment.objects.filter(student=request.user, course=course).first()
    has_access = bool(enrollment and enrollment.is_active)

    form = None
    if request.user.is_authenticated and enrollment is None:
        if request.method == "POST":
            form = EnrollRequestForm(request.POST)
            if form.is_valid():
                Enrollment.objects.create(
                    student=request.user,
                    course=course,
                    phone=form.cleaned_data["phone"],
                    note=form.cleaned_data["note"],
                )
                messages.success(
                    request,
                    "So'rovingiz qabul qilindi. To'lov chekini Telegramdan yuborganingizdan so'ng, "
                    "to'lov tasdiqlanib kirish ochiladi.",
                )
                return redirect("course_detail", slug=slug)
        else:
            form = EnrollRequestForm()

    pay = None
    if not is_free and not has_access:
        try:
            pay = PaymentSettings.load()
        except Exception:
            pay = None

    lessons = course.lessons.all()
    if not has_access:
        lessons = lessons.filter(is_free_preview=True)

    banks = (
        course.banks.filter(is_published=True)
        .annotate(questions_count=Count("questions", distinct=True))
        .order_by("id")
    )
    has_questions = course.questions.exists()

    # Test sahifasi uchun: savollar soni, ishtirokchilar va o'quvchining oldingi urinishlari
    q_count = course.questions.count() if course.kind == "test" else 0
    participants = (
        QuizAttempt.objects.filter(course=course, student__is_staff=False, student__is_superuser=False)
        .values("student").distinct().count()
        if course.kind == "test" else 0
    )
    my_attempts = []
    best = None
    if course.kind == "test" and request.user.is_authenticated:
        mine = QuizAttempt.objects.filter(student=request.user, course=course)
        my_attempts = list(mine.order_by("-created_at")[:5])
        # Eng yaxshi natija BARCHA urinishlar ichidan olinadi (faqat oxirgi 5 tadan emas)
        best = max((round(sc * 100 / t) for sc, t in mine.values_list("score", "total") if t), default=None)

    return render(
        request,
        "academy/course_detail.html",
        {
            "course": course,
            "lessons": lessons,
            "has_access": has_access,
            "enrollment": enrollment,
            "form": form,
            "is_free": is_free,
            "pay": pay,
            "banks": banks,
            "has_questions": has_questions,
            "q_count": q_count,
            "participants": participants,
            "my_attempts": my_attempts,
            "best": best,
        },
    )


@login_required
def take_quiz(request, slug):
    course = get_object_or_404(Course, slug=slug, is_published=True)
    # Savollar bazasi kursning ichida bo'lsa, kirish huquqi kurs bo'yicha tekshiriladi.
    back = course.parent if course.parent_id else course
    if back.price == 0:
        _open_free_access(request.user, back)
    enrollment = Enrollment.objects.filter(student=request.user, course=back, is_active=True).first()
    if not enrollment:
        messages.error(request, "Bu kurs testiga kirish uchun avval kursga yozilib, to'lovni tasdiqlating.")
        return redirect("course_detail", slug=back.slug)

    questions = list(course.questions.prefetch_related("choices"))

    if request.method == "POST":
        score = 0
        answers = {}
        for q in questions:
            selected = request.POST.get(f"q{q.id}")
            if selected:
                answers[str(q.id)] = selected.strip()[:200]
            if q.is_open:
                if selected and q.check_open_answer(selected):
                    score += 1
                continue
            correct_choice = next((c for c in q.choices.all() if c.is_correct), None)
            if selected and correct_choice and str(correct_choice.id) == selected:
                score += 1
        attempt = QuizAttempt.objects.create(
            student=request.user, course=course, score=score, total=len(questions), answers=answers
        )
        if course.category == "sat":
            request.session["sat_%d" % attempt.id] = _sat_stats(questions, request.POST)
            return redirect(reverse("quiz_result", args=[attempt.id]) + "?done=1")
        return redirect("quiz_result", attempt_id=attempt.id)

    if not questions:
        messages.info(request, "Bu kurs uchun hali savollar qo'shilmagan.")
        return redirect("course_detail", slug=back.slug)

    if course.category == "sat" and course.section == "mavzu":
        # SAT mavzu testi: Attestatsiya ko'rinishida, kalkulyator o'rnida Desmos
        questions = list(course.questions.prefetch_related(
            Prefetch("choices", queryset=Choice.objects.order_by("id"))))
        prep = {it["id"]: it for m in _sat_modules(questions) for it in m["qs"]}
        for q in questions:
            it = prep.get(q.id) or {}
            q.passage, q.stem = it.get("passage", ""), it.get("stem", q.text)
        return render(request, "academy/take_quiz.html", {"course": course, "questions": questions, "desmos": True})

    if course.category == "sat":
        modules = _sat_modules(questions)
        meta = [{"minutes": m["minutes"], "ids": [q["id"] for q in m["qs"]], "sec": m["sec"]} for m in modules]
        meta_json = json.dumps(
            {"key": "sat_%d_%d" % (course.id, request.user.id), "mods": meta}
        ).replace("<", "\\u003c")
        who = (request.user.get_full_name() or request.user.username).strip()
        return render(request, "academy/take_sat.html", {
            "course": course, "modules": modules, "meta_json": meta_json,
            "who": who, "total_q": len(questions),
        })

    return render(request, "academy/take_quiz.html", {"course": course, "questions": questions})


@login_required
def quiz_result(request, attempt_id):
    # Admin (xodim) har qanday o'quvchining natijasini ko'ra oladi, o'quvchi esa faqat o'zinikini.
    if request.user.is_staff:
        attempt = get_object_or_404(QuizAttempt.objects.select_related("student", "course"), id=attempt_id)
    else:
        attempt = get_object_or_404(QuizAttempt, id=attempt_id, student=request.user)
    other = attempt.student if attempt.student_id != request.user.id else None
    if request.GET.get("review") == "1" and attempt.answers:
        rows = _review_rows(attempt)
        return render(request, "academy/quiz_review.html", {
            "attempt": attempt, "rows": rows, "other": other,
            "n_ok": sum(1 for r in rows if r["status"] == "ok"),
            "n_bad": sum(1 for r in rows if r["status"] == "bad"),
            "n_skip": sum(1 for r in rows if r["status"] == "skip"),
        })
    if attempt.course.category == "sat":
        payload = request.session.get("sat_%d" % attempt.id)
        ctx = {
            "attempt": attempt, "done": request.GET.get("done") == "1",
            "better": sat_percentile(attempt), "code": "SAT-%d" % attempt.course_id,
            "can_review": bool(attempt.answers), "other": other,
        }
        ctx.update(_sat_scores(attempt, payload))
        return render(request, "academy/sat_result.html", ctx)
    return render(request, "academy/quiz_result.html", {"attempt": attempt, "other": other})


def tests_list(request):
    # Faqat "Testlar" bo'limida yaratilganlar chiqadi; kurslar bu yerda ko'rinmaydi.
    # Mavzu bo'yicha testlar bu yerda chiqmaydi (ular yo'nalish ichidagi alohida bo'limda)
    courses = Course.objects.filter(is_published=True, kind="test", parent__isnull=True).exclude(section="mavzu")
    bolim = request.GET.get("bolim", "")
    if bolim in ("milliy", "attestatsiya", "sat"):
        courses = courses.filter(category=bolim)
    else:
        bolim = ""
    courses = list(courses.annotate(questions_count=Count("questions", distinct=True)))

    # Ishtirokchi = testni kamida bir marta yechgan o'quvchilar soni
    part_rows = (
        QuizAttempt.objects.filter(student__is_staff=False, student__is_superuser=False)
        .values_list("course_id").annotate(n=Count("student", distinct=True))
    )
    participants = {course_id: n for course_id, n in part_rows}
    for c in courses:
        c.participants = participants.get(c.id, 0)

    return render(request, "academy/tests_list.html", {"courses": courses, "bolim": bolim})


@login_required
def results_list(request):
    attempts = QuizAttempt.objects.filter(student=request.user).select_related("course")
    return render(request, "academy/results_list.html", {"attempts": attempts})


@login_required
def my_groups(request):
    groups = request.user.study_groups.select_related("course")
    return render(request, "academy/groups.html", {"groups": groups})


def _level(pct):
    if pct >= 85:
        return "A'lo", "#2fa84f"
    if pct >= 70:
        return "Yaxshi", "#8cc63f"
    if pct >= 50:
        return "O'rta", "#f2a93b"
    if pct >= 30:
        return "Boshlang'ich", "#ee6b3b"
    return "Past", "#e5393f"


def _build_leaderboard(attempts, me_id):
    """attempts: har bir urinish uchun dict. Natija: tartiblangan o'quvchilar ro'yxati."""
    people = {}
    for a in attempts:
        total = a["total"]
        if not total:
            continue
        pct = a["score"] * 100.0 / total
        sid = a["student_id"]
        p = people.get(sid)
        if p is None:
            full = ("%s %s" % (a["student__first_name"], a["student__last_name"])).strip()
            p = {
                "id": sid,
                "name": full or a["student__username"],
                "attempts": 0,
                "sum": 0.0,
                "best": -1.0,
                "bs": 0,
                "bn": 0,
                "courses": {},
            }
            people[sid] = p
        p["attempts"] += 1
        p["sum"] += pct
        if pct > p["best"]:
            p["best"], p["bs"], p["bn"] = pct, a["score"], total
        c = p["courses"].get(a["course_id"])
        if c is None or pct > c["pct"]:
            p["courses"][a["course_id"]] = {"t": a["course__title"], "pct": pct, "s": a["score"], "n": total}

    ordered = sorted(
        people.values(),
        key=lambda p: (-(p["sum"] / p["attempts"]), -p["best"], p["attempts"], p["id"]),
    )

    rows = []
    for i, p in enumerate(ordered, start=1):
        top = int(p["best"] + 0.5)
        avg_exact = p["sum"] / p["attempts"]
        avg = int(avg_exact + 0.5)
        level, color = _level(avg)
        tests = sorted(p["courses"].values(), key=lambda c: -c["pct"])
        rows.append(
            {
                "rank": i,
                "name": p["name"],
                "initial": p["name"][:1].upper(),
                "best": avg,
                "best_exact": avg_exact,
                "top": top,
                "avg": avg,
                "attempts": p["attempts"],
                "tests": len(tests),
                "bs": p["bs"],
                "bn": p["bn"],
                "level": level,
                "color": color,
                "off": round(276.46 * (1 - avg / 100.0), 2),
                "me": p["id"] == me_id,
                "list": [{"t": c["t"], "p": int(c["pct"] + 0.5), "s": c["s"], "n": c["n"]} for c in tests[:8]],
            }
        )
    return rows


def leaderboard(request):
    # Reyting O'RTACHA o'zlashtirish foizi bo'yicha (best = o'rtacha, top = eng yaxshi urinish). Admin va xodimlar chiqarib tashlangan.
    attempts = QuizAttempt.objects.filter(
        student__is_staff=False, student__is_superuser=False, total__gt=0
    ).values(
        "student_id",
        "student__username",
        "student__first_name",
        "student__last_name",
        "course_id",
        "course__title",
        "score",
        "total",
    )
    me_id = request.user.id if request.user.is_authenticated else None
    rows = _build_leaderboard(attempts, me_id)

    me = next((r for r in rows if r["me"]), None)
    me_gap = 0
    me_prev_rank = 0
    if me and me["rank"] > 1:
        prev = rows[me["rank"] - 2]
        diff = prev["best_exact"] - me["best_exact"]
        me_gap = int(math.ceil(diff - 1e-9)) if diff > 1e-9 else 0
        me_prev_rank = prev["rank"]

    shown = rows[:103]
    lb_data = {
        str(r["rank"]): {
            "rank": r["rank"],
            "name": r["name"],
            "best": r["best"],
            "top": r["top"],
            "avg": r["avg"],
            "attempts": r["attempts"],
            "tests": r["tests"],
            "bs": r["bs"],
            "bn": r["bn"],
            "level": r["level"],
            "color": r["color"],
            "list": r["list"],
        }
        for r in shown
    }

    return render(
        request,
        "academy/leaderboard.html",
        {
            "podium": shown[:3],
            "rest": shown[3:],
            "me": me,
            "me_gap": me_gap,
            "me_prev_rank": me_prev_rank,
            "total_students": len(rows),
            "top_pct": rows[0]["best"] if rows else 0,
            "total_attempts": sum(r["attempts"] for r in rows),
            "lb_data": lb_data,
        },
    )


def help_page(request):
    return render(request, "academy/help.html")


@login_required
def payment_page(request):
    enrollments = Enrollment.objects.filter(student=request.user).select_related("course")
    return render(request, "academy/payment.html", {"enrollments": enrollments})
