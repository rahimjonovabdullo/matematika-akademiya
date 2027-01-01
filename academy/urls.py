from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.generic import RedirectView

from . import backup_views, bot_views, draft_views, telegram_views, bulk_views, direction_views, image_views, manage_views, mistakes_views, payment_views, results_admin_views, solution_bulk_views, students_views, views

urlpatterns = [
    path("", views.home, name="home"),
    path("kirish/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("chiqish/", auth_views.LogoutView.as_view(), name="logout"),
    # Ro'yxatdan o'tish endi Telegram orqali: eski manzil kirish sahifasiga olib boradi
    path("royxatdan-otish/", RedirectView.as_view(pattern_name="login", query_string=True), name="register"),
    path("telegram/qaytish/", telegram_views.telegram_return, name="telegram_return"),
    path("telegram/kirish/", telegram_views.telegram_done, name="telegram_done"),
    path("telegram/ism/", telegram_views.telegram_name, name="telegram_name"),
    path("kabinet/", views.dashboard, name="dashboard"),
    path("testlar/", views.tests_list, name="tests_list"),
    path("natijalarim/", views.results_list, name="results_list"),
    path("guruhlarim/", views.my_groups, name="my_groups"),
    path("liderlar/", views.leaderboard, name="leaderboard"),
    path("yordam/", views.help_page, name="help_page"),
    path("tolov/", views.payment_page, name="payment_page"),
    path(
        "sozlamalar/",
        auth_views.PasswordChangeView.as_view(
            template_name="academy/settings.html",
            success_url="/sozlamalar/?saved=1",
        ),
        name="settings_page",
    ),
    path("kurs/<slug:slug>/", views.course_detail, name="course_detail"),
    path("kurs/<slug:slug>/test/", views.take_quiz, name="take_quiz"),
    path("kurs/<slug:slug>/qoralama/", draft_views.quiz_draft, name="quiz_draft"),
    path("kurs/<slug:slug>/xatolarim/", mistakes_views.test_mistakes, name="test_mistakes"),
    path("xatolarim/tekshir/<int:pk>/", mistakes_views.check_mistake, name="check_mistake"),
    path("natija/<int:attempt_id>/", views.quiz_result, name="quiz_result"),
    path("yonalish/<slug:bolim>/", direction_views.direction, name="direction"),
    path("yonalish/<slug:bolim>/<slug:qism>/", direction_views.direction, name="direction_section"),
    path("savol-rasm/<int:pk>/", image_views.question_image, name="question_image"),
    path("yechim-rasm/<int:pk>/", image_views.explanation_image, name="explanation_image"),

    # Boshqaruv paneli (faqat admin uchun)
    path("boshqaruv/", manage_views.manage_courses, name="manage_courses"),
    path("boshqaruv/b/<slug:bolim>/<slug:qism>/", manage_views.manage_section, name="manage_section"),
    path("boshqaruv/b/<slug:bolim>/<slug:qism>/yangi/", manage_views.manage_section_new, name="manage_section_new"),
    path("boshqaruv/zahira/", backup_views.download_backup, name="download_backup"),
    path("boshqaruv/bot/", bot_views.manage_bot_stats, name="manage_bot_stats"),
    path("boshqaruv/natijalar/", results_admin_views.manage_results, name="manage_results"),
    path("boshqaruv/oquvchilar/", students_views.manage_students, name="manage_students"),
    path("boshqaruv/oquvchilar/<int:pk>/parol/", students_views.manage_student_password, name="manage_student_password"),
    path("boshqaruv/testlar/", manage_views.manage_tests, name="manage_tests"),
    path("boshqaruv/testlar/yangi/", manage_views.manage_test_form, name="manage_test_new"),
    path("boshqaruv/sorovlar/", manage_views.manage_requests, name="manage_requests"),
    path("boshqaruv/tolov/", payment_views.manage_payment_settings, name="manage_payment"),
    path("boshqaruv/kurs/yangi/", manage_views.manage_course_form, name="manage_course_new"),
    path("boshqaruv/kurs/<int:pk>/", manage_views.manage_course_form, name="manage_course_edit"),
    path("boshqaruv/kurs/<int:pk>/ochirish/", manage_views.manage_course_delete, name="manage_course_delete"),

    path("boshqaruv/kurs/<int:course_id>/darslar/", manage_views.manage_lessons, name="manage_lessons"),
    path("boshqaruv/kurs/<int:course_id>/darslar/yangi/", manage_views.manage_lesson_form, name="manage_lesson_new"),
    path("boshqaruv/kurs/<int:course_id>/darslar/<int:pk>/", manage_views.manage_lesson_form, name="manage_lesson_edit"),
    path("boshqaruv/kurs/<int:course_id>/darslar/<int:pk>/ochirish/", manage_views.manage_lesson_delete, name="manage_lesson_delete"),

    path("boshqaruv/kurs/<int:course_id>/testlar/", manage_views.manage_questions, name="manage_questions"),
    path("boshqaruv/kurs/<int:course_id>/testlar/yangi/", manage_views.manage_question_form, name="manage_question_new"),
    path("boshqaruv/kurs/<int:course_id>/testlar/ommaviy/", bulk_views.manage_bulk_questions, name="manage_bulk_questions"),
    path("boshqaruv/kurs/<int:course_id>/testlar/yechimlar/", solution_bulk_views.manage_bulk_solutions, name="manage_bulk_solutions"),
    path("boshqaruv/kurs/<int:course_id>/testlar/<int:pk>/", manage_views.manage_question_form, name="manage_question_edit"),
    path("boshqaruv/kurs/<int:course_id>/testlar/<int:pk>/rasm/", image_views.manage_question_image, name="manage_question_image"),
    path("boshqaruv/kurs/<int:course_id>/testlar/<int:pk>/yechim-rasm/", image_views.manage_explanation_image, name="manage_explanation_image"),
    path("boshqaruv/kurs/<int:course_id>/testlar/<int:pk>/ochirish/", manage_views.manage_question_delete, name="manage_question_delete"),
]
