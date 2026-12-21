from django.conf import settings


def build_absolute_url(request, path):
    if settings.APP_BASE_URL:
        return f"{settings.APP_BASE_URL}{path}"
    return request.build_absolute_uri(path)
