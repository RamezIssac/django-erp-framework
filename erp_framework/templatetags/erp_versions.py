from django import template

from erp_framework import versions

register = template.Library()


@register.simple_tag
def erp_versions():
    """The project version and the registered ``(name, version)`` components, for the footer."""
    return {
        "project": versions.get_project_version(),
        "components": versions.get_components(),
    }
