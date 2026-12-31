from django.contrib import admin
from django.urls import path, include

from academy import seo_views

admin.site.site_header = "Mathschool — boshqaruv paneli"
admin.site.site_title = "Mathschool"
admin.site.index_title = "Xush kelibsiz, admin"

urlpatterns = [
    path("robots.txt", seo_views.robots_txt, name="robots_txt"),
    path("sitemap.xml", seo_views.sitemap_xml, name="sitemap_xml"),
    path("admin/", admin.site.urls),
    path("", include("academy.urls")),
]
