"""Report values by label: choices, booleans and the ``type`` header, alike on screen, print and CSV."""
import json
from unittest import mock

from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models import BooleanField, Count
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from pyquery import PyQuery as pq
from slick_reporting.fields import ComputationField

from erp_framework.reporting.views import ListReportView, ReportView


class LogEntryList(ListReportView):
    """A list report with a choice column and a traversed boolean column."""

    report_model = LogEntry
    base_model = LogEntry
    date_field = "action_time"
    group_by = None
    columns = ["object_repr", "action_flag", "user__is_active"]


class LogEntryByUser(ReportView):
    """A group-by report: its columns resolve on the user model, one is computed."""

    report_model = LogEntry
    base_model = LogEntry
    date_field = "action_time"
    group_by = "user"
    columns = ["username", "is_staff", ComputationField.create(Count, "id", name="entries", verbose_name="Entries")]


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportValuesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser("super", None, "secret")
        content_type = ContentType.objects.get_for_model(LogEntry)
        clerk = get_user_model().objects.create_user("clerk", is_active=False)
        for user, flag, name in ((cls.user, ADDITION, "added"), (cls.user, CHANGE, "changed"), (clerk, 9, "odd")):
            LogEntry.objects.create(user=user, content_type=content_type, object_repr=name, action_flag=flag)

    def run_report(self, report, **params):
        """Return the response of ``report`` for ``params``, as the report page's ajax call or an export."""
        request = RequestFactory().get("/", params, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        request.user = self.user
        return report.as_view()(request)

    def test_screen_shows_labels(self):
        data = json.loads(self.run_report(LogEntryList).content)["data"]
        rows = dict(zip(data["object_repr"], zip(data["action_flag"], data["user__is_active"])))
        self.assertEqual(rows, {"added": ("Addition", "Yes"), "changed": ("Change", "Yes"), "odd": (9, "No")})

    def test_group_by_columns_show_labels(self):
        data = json.loads(self.run_report(LogEntryByUser).content)["data"]
        rows = dict(zip(data["username"], zip(data["is_staff"], data["entries"])))
        self.assertEqual(rows, {"super": ("Yes", 2), "clerk": ("No", 1)})

    def test_print_and_csv_show_the_screen_labels(self):
        with translation.override("ar"):
            screen = json.loads(self.run_report(LogEntryList).content)["data"]
            page = pq(self.run_report(LogEntryList, _export="print").content)
            csv = b"".join(self.run_report(LogEntryList, _export="csv").streaming_content).decode()
        printed = {tuple(pq(cell).text() for cell in pq(row)("td")) for row in page("tbody tr")}
        columns = (screen["object_repr"], screen["action_flag"], screen["user__is_active"])
        expected = {tuple(map(str, row)) for row in zip(*columns)}
        self.assertEqual(printed, expected)
        self.assertEqual({tuple(line.split(",")) for line in csv.splitlines()[1:]}, expected)
        self.assertLessEqual({("added", "إضافة", "نعم"), ("odd", "9", "لا")}, expected)

    def test_type_column_header_is_the_verbose_name(self):
        self.client.force_login(self.user)
        url = reverse("erp_framework:report", args=("client", "clientdetailedstatement"))
        with translation.override("ar"):
            response = self.client.get(url, {"_export": "print"}, HTTP_ACCEPT_LANGUAGE="ar")
        self.assertIn("النوع", pq(response.content)("thead th").text().split())

    def test_own_choices_win_and_unlabelled_columns_pass_through(self):
        """A boolean with choices shows its choice labels; a column without labels keeps its cells, lists included."""
        view = LogEntryList()
        state = BooleanField(choices=[(True, "Open"), (False, "Closed")])
        columns = [{"name": "state", "ref": state}, {"name": "payload", "ref": None}]
        view.report_generator = mock.Mock(**{"get_list_display_columns.return_value": columns})
        response = {"data": {"state": [True, False], "payload": [[1, 2], {"a": 1}]}}
        self.assertEqual(view.label_values(response)["data"], {"state": ["Open", "Closed"], "payload": [[1, 2], {"a": 1}]})
