"""Words the package prints on admin pages read in Arabic under an Arabic request."""
from django.apps import apps
from django.contrib.admin.models import ADDITION, CHANGE, DELETION
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation
from django.utils.translation import gettext

from erp_framework.activity.admin import ActionFilter, LogEntryAdmin
from erp_framework.activity.models import SystemLog
from erp_framework.docs.markdown import get_renderer
from erp_framework.reporting.models import Report
from erp_framework.sites import erp_admin_site


class ArabicStringsTest(SimpleTestCase):
    def test_model_and_app_names(self):
        with translation.override("ar"):
            names = [
                str(SystemLog._meta.verbose_name), str(SystemLog._meta.verbose_name_plural),
                str(apps.get_app_config("reporting").verbose_name), str(Report._meta.verbose_name),
            ]
        self.assertEqual(names, ["سجل النظام", "سجلات النظام", "التقارير", "التقرير"])

    def test_page_words(self):
        words = ["Copyright", "All rights reserved.", "View Statistics", "View on site", "Report code", "Yes", "No"]
        with translation.override("ar"):
            self.assertEqual(
                [gettext(word) for word in words],
                ["حقوق النشر", "جميع الحقوق محفوظة.", "عرض الإحصاءات", "عرض على الموقع", "رمز التقرير", "نعم", "لا"],
            )

    def test_activity_actions_read_as_django_labels(self):
        request = RequestFactory().get("/")
        model_admin = LogEntryAdmin(SystemLog, erp_admin_site)
        with translation.override("ar"):
            lookups = ActionFilter(request, {}, SystemLog, model_admin).lookup_choices
            labels = [(flag, str(label)) for flag, label in lookups]
            column = [str(model_admin.action_description(SystemLog(action_flag=flag))) for flag, _ in lookups]
        self.assertEqual(labels, [(ADDITION, "إضافة"), (CHANGE, "تعديل"), (DELETION, "حذف")])
        self.assertEqual(column, ["إضافة", "تعديل", "حذف"])

    def test_guide_admonition_titles(self):
        with translation.override("ar"):
            html = get_renderer().render(":::tip\nA\n:::\n\n:::note Own title\nB\n:::\n", {})
        self.assertIn('<h4 class="alert-title">تلميح</h4>', html)
        self.assertIn('<h4 class="alert-title">Own title</h4>', html)
