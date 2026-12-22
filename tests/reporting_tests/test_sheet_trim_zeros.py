"""Sheet option ``trim_trailing_zeros``: numbers read without the zeros after the point, saves keep the full value."""

import datetime
import json
from decimal import Decimal
from unittest.mock import patch

from django import forms
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from pyquery import PyQuery as pq

from erp_framework.admin.prepopulated import trim_zeros, trim_zeros_widget
from erp_framework.admin.templatetags.erp_grid import render_bound_field

from .admin import JournalItemInline
from .models import Client, Journal, JournalItem

User = get_user_model()
PREFIX = "journalitem_set"


class TrimZerosTest(SimpleTestCase):
    """``trim_zeros`` drops the zeros after the decimal separator and nothing else."""

    def test_trim_zeros(self):
        cases = {
            "165.000": "165",
            "800.00": "800",
            "4.30": "4.3",
            "0.000": "0",
            "-0.00": "0",
            "-11453.30": "-11453.3",
            "1.54": "1.54",
            ".50": ".5",
            "800": "800",
            "100": "100",
            "0E-7": "0E-7",
            "1.5E-10": "1.5E-10",
            "1.50e+3": "1.50e+3",
            "": "",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(trim_zeros(text), expected)

    def test_other_separator(self):
        self.assertEqual(trim_zeros("1.165,500", ","), "1.165,5")
        self.assertEqual(trim_zeros("1.165", ","), "1.165")

    def test_widget_trims_in_its_own_format(self):
        """A localized widget trims after the active language's separator; a plain one after the point."""
        widget = trim_zeros_widget(forms.TextInput)()
        with translation.override("ar"):
            self.assertEqual(widget.format_value(Decimal("1.50")), "1.5")
            self.assertEqual(widget.format_value("1,50"), "1,50")
            self.assertIsNone(widget.format_value(None))
            widget.is_localized = True
            self.assertEqual(widget.format_value(Decimal("1.50")), "1,5")


def editable_value(trim):
    """Patches making the journal sheet's ``value`` an editable number cell, with ``trim_trailing_zeros=trim``."""
    return [
        patch.object(JournalItemInline, "computed_fields", {}),
        patch.object(JournalItemInline, "total_fields", ("value",)),
        patch.object(JournalItemInline, "trim_trailing_zeros", trim),
    ]


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class SheetTrimZerosTest(TestCase):
    """The option trims what the sheet prints; the cell originals and the saved rows keep their value."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("super", None, "secret")
        cls.client1 = Client.objects.create(name="Client 1", lastmod_user=cls.user)
        cls.client2 = Client.objects.create(name="Client 2", lastmod_user=cls.user)
        date = datetime.datetime(2026, 12, 22, 10, 0)
        cls.journal = Journal.objects.create(data="journal 1", lastmod_user=cls.user, date=date, slug="j1")
        cls.item = JournalItem.objects.create(
            journal=cls.journal, client=cls.client1, value=Decimal("165.00"), data="x",
            lastmod_user=cls.user, date=date, slug="j1",
        )

    def setUp(self):
        self.client.force_login(self.user)
        self.change_url = reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))

    def option(self, trim):
        """Turn the option on or off, with ``value`` editable, for this test."""
        for patcher in editable_value(trim):
            patcher.start()
            self.addCleanup(patcher.stop)

    def value_inputs(self):
        """``(value, original)`` of the saved row's value cell as the change page renders them."""
        page = pq(self.client.get(self.change_url).content)
        return (
            page(f'input[name="{PREFIX}-0-value"]').attr("value"),
            page(f'input[name="initial-{PREFIX}-0-value"]').attr("value"),
        )

    def posted_page(self):
        """The change page's form data, as a browser posts it untouched."""
        page = pq(self.client.get(self.change_url).content)
        data = {}
        for el in page("#journal_form input, #journal_form textarea").items():
            if el.attr("type") in ("submit", "button") or not el.attr("name") or el.attr("disabled") is not None:
                continue
            data[el.attr("name")] = el.attr("value") or ""
        return data

    def test_off_by_default(self):
        self.assertFalse(JournalItemInline.trim_trailing_zeros)
        self.option(False)
        self.assertEqual(self.value_inputs(), ("165.00", "165.00"))

    def test_on_trims_the_cell_and_keeps_its_original(self):
        self.option(True)
        self.assertEqual(self.value_inputs(), ("165", "165.00"))

    def test_only_number_cells_take_the_number_input(self):
        self.option(True)
        page = pq(self.client.get(self.change_url).content)
        self.assertEqual(page(f'input[name="{PREFIX}-0-value"]').attr("inputmode"), "decimal")
        self.assertIsNone(page(f'input[name="{PREFIX}-0-data"]').attr("inputmode"))

    def test_grid_config_carries_the_option(self):
        for trim in (False, True):
            with self.subTest(trim=trim), patch.object(JournalItemInline, "trim_trailing_zeros", trim):
                response = self.client.get(self.change_url)
                self.assertContains(response, f'"trimZeros": {str(trim).lower()}')

    def test_fast_renderer_matches_django_widgets(self):
        self.option(True)
        formset = self.client.get(self.change_url).context["inline_admin_formsets"][0].formset
        for form in formset.forms:
            for name in form.fields:
                self.assertHTMLEqual(render_bound_field(form[name]), str(form[name]))
        self.assertIn('value="165"', render_bound_field(formset.forms[0]["value"]))

    def test_read_only_cell(self):
        for trim, text in ((False, "<p>165.00</p>"), (True, "<p>165</p>")):
            with self.subTest(trim=trim), patch.object(JournalItemInline, "readonly_fields", ("value",)):
                self.option(trim)
                self.assertContains(self.client.get(self.change_url), text)

    def test_read_only_cell_in_arabic(self):
        self.option(True)
        with patch.object(JournalItemInline, "readonly_fields", ("value",)), translation.override("ar"):
            self.assertContains(self.client.get(self.change_url), "<p>165</p>")

    def test_unchanged_save_is_not_a_change(self):
        """Save of the page as shown: the row keeps 165.00 and the history records no change."""
        self.option(True)
        data = self.posted_page()
        self.assertEqual(data[f"{PREFIX}-0-value"], "165")
        response = self.client.post(self.change_url, data)
        self.assertEqual(response.status_code, 302, response.context and response.context["errors"])
        self.item.refresh_from_db()
        self.assertEqual(self.item.value, Decimal("165.00"))
        entry = LogEntry.objects.get(object_id=str(self.journal.pk))
        self.assertEqual([m for m in json.loads(entry.change_message) if "changed" in m], [])  # Client 2's row is added

    def test_autosave_of_a_shown_row_keeps_the_value(self):
        """Autosave of a row shown trimmed: the value is unchanged and no conflict is reported."""
        self.option(True)
        data = self.posted_page()
        row = f"{PREFIX}-0"
        post = {key: value for key, value in data.items() if key.startswith((f"{row}-", f"initial-{row}-"))}
        post.update({"_prefix": PREFIX, "_row": row, "_object_id": self.journal.pk, f"{row}-data": "typed"})
        response = self.client.post(reverse("erp_framework:reporting_tests_journal_grid_autosave"), post)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["values"]["value"], "165.00")
        self.item.refresh_from_db()
        self.assertEqual((self.item.value, self.item.data), (Decimal("165.00"), "typed"))

    def test_typed_fraction_is_saved_in_full(self):
        self.option(True)
        data = self.posted_page()
        data[f"{PREFIX}-0-value"] = "1.54"
        self.assertEqual(self.client.post(self.change_url, data).status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.value, Decimal("1.54"))
