// Select2 on the foreign key filters and a date range picker on the report filter form.
// Configured by ERP_FRAMEWORK_SETTINGS["report_form_widgets"]; see docs/source/topics/javascript.rst.
(function () {
    "use strict";

    var widgets = {
        // Each preset returns [start, end] as moment objects; add a key here for a custom preset.
        presets: {
            today: function () { return [moment().startOf("day"), moment().endOf("day")]; },
            this_week: function () { return [moment().startOf("week"), moment().endOf("week")]; },
            this_month: function () { return [moment().startOf("month"), moment().endOf("month")]; },
            last_month: function () {
                var month = moment().subtract(1, "month");
                return [month.clone().startOf("month"), month.endOf("month")];
            },
            this_year: function () { return [moment().startOf("year"), moment().endOf("year")]; }
        },

        /** Read the widget settings rendered by erp_framework/report_form_widgets.html. */
        config: function () {
            return JSON.parse(document.getElementById("erp-report-form-widgets").textContent);
        },

        /** Set up both widgets on the form, then fire ``erp:report-form-ready`` on it. */
        init: function (form, config) {
            var $form = window.jQuery(form);
            if (config.select2.enabled) {
                widgets.initSelect2($form.find("select[multiple]"), config.select2);
            }
            if (config.date_range.enabled) {
                widgets.initDateRange($form.find('[name="start_date"]'), $form.find('[name="end_date"]'), config.date_range);
            }
            form.dispatchEvent(new CustomEvent("erp:report-form-ready", {bubbles: true, detail: {config: config}}));
        },

        /** Turn the multiple selects (the foreign key filters) into select2 boxes. */
        initSelect2: function ($selects, config) {
            $selects.select2(config.options);
        },

        /** One range picker on the start date input that writes both the start and the end inputs. */
        initDateRange: function ($start, $end, config) {
            if (!$start.length) {
                return;
            }
            var format = config.options.locale.format;
            var ranges = {};
            config.presets.forEach(function (preset) {
                if (widgets.presets[preset[0]]) {
                    ranges[preset[1]] = widgets.presets[preset[0]]();
                }
            });
            var options = window.jQuery.extend({}, config.options, {ranges: ranges});
            if ($start.val()) {
                options.startDate = moment($start.val(), format);
            }
            if ($end.val()) {
                options.endDate = moment($end.val(), format);
            }
            $start.daterangepicker(options);
            $start.on("apply.daterangepicker", function (event, picker) {
                // An English moment writes Latin digits, which the form fields parse.
                $start.val(picker.startDate.clone().locale("en").format(format));
                $end.val(picker.endDate.clone().locale("en").format(format));
            });
            $end.on("click focus", function () {
                $start.data("daterangepicker").show();
            });
        }
    };

    window.erpReportFormWidgets = widgets;
    document.addEventListener("DOMContentLoaded", function () {
        var form = document.getElementById("reportForm");
        if (form) {
            widgets.init(form, widgets.config());
        }
    });
})();
