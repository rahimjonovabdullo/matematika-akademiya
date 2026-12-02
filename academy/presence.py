from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone


class LastSeenMiddleware:
    """Kirgan foydalanuvchining oxirgi faollik vaqtini (last_login) yangilab boradi.
    Bazaga ko'pi bilan har 60 soniyada bir marta yoziladi."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            user = getattr(request, "user", None)
            if user is not None and user.is_authenticated:
                now = timezone.now()
                last = user.last_login
                if last is None or now - last > timedelta(seconds=60):
                    get_user_model().objects.filter(pk=user.pk).update(last_login=now)
        except Exception:
            pass  # faollikni yozib bo'lmasa ham sayt ishlayveradi
        return response
