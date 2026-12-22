// Select2 on the foreign key filters and a date range picker on the report filter form.
// Configured by ERP_FRAMEWORK_SETTINGS["report_form_widgets"]; see docs/source/topics/javascript.rst.
(function () {
    "use strict";

    /** The first day of the week ``weeksAgo`` weeks back, the week starting on ``firstDay`` (0 is Sunday). */
    function weekStart(firstDay, weeksAgo) {
        var day = moment().startOf("day");
        return day.subtract((day.day() - firstDay + 7) % 7, "days").subtract(weeksAgo, "weeks");
    }

    /** True when the range covers whole days: it starts at 00:00:00 and ends at 23:59:59. */
    function isWholeDays(start, end) {
        return start.format("HH:mm:ss") === "00:00:00" && end.format("HH:mm:ss") === "23:59:59";
    }

    var widgets = {
        // Each preset gets the calendar's first day of the week and returns [start, end] as moment objects.
        presets: {
            today: function () { return [moment().startOf("day"), moment().endOf("day")]; },
            yesterday: function () {
                var day = moment().subtract(1, "day");
                return [day.clone().startOf("day"), day.endOf("day")];
            },
            this_week: function (firstDay) {
                var start = weekStart(firstDay, 0);
                return [start, start.clone().add(6, "days").endOf("day")];
            },
            last_week: function (firstDay) {
                var start = weekStart(firstDay, 1);
                return [start, start.clone().add(6, "days").endOf("day")];
            },
            last_7_days: function () { return [moment().subtract(6, "days").startOf("day"), moment().endOf("day")]; },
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
            $form.on("click", "[data-get-results-button]", function () {
                $form.find("[data-erp-form-error]").remove();
            });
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
            var firstDay = config.options.locale.firstDay;
            var ranges = {};
            config.presets.forEach(function (preset) {
                if (widgets.presets[preset[0]]) {
                    ranges[preset[1]] = widgets.presets[preset[0]](firstDay);
                }
            });
            var options = window.jQuery.extend({}, config.options, {ranges: ranges});
            if ($start.val()) {
                options.startDate = moment($start.val(), format);
            }
            if ($end.val()) {
                options.endDate = moment($end.val(), format);
            }
            if ($start.val() && $end.val()) {
                widgets.writeRange($start, $end, options.startDate, options.endDate, format);
            }
            $start.daterangepicker(options);
            $start.on("apply.daterangepicker", function (event, picker) {
                widgets.writeRange($start, $end, picker.startDate, picker.endDate, format);
            });
            $end.on("click focus", function () {
                $start.data("daterangepicker").show();
            });
        },

        /** Write the range into both inputs, as dates only when it covers whole days. */
        writeRange: function ($start, $end, start, end, format) {
            var shown = isWholeDays(start, end) ? format.split(" ")[0] : format;
            // An English moment writes Latin digits, which the form fields parse.
            $start.val(start.clone().locale("en").format(shown));
            $end.val(end.clone().locale("en").format(shown));
        },

        /** Report fail callback: show the form errors of a 400 under their fields, else slick's handling. */
        showErrors: function (response, $elem) {
            var form = document.getElementById("reportForm");
            if (response.status !== 400 || !response.responseJSON || !form) {
                return window.jQuery.slick_reporting.report_loader.failFunction(response, $elem);
            }
            Object.keys(response.responseJSON).forEach(function (name) {
                var field = form.querySelector('[name="' + name + '"]');
                var holder = field ? field.parentNode : form.querySelector(".card-body");
                var error = document.createElement("div");
                error.className = "invalid-feedback d-block";
                error.setAttribute("data-erp-form-error", "");
                error.textContent = response.responseJSON[name].join(" ");
                holder.appendChild(error);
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
