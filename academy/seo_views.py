"""Google uchun robots.txt va sitemap.xml (sahifalar ro'yxati)."""
from django.http import HttpResponse
from django.urls import reverse

from .direction_views import QISMLAR, YONALISHLAR
from .models import Course

SAYT = "https://mathschool.uz"


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /boshqaruv/",
        "Disallow: /kabinet/",
        "Disallow: /natija/",
        "Disallow: /natijalarim/",
        "Disallow: /sozlamalar/",
        "Disallow: /xatolarim/",
        "",
        f"Sitemap: {SAYT}/sitemap.xml",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


def sitemap_xml(request):
    urls = [
        reverse("home"),
        reverse("tests_list"),
        reverse("leaderboard"),
        reverse("help_page"),
    ]
    for bolim in YONALISHLAR:
        urls.append(reverse("direction", args=[bolim]))
        for qism in QISMLAR:
            urls.append(reverse("direction_section", args=[bolim, qism[0]]))
    for slug in Course.objects.filter(is_published=True).values_list("slug", flat=True):
        urls.append(reverse("course_detail", args=[slug]))

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        parts.append(f"  <url><loc>{SAYT}{u}</loc></url>")
    parts.append("</urlset>")
    return HttpResponse("\n".join(parts) + "\n", content_type="application/xml; charset=utf-8")
