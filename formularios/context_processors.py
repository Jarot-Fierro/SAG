from django.conf import settings


def public_base_url(request):
    """Public origin for shared links; the URL resolver supplies the script prefix."""
    return {"public_base_url": settings.PUBLIC_BASE_URL}
