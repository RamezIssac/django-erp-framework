"""The ERP admin site below a prefix."""
from django.urls import include, path

from erp_framework.sites import erp_admin_site

from .urls import fault

urlpatterns = [
    path("fault/", fault),
    path("docs/", include("erp_framework.docs.urls")),
    path("erp/", erp_admin_site.urls),
]
