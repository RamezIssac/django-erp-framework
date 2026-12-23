from django import template
from django.templatetags.static import static

from erp_framework.base import app_settings
from erp_framework.sites import erp_admin_site

register = template.Library()


@register.simple_tag
def get_erp_admin_site():
    """The ERP admin site, for a template rendered without a context (the 500 page)."""
    return erp_admin_site


@register.simple_tag(takes_context=True)
def link_preview_image(context):
    """The absolute URL of the project's logo (the theme's ``login_logo``, ``site_logo``, else ``site_icon``), ``""`` without one."""
    image = app_settings.get_theme_image("login_logo", "site_logo", "site_icon")
    return image and context["request"].build_absolute_uri(static(image))
