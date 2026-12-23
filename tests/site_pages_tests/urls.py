"""The ERP admin site at the root, with a view that refuses and a view that fails."""
from django.core.exceptions import PermissionDenied
from django.urls import include, path

from erp_framework.sites import erp_admin_site


def denied(request):
    """Refuse every visitor."""
    raise PermissionDenied


def fault(request):
    """Fail with an unhandled error."""
    raise RuntimeError("fault")


urlpatterns = [
    path("denied/", denied),
    path("fault/", fault),
    path("docs/", include("erp_framework.docs.urls")),
    path("", erp_admin_site.urls),
]
