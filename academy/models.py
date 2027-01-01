from fractions import Fraction

from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse


def _norm_answer(value):
    """Javobni solishtirish uchun bir xil ko'rinishga keltiradi: 1/2, 0.5 va .5 bir xil."""
    s = str(value or "").strip()
    for a, b in ((" ", ""), (",", "."), ("\u2212", "-"), ("\u2013", "-")):
        s = s.replace(a, b)
    if not s:
        return ("s", "")
    try:
        return ("n", Fraction(s))
    except (ValueError, ZeroDivisionError):
        return ("s", s.lower())


class Course(models.Model):
    KIND_CHOICES = [
        ("kurs", "Kurs"),
        ("test", "Test"),
    ]
    CATEGORY_CHOICES = [
        ("asosiy", "Asosiy"),
        ("milliy", "Milliy Sertifikat"),
        ("attestatsiya", "Attestatsiya"),
        ("sat", "SAT"),
    ]

    title = models.CharField("Nomi", max_length=200)
    slug = models.SlugField("Slug", unique=True, help_text="Manzilda ko'rinadigan qism, masalan: algebra-asoslari")
    kind = models.CharField("Turi", max_length=10, choices=KIND_CHOICES, default="kurs")
    description = models.TextField("Tavsif", blank=True)
    category = models.CharField("Toifa", max_length=20, choices=CATEGORY_CHOICES, default="asosiy")
    SECTION_CHOICES = [
        ("mavzu", "Mavzu bo'yicha test"),
        ("mock", "To'liq imtihon (Full Mock)"),
    ]
    section = models.CharField("Test turi", max_length=10, choices=SECTION_CHOICES, default="mock")
    price = models.PositiveIntegerField("Narxi (so'm)", default=0)
    duration_minutes = models.PositiveIntegerField(
        "Davomiyligi (daqiqa)",
        default=0,
        help_text="Test uchun vaqt. 0 bo'lsa ko'rsatilmaydi.",
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="banks",
        verbose_name="Qaysi kursga tegishli",
        help_text="Savollar bazasi bo'lsa, qaysi kurs ichida ko'rinishini tanlang.",
    )
    is_published = models.BooleanField("Sahifada ko'rinsinmi", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Kurs"
        verbose_name_plural = "Kurslar"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def price_text(self):
        """Narx bo'sh joy bilan: 200 000 (sahifalarda ko'rsatish uchun)."""
        return f"{int(self.price or 0):,}".replace(",", "\u00a0")

    def get_absolute_url(self):
        return reverse("course_detail", args=[self.slug])


class Lesson(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons", verbose_name="Kurs")
    title = models.CharField("Sarlavha", max_length=200)
    video_url = models.URLField("Video havolasi (YouTube va h.k.)", blank=True)
    content = models.TextField("Dars matni / izoh", blank=True)
    order = models.PositiveIntegerField("Tartib raqami", default=0)
    is_free_preview = models.BooleanField("To'lovsiz ham ko'rinadimi (demo)", default=False)

    class Meta:
        verbose_name = "Dars"
        verbose_name_plural = "Darslar"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.course.title} — {self.title}"


class Question(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="questions", verbose_name="Kurs")
    text = models.TextField("Savol matni")
    order = models.PositiveIntegerField("Tartib raqami", default=0)
    image_data = models.BinaryField(null=True, blank=True, editable=False)
    image_type = models.CharField(max_length=50, blank=True, default="")
    answer_text = models.CharField(
        "Yoziladigan javob", max_length=200, blank=True, default="",
        help_text="Bo'sh bo'lmasa, savol variantsiz: o'quvchi javobni o'zi yozadi. Bir nechta to'g'ri yozilish | bilan ajratiladi.",
    )

    domain = models.CharField(
        "Mavzu (SAT)", max_length=5, blank=True, default="",
        help_text="Faqat SAT testlari uchun: savol qaysi mavzuga tegishli.",
    )
    explanation = models.TextField("Yechim / izoh", blank=True, default="")
    explanation_image_data = models.BinaryField(null=True, blank=True, editable=False)
    explanation_image_type = models.CharField(max_length=50, blank=True, default="")

    class Meta:
        verbose_name = "Savol"
        verbose_name_plural = "Savollar"
        ordering = ["order", "id"]

    def __str__(self):
        return self.text[:60]

    @property
    def has_image(self):
        return bool(self.image_type)

    @property
    def has_explanation_image(self):
        return bool(self.explanation_image_type)

    @property
    def is_open(self):
        """Javobi yoziladigan savolmi (variantsiz)."""
        return bool((self.answer_text or "").strip())

    def check_open_answer(self, given):
        """O'quvchi yozgan javob to'g'rimi (1/2 va 0.5 bir xil hisoblanadi)."""
        g = _norm_answer(given)
        if g[1] == "":
            return False
        for acc in (self.answer_text or "").split("|"):
            a = _norm_answer(acc)
            if a[1] != "" and a == g:
                return True
        return False


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices", verbose_name="Savol")
    text = models.CharField("Variant matni", max_length=300)
    is_correct = models.BooleanField("To'g'ri javobmi", default=False)

    class Meta:
        verbose_name = "Javob varianti"
        verbose_name_plural = "Javob variantlari"

    def __str__(self):
        return self.text


class Enrollment(models.Model):
    """Bir o'quvchining bir kursga yozilgani va kirish huquqi (admin tomonidan
    qo'lda ochiladi — to'lov tizimi ulanmaguncha shu tartib ishlatiladi)."""

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="enrollments", verbose_name="O'quvchi")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments", verbose_name="Kurs")
    is_active = models.BooleanField("Kursga kirish ochilganmi", default=False)
    phone = models.CharField("Telefon raqami", max_length=30, blank=True)
    note = models.CharField("Izoh (masalan, to'lov cheki haqida)", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Ro'yxatga olish"
        verbose_name_plural = "Ro'yxatga olishlar"
        unique_together = ("student", "course")

    def __str__(self):
        holat = "ochiq" if self.is_active else "yopiq"
        return f"{self.student.username} — {self.course.title} ({holat})"


class QuizAttempt(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attempts", verbose_name="O'quvchi")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="attempts", verbose_name="Kurs")
    score = models.PositiveIntegerField("To'g'ri javoblar soni")
    total = models.PositiveIntegerField("Jami savollar soni")
    created_at = models.DateTimeField(auto_now_add=True)
    answers = models.JSONField("Javoblar", default=dict, blank=True)

    class Meta:
        verbose_name = "Test natijasi"
        verbose_name_plural = "Test natijalari"
        ordering = ["-created_at"]

    @property
    def percent(self):
        if not self.total:
            return 0
        return round(self.score * 100 / self.total)

    def __str__(self):
        return f"{self.student.username} — {self.course.title}: {self.score}/{self.total}"


class Group(models.Model):
    """O'qituvchi tomonidan yaratiladigan o'quvchilar guruhi."""

    name = models.CharField("Nomi", max_length=150)
    course = models.ForeignKey(
        Course, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="groups", verbose_name="Bog'liq kurs"
    )
    members = models.ManyToManyField(
        User, blank=True, related_name="study_groups", verbose_name="A'zolar"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Guruh"
        verbose_name_plural = "Guruhlar"
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class PaymentSettings(models.Model):
    """To'lov ma'lumotlari (bitta yozuv). Boshqaruv panelida tahrirlanadi."""

    card_number = models.CharField("Karta raqami", max_length=30, blank=True)
    card_owner = models.CharField("Karta egasining ism-familiyasi", max_length=100, blank=True)
    bank_name = models.CharField("Bank nomi (ixtiyoriy)", max_length=60, blank=True)
    telegram = models.CharField("Telegram manzili (chek yuboriladigan)", max_length=100, blank=True)
    instructions = models.TextField("Qo'shimcha izoh (ixtiyoriy)", blank=True)

    class Meta:
        verbose_name = "To'lov sozlamasi"
        verbose_name_plural = "To'lov sozlamalari"

    def __str__(self):
        return "To'lov sozlamalari"

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def is_ready(self):
        return bool(self.card_number.strip() and self.card_owner.strip())

    @property
    def telegram_handle(self):
        t = (self.telegram or "").strip()
        for p in ("https://t.me/", "http://t.me/", "t.me/", "@"):
            if t.lower().startswith(p):
                t = t[len(p):]
        return t.strip("/ ")

    @property
    def telegram_url(self):
        h = self.telegram_handle
        return f"https://t.me/{h}" if h else ""


class TelegramAccount(models.Model):
    """O'quvchining Telegram hisobi. Telegram ID har bir hisob uchun alohida."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="telegram", verbose_name="Foydalanuvchi")
    telegram_id = models.BigIntegerField("Telegram ID", unique=True)
    tg_username = models.CharField("Telegram username", max_length=64, blank=True)
    name_ok = models.BooleanField("Ism tekshirilgan", default=True)
    created_at = models.DateTimeField("Ulangan vaqti", auto_now_add=True)

    class Meta:
        verbose_name = "Telegram hisob"
        verbose_name_plural = "Telegram hisoblar"

    def __str__(self):
        return f"{self.user.username} — {self.telegram_id}"


class QuizDraft(models.Model):
    """Tugallanmagan test: belgilangan javoblar va qolgan vaqt saqlanadi,
    o'quvchi istalgan qurilmadan shu joydan davom ettiradi."""

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="quiz_drafts", verbose_name="O'quvchi")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="drafts", verbose_name="Test")
    answers = models.JSONField("Belgilangan javoblar", default=dict, blank=True)
    current = models.PositiveIntegerField("Joriy savol", default=0)
    seconds = models.PositiveIntegerField("Qolgan (yoki o'tgan) vaqt, soniya", default=0)
    updated_at = models.DateTimeField("Oxirgi saqlangan", auto_now=True)

    class Meta:
        verbose_name = "Tugallanmagan test"
        verbose_name_plural = "Tugallanmagan testlar"
        unique_together = ("student", "course")

    def __str__(self):
        return f"{self.student.username} — {self.course.title}"


@receiver(post_save, sender=QuizAttempt)
def _drop_draft_after_finish(sender, instance, created, **kwargs):
    """Test yakunlangach, uning saqlangan qoralamasi o'chiriladi."""
    if created:
        QuizDraft.objects.filter(student_id=instance.student_id, course_id=instance.course_id).delete()
