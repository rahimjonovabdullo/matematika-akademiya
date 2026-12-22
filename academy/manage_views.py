from urllib.parse import parse_qs, urlparse

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .models import Choice, Course, Enrollment, Lesson, Question
from .rescore import rescore_course

staff_only = user_passes_test(lambda u: u.is_active and u.is_staff, login_url="login")


# ---------- Formalar ----------

class CourseForm(forms.ModelForm):
    price = forms.CharField(
        label="Narxi (so'm)",
        required=False,
        widget=forms.TextInput(attrs={
            "inputmode": "numeric",
            "autocomplete": "off",
            "placeholder": "masalan: 200 000",
            "oninput": "this.value=this.value.replace(/\\D/g,'').replace(/\\B(?=(\\d{3})+(?!\\d))/g,' ')",
        }),
        help_text="Bepul bo'lsa 0 yozing. Raqamlar avtomatik ajratiladi: 200 000.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parent"].queryset = Course.objects.filter(kind="kurs")
        self.fields["parent"].empty_label = "— mustaqil test —"
        self.fields["parent"].help_text = "Savollar bazasini qaysi kurs ichida ko'rsatish kerak bo'lsa, shuni tanlang."
        if not self.is_bound:
            self.initial["price"] = f"{int(self.instance.price or 0):,}".replace(",", " ")

    def clean_price(self):
        raw = (self.cleaned_data.get("price") or "")
        for ch in (" ", "\u00a0", ",", "."):
            raw = raw.replace(ch, "")
        if raw == "":
            return 0
        if not raw.isdigit():
            raise forms.ValidationError("Narxni faqat raqam bilan yozing, masalan: 200 000")
        return int(raw)

    class Meta:
        model = Course
        fields = ["title", "category", "section", "parent", "description", "price", "duration_minutes", "is_published"]
        labels = {
            "title": "Nomi",
            "category": "Toifa (qaysi bo'limda ko'rinadi)",
            "section": "Test turi (yo'nalish ichida qaysi bo'limda chiqadi)",
            "parent": "Qaysi kursga tegishli (ixtiyoriy)",
            "description": "Qisqacha tavsif",
            "duration_minutes": "Test davomiyligi (daqiqa)",
            "is_published": "Saytda ko'rinsin",
        }
        help_texts = {
            "duration_minutes": "Masalan 60. Ko'rsatmoqchi bo'lmasangiz 0 qoldiring.",
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    def save(self, commit=True):
        obj = super().save(commit=False)
        if not obj.slug:
            base = slugify(obj.title) or "kurs"
            slug, n = base, 2
            while Course.objects.filter(slug=slug).exclude(pk=obj.pk).exists():
                slug = f"{base}-{n}"
                n += 1
            obj.slug = slug
        if commit:
            obj.save()
        return obj


class LessonForm(forms.ModelForm):
    class Meta:
        model = Lesson
        fields = ["title", "video_url", "content", "order", "is_free_preview"]
        labels = {
            "title": "Dars nomi",
            "video_url": "Video havolasi",
            "content": "Dars matni / izoh",
            "order": "Tartib raqami",
            "is_free_preview": "Bepul ko'rsatilsin (kursga yozilmaganlar ham ko'rsin)",
        }
        help_texts = {
            "video_url": "To'liq havola yozing, masalan: https://youtu.be/abc123. Video bo'lmasa bo'sh qoldiring.",
            "order": "1, 2, 3 ... Kichik raqam birinchi chiqadi.",
        }
        widgets = {
            "video_url": forms.TextInput(),
            "content": forms.Textarea(attrs={"rows": 6}),
        }


LETTERS = ["A", "B", "C", "D"]


class QuestionForm(forms.Form):
    text = forms.CharField(label="Savol matni", widget=forms.Textarea(attrs={"rows": 3}))
    order = forms.IntegerField(label="Tartib raqami", min_value=0, initial=1,
                               help_text="Savol nechanchi bo'lib chiqishi.")
    qtype = forms.ChoiceField(
        label="Savol turi",
        choices=[("choice", "Variantli (A, B, C, D)"), ("open", "Javobi yoziladi (o'quvchi o'zi yozadi)")],
        initial="choice",
    )
    choice1 = forms.CharField(label="A variant", max_length=300, required=False)
    choice2 = forms.CharField(label="B variant", max_length=300, required=False)
    choice3 = forms.CharField(label="C variant", max_length=300, required=False)
    choice4 = forms.CharField(label="D variant", max_length=300, required=False)
    correct = forms.ChoiceField(
        label="To'g'ri javob",
        choices=[("1", "A"), ("2", "B"), ("3", "C"), ("4", "D")],
        required=False,
    )
    open_answer = forms.CharField(
        label="To'g'ri javob (o'quvchi yozadigan)", max_length=200, required=False,
        help_text="Masalan: 15 yoki 3/4 yoki 0.75. Bir nechta to'g'ri yozilish bo'lsa | bilan ajrating: 0.5|1/2. "
                  "Kasr va o'nli yozuv bir xil hisoblanadi.",
    )
    explanation = forms.CharField(
        label="Yechim / izoh (ixtiyoriy)", required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="O'quvchi javoblarni ko'rib chiqayotganda shu yechimni ko'radi. Formulalar uchun $...$ ishlatish mumkin.",
    )

    def clean(self):
        data = super().clean()
        qtype = data.get("qtype") or "choice"
        if qtype == "open":
            ans = (data.get("open_answer") or "").strip()
            if not ans:
                self.add_error("open_answer", "To'g'ri javobni yozing.")
            data["open_answer"] = ans
        else:
            if not data.get("choice1"):
                self.add_error("choice1", "Bu maydonni to'ldiring.")
            if not data.get("choice2"):
                self.add_error("choice2", "Bu maydonni to'ldiring.")
            correct = data.get("correct")
            if not correct:
                self.add_error("correct", "To'g'ri javobni tanlang.")
            elif not data.get(f"choice{correct}"):
                self.add_error("correct", "To'g'ri javob sifatida tanlangan variant bo'sh. Uni to'ldiring.")
        return data


BOLIMLAR = [
    ("milliy", "Milliy Sertifikat"),
    ("attestatsiya", "Attestatsiya"),
    ("sat", "SAT"),
]
BOLIM_KODLARI = [b[0] for b in BOLIMLAR]


def _bolim(request):
    """?bolim=milliy|attestatsiya|sat; noto'g'ri bo'lsa bo'sh."""
    b = request.GET.get("bolim", "")
    return b if b in BOLIM_KODLARI else ""


def _bolim_yoki_oldingi(request):
    """?bolim= bo'lmasa, qaysi tugmadan kelgan bo'lsa (referer) o'shandan oladi."""
    b = _bolim(request)
    if b:
        return b
    ref = request.META.get("HTTP_REFERER", "")
    try:
        b = parse_qs(urlparse(ref).query).get("bolim", [""])[0]
    except Exception:
        b = ""
    return b if b in BOLIM_KODLARI else ""


def _tur(request):
    """?tur=kurs|test; noto'g'ri bo'lsa bo'sh."""
    t = request.GET.get("tur", "")
    return t if t in ("kurs", "test") else ""


def _ctx(section, **extra):
    pending = {}
    for cat, kind, n in (
        Enrollment.objects.filter(is_active=False)
        .values_list("course__category", "course__kind").annotate(n=Count("id"))
    ):
        pending[(cat, kind)] = n
    data = {
        "section": section,
        "pending_count": Enrollment.objects.filter(is_active=False).count(),
        "bolimlar": [
            {
                "code": c,
                "name": n,
                "pending_kurs": pending.get((c, "kurs"), 0),
                "pending_test": pending.get((c, "test"), 0),
            }
            for c, n in BOLIMLAR
        ],
    }
    data.update(extra)
    if "bolim" not in data:
        course = data.get("course")
        data["bolim"] = course.category if course is not None and course.category in BOLIM_KODLARI else ""
    data.setdefault("tur", "")
    return data


def _kind_info(kind):
    if kind == "test":
        return {
            "kind": "test",
            "plural": "Testlar",
            "singular": "test",
            "list_url": "manage_courses",
            "new_url": "manage_test_new",
            "section": "tests",
        }
    return {
        "kind": "kurs",
        "plural": "Kurslar",
        "singular": "kurs",
        "list_url": "manage_courses",
        "new_url": "manage_course_new",
        "section": "courses",
    }


# ---------- Kurslar va testlar ----------

# Boshqaruv saytning o'zi kabi tuzilgan: yo'nalish -> 3 ta bo'lim.
# Har bir bo'lim qaysi turdagi narsani saqlashi shu yerda belgilanadi.
QISMLAR = [
    # kod, raqam, turi (kind), test turi (section)
    ("darslar", "01", "kurs", ""),
    ("mavzu", "02", "test", "mavzu"),
    ("mock", "03", "test", "mock"),
]
QISM_INFO = {q[0]: q for q in QISMLAR}


def _yonalish(bolim):
    from .direction_views import YONALISHLAR
    if bolim == "asosiy":
        return {"name": "Yo'nalishsiz", "cls": "", "names": {
            "darslar": "Kurslar", "mavzu": "Mavzu testlari", "mock": "To'liq testlar"}}
    return YONALISHLAR.get(bolim)


def _section_items(bolim, qism):
    _code, _num, kind, section = QISM_INFO[qism]
    items = Course.objects.filter(category=bolim, kind=kind)
    if section:
        items = items.filter(section=section)
    return items


def _section_url(bolim, qism):
    return reverse("manage_section", args=[bolim, qism])


def _qism_of(course):
    if course.kind == "kurs":
        return "darslar"
    return "mavzu" if course.section == "mavzu" else "mock"


def _back_url(course):
    """Kurs/test saqlangandan yoki o'chirilgandan keyin qaytiladigan bo'lim sahifasi."""
    if course is not None and _yonalish(course.category):
        return _section_url(course.category, _qism_of(course))
    return reverse("manage_courses")


@staff_only
def manage_home(request):
    """Boshqaruvning bosh sahifasi: har bir yo'nalish va uning 3 ta bo'limi."""
    counts = {}
    for cat, kind, section, n in (
        Course.objects.values_list("category", "kind", "section").annotate(n=Count("id"))
    ):
        qism = "darslar" if kind == "kurs" else ("mavzu" if section == "mavzu" else "mock")
        counts[(cat, qism)] = counts.get((cat, qism), 0) + n
    blocks = []
    for code in BOLIM_KODLARI + ["asosiy"]:
        y = _yonalish(code)
        rows = [{
            "code": q, "num": num, "name": y["names"][q], "count": counts.get((code, q), 0),
            "url": _section_url(code, q), "add": reverse("manage_section_new", args=[code, q]),
        } for q, num, _k, _s in QISMLAR]
        if code == "asosiy" and not any(r["count"] for r in rows):
            continue  # yo'nalishsiz narsa bo'lmasa, bu blok ko'rinmaydi
        blocks.append({"code": code, "name": y["name"], "cls": y.get("cls", ""), "rows": rows})
    return render(request, "academy/manage/home.html", _ctx("home", blocks=blocks))


@staff_only
def manage_section(request, bolim, qism):
    """Bitta bo'limdagi kurslar yoki testlar ro'yxati."""
    y = _yonalish(bolim)
    if not y or qism not in QISM_INFO:
        return redirect("manage_courses")
    kind = QISM_INFO[qism][2]
    items = _section_items(bolim, qism).annotate(
        lessons_count=Count("lessons", distinct=True),
        questions_count=Count("questions", distinct=True),
    )
    return render(request, "academy/manage/courses.html", _ctx(
        "home", courses=items, info=_kind_info(kind), bolim=bolim,
        heading="%s · %s %s" % (y["name"], QISM_INFO[qism][1], y["names"][qism]),
        add_url=reverse("manage_section_new", args=[bolim, qism]),
    ))


def _trim_form(form, kind, fixed, course=None):
    """Formadan keraksiz maydonlarni olib tashlaydi."""
    if kind == "kurs":
        for f in ("duration_minutes", "parent", "section"):
            form.fields.pop(f, None)
    elif course is None or not course.parent_id:
        form.fields.pop("parent", None)  # "Qaysi kursga tegishli" — faqat avval tanlangan bo'lsa ko'rinadi
    if fixed:
        form.fields.pop("category", None)
        form.fields.pop("section", None)
    else:
        if "category" in form.fields:
            form.fields["category"].label = "Yo'nalish"
        if "section" in form.fields:
            form.fields["section"].label = "Bo'lim"
            form.fields["section"].choices = [
                ("mavzu", "02 · Mavzu bo'yicha testlar"), ("mock", "03 · To'liq test (Mock)")]


def _form_view(request, pk, kind, bolim="", qism=""):
    course = get_object_or_404(Course, pk=pk) if pk else None
    if course:
        kind = course.kind
    fixed = course is None and bool(bolim)
    info = _kind_info(kind)
    if request.method == "POST":
        form = CourseForm(request.POST, instance=course)
        _trim_form(form, kind, fixed, course)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.kind = kind
            if fixed:
                obj.category = bolim
                obj.section = QISM_INFO[qism][3] or "mock"
            obj.save()
            messages.success(request, "Saqlandi.")
            return redirect(_back_url(obj))
    else:
        form = CourseForm(instance=course)
        _trim_form(form, kind, fixed, course)
    if fixed:
        y = _yonalish(bolim)
        heading = "Yangi: %s · %s %s" % (y["name"], QISM_INFO[qism][1], y["names"][qism])
        back = _section_url(bolim, qism)
    else:
        heading = "Tahrirlash: %s" % course.title if course else "Yangi %s" % info["singular"]
        back = _back_url(course)
    return render(
        request,
        "academy/manage/course_form.html",
        _ctx("home", form=form, course=course, info=info, heading=heading, back_url=back),
    )


@staff_only
def manage_section_new(request, bolim, qism):
    if not _yonalish(bolim) or qism not in QISM_INFO:
        return redirect("manage_courses")
    return _form_view(request, None, QISM_INFO[qism][2], bolim, qism)


@staff_only
def manage_courses(request):
    return manage_home(request)


@staff_only
def manage_tests(request):
    return redirect("manage_courses")


@staff_only
def manage_course_form(request, pk=None):
    if pk is None:
        return redirect("manage_courses")
    return _form_view(request, pk, "kurs")


@staff_only
def manage_test_form(request, pk=None):
    return redirect("manage_courses")


@staff_only
@require_POST
def manage_course_delete(request, pk):
    course = get_object_or_404(Course, pk=pk)
    title = course.title
    back = _back_url(course)
    course.delete()
    messages.success(request, f"«{title}» o'chirildi.")
    return redirect(back)


# ---------- Darslar ----------

@staff_only
def manage_lessons(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    lessons = course.lessons.all()
    return render(
        request,
        "academy/manage/lessons.html",
        _ctx("courses", course=course, lessons=lessons),
    )


@staff_only
def manage_lesson_form(request, course_id, pk=None):
    course = get_object_or_404(Course, pk=course_id)
    lesson = get_object_or_404(Lesson, pk=pk, course=course) if pk else None
    if request.method == "POST":
        form = LessonForm(request.POST, instance=lesson)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.course = course
            obj.save()
            messages.success(request, "Dars saqlandi.")
            return redirect("manage_lessons", course_id=course.pk)
    else:
        initial = {} if lesson else {"order": course.lessons.count() + 1}
        form = LessonForm(instance=lesson, initial=initial)
    return render(
        request,
        "academy/manage/lesson_form.html",
        _ctx("courses", course=course, lesson=lesson, form=form),
    )


@staff_only
@require_POST
def manage_lesson_delete(request, course_id, pk):
    lesson = get_object_or_404(Lesson, pk=pk, course_id=course_id)
    lesson.delete()
    messages.success(request, "Dars o'chirildi.")
    return redirect("manage_lessons", course_id=course_id)


# ---------- Savollar ----------

@staff_only
def manage_questions(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    info = _kind_info(course.kind)
    questions = list(course.questions.prefetch_related("choices"))
    for q in questions:
        q.rows = [
            {"letter": LETTERS[i], "text": c.text, "is_correct": c.is_correct}
            for i, c in enumerate(q.choices.all()[:4])
        ]
        q.is_open_q = q.is_open
        q.open_answer = q.answer_text
    return render(
        request,
        "academy/manage/questions.html",
        _ctx(info["section"], course=course, questions=questions, info=info),
    )


def _save_choices(question, cd):
    """Variantlarni joyida yangilaydi (o'chirib qayta yaratmaydi), shunda o'quvchilarning
    eski javoblari o'z variantiga bog'langan holda qoladi."""
    existing = list(question.choices.order_by("id"))
    for i in range(1, 5):
        text = cd.get(f"choice{i}")
        is_correct = cd.get("correct") == str(i)
        if i - 1 < len(existing):
            c = existing[i - 1]
            if text:
                c.text = text
                c.is_correct = is_correct
                c.save(update_fields=["text", "is_correct"])
            else:
                c.delete()
        elif text:
            Choice.objects.create(question=question, text=text, is_correct=is_correct)
    # 4 tadan ortiq eski variantlar (agar bo'lsa) to'g'ri javob bo'lib qolmasin
    for c in existing[4:]:
        if c.is_correct:
            c.is_correct = False
            c.save(update_fields=["is_correct"])


@staff_only
def manage_question_form(request, course_id, pk=None):
    course = get_object_or_404(Course, pk=course_id)
    info = _kind_info(course.kind)
    question = get_object_or_404(Question, pk=pk, course=course) if pk else None

    if request.method == "POST":
        form = QuestionForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            editing = question is not None
            with transaction.atomic():
                if question is None:
                    question = Question(course=course)
                question.text = cd["text"]
                question.order = cd["order"]
                is_open = cd.get("qtype") == "open"
                question.answer_text = cd["open_answer"] if is_open else ""
                question.explanation = (cd.get("explanation") or "").strip()
                question.save()
                if is_open:
                    question.choices.all().delete()
                else:
                    _save_choices(question, cd)
            if editing:
                # Javob tuzatilgan bo'lsa, o'quvchilar natijasi jimgina qayta hisoblanadi
                rescore_course(course)
            messages.success(request, "Savol saqlandi.")
            return redirect("manage_questions", course_id=course.pk)
    else:
        if question:
            initial = {"text": question.text, "order": question.order, "correct": "1",
                       "qtype": "open" if question.is_open else "choice",
                       "open_answer": question.answer_text,
                       "explanation": question.explanation}
            for i, c in enumerate(question.choices.order_by("id")[:4], start=1):
                initial[f"choice{i}"] = c.text
                if c.is_correct:
                    initial["correct"] = str(i)
        else:
            initial = {"order": course.questions.count() + 1, "correct": "1", "qtype": "choice"}
        form = QuestionForm(initial=initial)

    return render(
        request,
        "academy/manage/question_form.html",
        _ctx(info["section"], course=course, question=question, form=form, info=info),
    )


@staff_only
@require_POST
def manage_question_delete(request, course_id, pk):
    question = get_object_or_404(Question, pk=pk, course_id=course_id)
    question.delete()
    messages.success(request, "Savol o'chirildi.")
    return redirect("manage_questions", course_id=course_id)


# ---------- So'rovlar ----------

@staff_only
def manage_requests(request):
    if request.method == "POST":
        enrollment = get_object_or_404(Enrollment, pk=request.POST.get("id"))
        action = request.POST.get("action")
        if action == "open":
            enrollment.is_active = True
            enrollment.save()
            messages.success(request, f"{enrollment.student.username} uchun kirish ochildi.")
        elif action == "close":
            enrollment.is_active = False
            enrollment.save()
            messages.success(request, f"{enrollment.student.username} uchun kirish yopildi.")
        elif action == "delete":
            enrollment.delete()
            messages.success(request, "So'rov o'chirildi.")
        return redirect(request.get_full_path())

    holat = request.GET.get("holat", "")
    bolim = _bolim(request)
    tur = _tur(request)
    enrollments = Enrollment.objects.select_related("student", "course").order_by("-created_at")
    if bolim:
        enrollments = enrollments.filter(course__category=bolim)
    if tur:
        enrollments = enrollments.filter(course__kind=tur)
    if holat == "kutilmoqda":
        enrollments = enrollments.filter(is_active=False)
    elif holat == "ochiq":
        enrollments = enrollments.filter(is_active=True)
    else:
        holat = ""
    return render(
        request,
        "academy/manage/requests.html",
        _ctx("requests", enrollments=enrollments, holat=holat, bolim=bolim, tur=tur),
    )
