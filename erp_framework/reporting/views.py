import logging

from django.contrib.auth.mixins import UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import Q
from django.http import JsonResponse, HttpResponseRedirect
from django.template.defaultfilters import capfirst
from django.urls import reverse
from django.utils.translation import gettext
from slick_reporting.forms import (
    report_form_factory,
)
from slick_reporting.helpers import end_of_day_if_date_only
from slick_reporting.views import ReportViewBase, SlickReportingListViewMixin

from erp_framework.base import app_settings
from erp_framework.doc_types import doc_type_labels, for_entity
from erp_framework.reporting.menu import report_groups
from erp_framework.reporting.printing import HTMLPrintingClass, ReportPrint

logger = logging.getLogger("erp_framework.reporting")


def value_labels(field):
    """Return ``{value: label}`` of a model field with choices, else Yes and No for a boolean, else ``{}``."""
    labels = {value: str(label) for value, label in getattr(field, "flatchoices", ())}
    if not labels and isinstance(field, models.BooleanField):
        return {True: gettext("Yes"), False: gettext("No")}
    return labels


class ReportView(ReportViewBase):
    """
    The Base class for reports .
    It handles the report ajax request, load the report form which provides the needed filers,
    Load the report generator class , csv_export_class and the printing class.

    """

    # class responsible for customizing the output for print
    printing_class = HTMLPrintingClass

    # this report will not be visible on the menu or accessed on its own
    hidden = False

    admin_site_name = "erp_framework"
    template_name = "erp_framework/report.html"
    with_type = True
    print_export_class = ReportPrint

    # Form fields that must hold a value before the report runs, e.g. ("client_id",) on a statement.
    required_filters = ()

    def __init_subclass__(cls, **kwargs):
        # A report on a movements model belongs to the entity's reports (menu, URL namespace, permission).
        super().__init_subclass__(**kwargs)
        entity = getattr(cls.base_model or cls.report_model, "movements_entity", None)
        if entity is not None:
            cls.base_model = entity

    def setup(self, request, *args, **kwargs):
        """Serve a report at a URL outside the admin sites on its own site: ``admin:`` URLs resolve there."""
        if not hasattr(request, "current_app"):
            request.current_app = self.admin_site_name
        super().setup(request, *args, **kwargs)

    def get_base_template(self):
        """
        Returns the base template for the report.
        :return: a string representing the base template path (e.g. 'admin/base.html')
        """
        current_app = getattr(self.request, "current_app", "")
        return app_settings.get_admin_base_template(current_app)

    def get_context_data(self, **kwargs):
        from erp_framework.sites import erp_admin_site

        context = super().get_context_data(**kwargs)
        extra_context = erp_admin_site.each_context(self.request)
        context.update(extra_context)
        context["is_report"] = True

        context["title"] = self.get_report_title()
        context["base_model"] = self.base_model
        context["report_slug"] = self.get_report_slug()
        context["CURRENT_REPORT"] = self.__class__
        context["report"] = self
        groups = report_groups(self.request, getattr(self.request, "current_app", self.admin_site_name))
        context["report_group"] = next((group for group in groups if self.__class__ in group["reports"]), None)

        context["admin_base_site_template"] = self.get_base_template()
        context["auto_load"] = self.auto_load and not self.required_filters
        self.require_filters(context["form"])

        return context

    def get_form(self, form_class=None):
        """Return the filter form with the ``required_filters`` fields marked required."""
        return self.require_filters(super().get_form(form_class))  # pragma: no mutate

    def require_filters(self, form):
        """Mark the ``required_filters`` fields of ``form`` required and return it."""
        for name in self.required_filters:
            form.fields[name].required = True
        return form

    def get_form_kwargs(self):
        """Read a date-only end date as the end of that day."""
        kwargs = super().get_form_kwargs()
        data = kwargs.get("data")
        if data and data.get("end_date"):
            kwargs["data"] = data.copy()
            kwargs["data"]["end_date"] = end_of_day_if_date_only(data["end_date"])
        return kwargs

    def get_report_generator(self, *args, **kwargs):
        """Keep the generator: :meth:`label_values` reads each column's model field from it."""
        self.report_generator = super().get_report_generator(*args, **kwargs)  # pragma: no mutate
        return self.report_generator

    def get_report_results(self, for_print=False):
        """Return the results with codes and booleans by label."""
        return self.label_values(super().get_report_results(for_print))

    def label_values(self, response):
        """Show the ``type`` and ``doc_type_field_name`` columns by document type label, a choice by its label
        and a boolean as yes or no. Values with no label pass through."""
        data = response["data"]
        doc_types = doc_type_labels()
        for name in {"type", self.doc_type_field_name} & data.keys():
            data[name] = [doc_types.get(code, code) for code in data[name]]
        for column in self.report_generator.get_list_display_columns():
            labels = value_labels(column.get("ref"))
            if labels and column["name"] in data:
                data[column["name"]] = [labels.get(value, value) for value in data[column["name"]]]
        return response

    def export_print(self, report_data):
        """Print through ``print_export_class`` with this view, for the period and the chosen filters."""
        return self.print_export_class(self.request, report_data, self.get_report_title(), view=self).get_response()

    export_print.__dict__.update(ReportViewBase.export_print.__dict__)

    def get_doc_types_q_filters(self) -> tuple[list[Q], list[Q]]:
        """
        Return the plus and minus filters. On a movements model they filter its ``type`` column by the
        report's lists, or by ``for_entity()`` of the view's entity when the report sets neither list.
        """
        model = self.get_report_model()
        entity = getattr(model, "movements_entity", None)
        if entity is None:
            return super().get_doc_types_q_filters()
        plus, minus = self.doc_type_plus_list, self.doc_type_minus_list
        if not (plus or minus):
            plus, minus = for_entity(entity, model.movements_field)
        if not (plus or minus):
            return [], []
        # type__in=[] matches no row: an empty side adds 0 (slick 1.5.1 runs an empty side unfiltered).
        return [Q(type__in=plus or [])], [Q(type__in=minus or [])]

    @classmethod
    def get_base_model_name(cls):
        """
        A convenience method to get the base model name
        :return:
        """
        try:
            return cls.base_model._meta.model_name
        except:
            return cls.__module__.split(".")[-1]

    @classmethod
    def get_report_code(cls):
        return f"{cls.get_base_model_name()}.{cls.get_report_slug()}"

    @classmethod
    def get_url(cls, request=None):
        try:
            current_app = request.current_app
        except:
            current_app = cls.admin_site_name

        return reverse(
            "admin:report",
            args=(cls.get_base_model_name(), cls.get_report_slug()),
            current_app=current_app,
        )

    def get_test_func(self):
        """
        Override this method to use a different test_func method.
        """
        return self.test_func

    def test_func(self):
        return app_settings.report_access_function(self.request, "view",self.__class__)

    def get(self, request, *args, **kwargs):
        export_option = request.GET.get("_export", "")
        if export_option:
            permission = "print" if export_option == "print" else "export"
            if not app_settings.report_access_function(request, permission, self.__class__):
                raise PermissionDenied
        return super().get(request, *args, **kwargs)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            if self.request.META.get("HTTP_X_REQUESTED_WITH") == "XMLHttpRequest":
                return JsonResponse({}, status=403)
            else:
                raise PermissionDenied
        current_app = getattr(self.request, "current_app", self.admin_site_name)
        return HttpResponseRedirect(
            reverse("erp_framework:login", current_app=current_app)
        )

    @staticmethod
    def fkeys_filter_func_hook(fkeys_dict):
        output = {}
        for k, v in fkeys_dict.items():
            if not k.endswith("ptr_id") and k not in ["owner_id", "polymorphic_ctype_id", "lastmod_user_id"]:
                output[k] = v
        return output

    #
    # @classmethod
    # def get_form_class(cls):
    #     """
    #     As Report Model might be swapped, form_class cant be accurately generated on model load,
    #     hence this function.
    #     :return: form_class
    #     """
    #     return cls.form_class or report_form_factory(
    #         cls.get_report_model(),
    #         crosstab_model=cls.crosstab_field,
    #         display_compute_remainder=cls.crosstab_compute_remainder,
    #         excluded_fields=cls.excluded_fields,
    #         fkeys_filter_func=cls.fkeys_filter_func_hook,
    #         initial=cls.get_form_initial(),
    #         show_time_series_selector=cls.time_series_selector,
    #         time_series_selector_choices=cls.time_series_selector_choices,
    #         time_series_selector_default=cls.time_series_selector_default,
    #         time_series_selector_allow_empty=cls.time_series_selector_allow_empty,
    #     )
    #
    # def dispatch(self, request, *args, **kwargs):
    #     user_test_result = self.get_test_func()(request)
    #     if not user_test_result:
    #         return self.handle_no_permission()
    #
    #     return super().dispatch(request, *args, **kwargs)

    @classmethod
    def get_report_title(cls):
        """
        :return: The report name
        """
        # name = 'name'
        name = ""
        if cls.report_title:
            name = cls.report_title

        return capfirst(name)

    # def order_results(self, data):
    #     """
    #     order the results based on GET parameter or default_order_by
    #     :param data: List of Dict to be ordered
    #     :return: Ordered data
    #     """
    #     if self.order_by:
    #         desc = self.order_by.startswith("-")
    #         order_field = self.order_by.lstrip("-")
    #         data = dictsort(data, order_field, desc)
    #     else:
    #         order_field, asc = OrderByForm(self.request.GET).get_order_by(
    #             self.default_order_by
    #         )
    #         if order_field:
    #             data = dictsort(data, order_field, asc)
    #     return data


