from django import template
from django.urls import reverse

from .. import access
from .. import settings as docs_settings
from ..pages import RELEASE_NOTES_DIR, iter_roots

register = template.Library()


@register.simple_tag(takes_context=True)
def erp_docs_admin_link(context):
    """
    Context for the built-in admin-chrome link to the guide.

    Returns a dict ``{"visible": bool, "title": str}``; ``visible`` is True
    only when ``ERP_DOCS_SHOW_ADMIN_LINK`` is on and the current request
    passes the docs access function.
    """
    request = context.get("request")
    visible = (
        docs_settings.show_admin_link()
        and request is not None
        and access.user_can_access_guide(request)
    )
    return {"visible": visible, "title": docs_settings.get_title()}


@register.simple_tag(takes_context=True)
def erp_docs_whats_new_url(context):
    """
    URL of the What's new page for the admin footer: "" unless the request
    passes the docs access function and a docs source has a release-notes directory.
    """
    request = context.get("request")
    if request is None or not access.user_can_access_guide(request):
        return ""
    if not any((root / RELEASE_NOTES_DIR).is_dir() for root in iter_roots()):
        return ""
    return reverse("erp_docs:whats_new")
