/**
 * Progressive enhancement for FinanzWaechter M1 local reconciliation demo.
 * All filtering, search, pagination, language switches, and detail navigation
 * remain fully operational when JavaScript is disabled.
 */
(function () {
  "use strict";

  const DEBOUNCE_MS = 250;

  function announce(message) {
    const liveRegion = document.getElementById("fw-live-region");
    if (!liveRegion) {
      return;
    }
    liveRegion.textContent = "";
    window.setTimeout(function () {
      liveRegion.textContent = message;
    }, 30);
  }

  function setupFilterEnhancements() {
    const form = document.getElementById("fwFilterForm");
    if (!form) {
      return;
    }

    const reasonSelect = document.getElementById("fwReasonSelect");
    const sortSelect = document.getElementById("fwSortSelect");
    const searchInput = document.getElementById("fwSearchInput");

    if (reasonSelect) {
      reasonSelect.addEventListener("change", function () {
        form.submit();
      });
    }

    if (sortSelect) {
      sortSelect.addEventListener("change", function () {
        form.submit();
      });
    }

    if (searchInput) {
      let timerId = null;
      searchInput.addEventListener("input", function () {
        if (timerId !== null) {
          window.clearTimeout(timerId);
        }
        timerId = window.setTimeout(function () {
          form.submit();
        }, DEBOUNCE_MS);
      });
    }
  }

  function setupCopyReferenceButtons() {
    const buttons = document.querySelectorAll(".fw-copy-ref-btn");
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        const value = button.getAttribute("data-copy-value") || "";
        const copiedLabel = button.getAttribute("data-copied-label") || "Copied";
        const originalText = button.textContent || "";

        if (!value || !navigator.clipboard || !navigator.clipboard.writeText) {
          return;
        }

        navigator.clipboard.writeText(value).then(
          function () {
            button.textContent = copiedLabel;
            announce(copiedLabel + ": " + value);
            window.setTimeout(function () {
              button.textContent = originalText;
            }, 1500);
          },
          function () {
            // Clipboard permission denied; keep original button label silently.
          }
        );
      });
    });
  }

  function restoreFocusAfterBackNavigation() {
    const workspace = document.querySelector(".fw-workspace-grid[data-restore-focus]");
    if (!workspace) {
      return;
    }
    const ref = workspace.getAttribute("data-restore-focus");
    if (!ref) {
      return;
    }
    const isMobile = window.matchMedia("(max-width: 767.98px)").matches;
    let target = null;
    if (isMobile) {
      target = document.getElementById("mobile-case-" + ref);
    } else {
      const row = document.getElementById("case-row-" + ref);
      if (row) {
        target = row.querySelector("a.fw-row-link-desktop, a.fw-row-link-tablet");
      }
    }
    if (target && typeof target.focus === "function") {
      target.focus({ preventScroll: false });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    setupFilterEnhancements();
    setupCopyReferenceButtons();
    restoreFocusAfterBackNavigation();
  });
})();
