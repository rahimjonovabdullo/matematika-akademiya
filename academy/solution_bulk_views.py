"""Yechimlarni ommaviy yuklash: 1.txt, 1.png, 2.txt ... fayllar savol raqamiga qarab joylanadi."""
import io
import os
import re
import zipfile

from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, render

from .models import Course

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif"}
MAX_IMAGE = 5 * 1024 * 1024
MAX_TEXT = 50 * 1024
NAME_RE = re.compile(r"^\s*(\d+)\s*$")


def _is_staff(user):
    return user.is_authenticated and user.is_staff


def _decode(data):
    for enc in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def _collect(files):
    """Yuklangan fayllar (ZIP yoki alohida) dan [(nomi, baytlar)] ro'yxatini oladi."""
    out = []
    for f in files:
        raw = f.read()
        if f.name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    for info in z.infolist():
                        if info.is_dir():
                            continue
                        base = os.path.basename(info.filename)
                        if not base or base.startswith(".") or "__MACOSX" in info.filename:
                            continue
                        if info.file_size > MAX_IMAGE + 1:
                            out.append((base, None))
                            continue
                        out.append((base, z.read(info)))
            except zipfile.BadZipFile:
                out.append((f.name, "badzip"))
        else:
            out.append((f.name, raw))
    return out


@login_required
@user_passes_test(_is_staff)
def manage_bulk_solutions(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    questions = list(course.questions.all())
    total = len(questions)
    report, errors = [], []

    if request.method == "POST":
        files = request.FILES.getlist("files")
        if not files:
            errors.append("Fayl tanlanmadi.")
        texts, images = {}, {}
        for name, data in _collect(files):
            if data == "badzip":
                errors.append(f"{name}: ZIP fayl buzilgan, ochib bo'lmadi.")
                continue
            stem, ext = os.path.splitext(name)
            ext = ext.lower()
            m = NAME_RE.match(stem)
            if not m or (ext != ".txt" and ext not in IMAGE_TYPES):
                errors.append(f"{name}: nomi raqam bo'lishi kerak (masalan 5.txt yoki 5.png). O'tkazib yuborildi.")
                continue
            n = int(m.group(1))
            if not 1 <= n <= total:
                errors.append(f"{name}: {n}-savol yo'q (testda {total} ta savol bor).")
                continue
            if data is None or (ext in IMAGE_TYPES and len(data) > MAX_IMAGE):
                errors.append(f"{name}: rasm juda katta (5 MB dan oshmasin).")
                continue
            if ext == ".txt":
                if len(data) > MAX_TEXT:
                    errors.append(f"{name}: matn juda uzun.")
                    continue
                texts[n] = _decode(data).strip()
            else:
                images[n] = (data, IMAGE_TYPES[ext])

        for n in sorted(set(texts) | set(images)):
            q = questions[n - 1]
            fields, what = [], []
            if n in texts:
                q.explanation = texts[n]
                fields.append("explanation")
                what.append("matn")
            if n in images:
                q.explanation_image_data, q.explanation_image_type = images[n]
                fields += ["explanation_image_data", "explanation_image_type"]
                what.append("rasm")
            q.save(update_fields=fields)
            report.append({"n": n, "what": " + ".join(what), "text": (q.text or "")[:80]})

    filled = sum(1 for q in questions if (q.explanation or "").strip() or q.explanation_image_type)
    return render(request, "academy/manage/bulk_solutions.html", {
        "course": course, "total": total, "report": report, "errors": errors,
        "posted": request.method == "POST", "filled": filled,
    })
