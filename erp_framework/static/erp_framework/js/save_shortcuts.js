/**
 * erp_framework: save shortcuts on every admin form (erp_framework/includes/save_shortcuts.html).
 *
 *   Alt+E  Save
 *   Alt+C  Save and continue editing
 *   Alt+N  Save and add another
 *
 * A shortcut presses the page's own button, when the page has it, so submit
 * handlers (the grid's autosave queue) run as on a click. Keys are matched by
 * position (event.code), so they work on any keyboard layout.
 */
(function () {
  "use strict";

  var BUTTONS = { KeyE: "_save", KeyC: "_continue", KeyN: "_addanother" };

  function buttons(name) {
    return document.querySelectorAll('form [type="submit"][name="' + name + '"]');
  }

  document.addEventListener("keydown", function (event) {
    if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.repeat) return;
    var target = BUTTONS[event.code] && buttons(BUTTONS[event.code])[0];
    if (!target) return;
    event.preventDefault();
    // Focus moves to the button as on a click, so an edited cell fires "change" first.
    target.focus();
    target.click();
  });

  document.addEventListener("DOMContentLoaded", function () {
    Object.keys(BUTTONS).forEach(function (code) {
      var shortcut = "Alt+" + code.slice(3);
      buttons(BUTTONS[code]).forEach(function (el) {
        el.setAttribute("aria-keyshortcuts", shortcut);
        if (!el.title) el.title = shortcut;
      });
    });
  });
})();
