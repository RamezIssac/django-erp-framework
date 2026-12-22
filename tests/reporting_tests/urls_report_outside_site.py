"""Both admin sites and the guide, plus one report at a project URL outside them."""

from django.urls import path

from docs_tests.urls_both_sites import urlpatterns as both_sites

from .reports import ClientTotalBalance

urlpatterns = [
    path("shop/balances/", ClientTotalBalance.as_view(), name="shop-balances"),
    *both_sites,
]
