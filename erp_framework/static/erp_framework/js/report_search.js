// The search field of the reports page (erp_framework/report_groups.html): filters the listed reports while typing.
// See docs/source/topics/reporting.rst, "Report group pages".
(function () {
    "use strict";

    var LETTERS = { "أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي" };
    // Tatweel and the Arabic diacritics (harakat, shadda, sukun, superscript alef).
    var IGNORED = /[\u0640\u064B-\u065F\u0670]/g;

    /** ``text`` lower-cased, without tatweel and diacritics, with the Arabic letter variants of LETTERS unified. */
    function fold(text) {
        return text.toLowerCase().replace(IGNORED, "").replace(/[أإآةى]/g, function (letter) { return LETTERS[letter]; });
    }

    /** Wire the field: filter on input, Enter opens a lone hit, Escape clears; focus it when the device has no touch screen. */
    function setUp() {
        var box = document.querySelector(".report-search");
        if (!box) return;
        var input = box.querySelector("input");
        var status = box.querySelector("[role=status]");
        var groups = Array.prototype.map.call(document.querySelectorAll(".report-group"), function (card) {
            var title = card.getAttribute("data-group-title") || "";
            return {
                card: card,
                reports: Array.prototype.map.call(card.querySelectorAll("a.list-group-item"), function (link) {
                    return { link: link, text: fold(title + "\n" + link.textContent) };
                }),
            };
        });

        /** Show the reports whose group title, title and description hold every typed word; return the links shown. */
        function filter() {
            var words = fold(input.value).split(/\s+/).filter(Boolean);
            var shown = [];
            groups.forEach(function (group) {
                var groupShown = false;
                group.reports.forEach(function (report) {
                    var hit = words.every(function (word) { return report.text.indexOf(word) !== -1; });
                    report.link.hidden = !hit;
                    if (hit) {
                        shown.push(report.link);
                        groupShown = true;
                    }
                });
                group.card.hidden = !groupShown;
            });
            if (!words.length) status.textContent = "";
            else if (shown.length) status.textContent = status.getAttribute("data-count").replace("{number}", shown.length);
            else status.textContent = status.getAttribute("data-none");
            return shown;
        }

        input.addEventListener("input", filter);
        input.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && input.value) {
                event.preventDefault();
                input.value = "";
                filter();
            } else if (event.key === "Enter") {
                var shown = filter();
                if (shown.length === 1) shown[0].click();
            }
        });
        box.hidden = false;
        if (!window.matchMedia("(pointer: coarse)").matches) input.focus({ preventScroll: true });
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUp);
    else setUp();
})();