class ListReportView(SlickReportingListViewMixin, ReportView):
    """A report with one row per record of ``report_model``."""

    def get_report_generator(self, *args, **kwargs):
        """Keep the generator, as :meth:`ReportView.get_report_generator`."""
        self.report_generator = super().get_report_generator(*args, **kwargs)  # pragma: no mutate
        return self.report_generator

    def get_report_results(self, for_print=False):
        """Return the results with codes and booleans by label."""
        return self.label_values(super().get_report_results(for_print))


# pragma: no cover
# todo add
class TimeSeriesSelectorReportView(ReportViewBase):
    @staticmethod
    def form_filter_func(fkeys_dict):
        output = {}
        for k, v in fkeys_dict.items():
            if k not in ["owner_id", "polymorphic_ctype_id", "lastmod_user_id"]:
                output[k] = v
        return output

    @classmethod
    def get_form_class(cls):
        """
        As Report Model might be swapped, form_class cant be accurately generated on model load,
        hence this function.
        :return: form_class
        """
        return cls.form_class or report_form_factory(
            cls.get_report_model(),
            crosstab_model=cls.crosstab_model,
            display_compute_remainder=cls.crosstab_compute_remainder,
            fkeys_filter_func=cls.form_filter_func,
            initial=cls.get_form_initial(),
        )
