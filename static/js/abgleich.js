/**
 * Progressive enhancement for FinanzWaechter.
 * - Live DRF /api/v1/cases/{id}/ fetch for desktop detail panel (FR08 / AT13)
 *   using strictly safe DOM textContent rendering (zero innerHTML from API data).
 * - Filter debounce, confirmation modal (Esc cancel + focus restore), unsaved-draft guard.
 * - Full server-rendered fallback remains active when JavaScript is disabled.
 */
(function () {
  "use strict";

  const DEBOUNCE_MS = 250;
  const SLOW_NOTICE_MS = 300;
  let formSubmitting = false;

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

  function formatEurFromCents(cents, lang) {
    if (cents === null || typeof cents === "undefined") {
      return "";
    }
    const isNeg = cents < 0;
    const abs = Math.abs(cents);
    const euros = Math.floor(abs / 100);
    const rem = String(abs % 100).padStart(2, "0");
    const groupedEn = euros.toLocaleString("en-US");
    const prefix = isNeg ? "\u2212" : "";
    if (lang === "en") {
      return prefix + "\u20ac" + groupedEn + "." + rem;
    }
    return prefix + groupedEn.replace(/,/g, ".") + "," + rem + "\u00a0\u20ac";
  }

  function formatIsoDate(isoDate, lang) {
    if (!isoDate || typeof isoDate !== "string") {
      return "\u2014";
    }
    if (lang === "en") {
      return isoDate;
    }
    const parts = isoDate.split("-");
    if (parts.length !== 3) {
      return isoDate;
    }
    return parts[2] + "." + parts[1] + "." + parts[0];
  }

  function renderSourceRows(container, rows, lang, rowLabel, noEntryLabel) {
    if (!container) {
      return;
    }
    container.textContent = "";
    if (!rows || rows.length === 0) {
      const p = document.createElement("p");
      p.className = "fw-source-empty";
      p.textContent = noEntryLabel;
      container.appendChild(p);
      return;
    }
    const ul = document.createElement("ul");
    ul.className = "fw-source-list";
    rows.forEach(function (row) {
      const li = document.createElement("li");
      li.className = "fw-source-item";

      const meta = document.createElement("div");
      meta.className = "fw-source-meta";

      const idSpan = document.createElement("span");
      idSpan.className = "fw-source-id fw-tabular";
      idSpan.textContent = row.source_id;

      const subSpan = document.createElement("span");
      subSpan.className = "fw-source-sub fw-tabular";
      subSpan.textContent =
        formatIsoDate(row.booking_date, lang) + " \u00b7 " + rowLabel + " " + row.line_number;

      meta.appendChild(idSpan);
      meta.appendChild(subSpan);

      const amtSpan = document.createElement("span");
      amtSpan.className = "fw-source-amount fw-tabular";
      amtSpan.textContent = formatEurFromCents(row.amount_cents, lang);

      li.appendChild(meta);
      li.appendChild(amtSpan);
      ul.appendChild(li);
    });
    container.appendChild(ul);
  }

  function renderHistoryEvents(container, events, emptyText) {
    if (!container) {
      return;
    }
    container.textContent = "";
    if (!events || events.length === 0) {
      const p = document.createElement("p");
      p.className = "fw-muted-text small mb-0";
      p.textContent = emptyText;
      container.appendChild(p);
      return;
    }
    const ol = document.createElement("ol");
    ol.className = "fw-history-list";
    events.forEach(function (ev) {
      const li = document.createElement("li");
      li.className = "fw-history-item";

      const top = document.createElement("div");
      top.className = "fw-history-top";

      const st = document.createElement("span");
      st.className = "fw-history-state";
      st.textContent = ev.to_state_label || ev.to_state;

      const dt = document.createElement("span");
      dt.className = "fw-history-meta fw-tabular";
      dt.textContent = ev.created_at_display || ev.created_at_utc;

      top.appendChild(st);
      top.appendChild(dt);

      const actor = document.createElement("div");
      actor.className = "fw-history-actor";
      actor.textContent = (ev.actor || "") + " (" + (ev.actor_role || "") + ")";

      const note = document.createElement("p");
      note.className = "fw-history-note mb-0";
      note.textContent = ev.note || "";

      li.appendChild(top);
      li.appendChild(actor);
      li.appendChild(note);
      ol.appendChild(li);
    });
    container.appendChild(ol);
  }

  function hasUnsavedDraft() {
    const noteInputs = document.querySelectorAll(".fw-note-input");
    for (let i = 0; i < noteInputs.length; i += 1) {
      if (noteInputs[i].value.trim().length > 0 && noteInputs[i].getAttribute("data-dirty") === "1") {
        return true;
      }
    }
    return false;
  }

  function setupDraftGuard() {
    document.querySelectorAll(".fw-note-input").forEach(function (ta) {
      ta.addEventListener("input", function () {
        ta.setAttribute("data-dirty", ta.value.trim().length > 0 ? "1" : "0");
      });
    });
    document.querySelectorAll("form").forEach(function (form) {
      form.addEventListener("submit", function () {
        formSubmitting = true;
      });
    });
    window.addEventListener("beforeunload", function (event) {
      if (!formSubmitting && hasUnsavedDraft()) {
        event.preventDefault();
        event.returnValue = "";
      }
    });
  }

  function setupLiveDrfDetailFetch() {
    const pane = document.getElementById("fwDetailPane");
    if (!pane) {
      return;
    }
    const card = pane.querySelector("[data-detail-card]");
    if (!card) {
      return;
    }

    const lang = pane.getAttribute("data-lang") || "de";
    const loadingText = pane.getAttribute("data-loading-text") || "Checking ...";
    const networkErrorText = pane.getAttribute("data-network-error") || "Load unconfirmed.";
    const draftConfirmText = pane.getAttribute("data-draft-confirm") || "Discard unsaved note?";
    const noEntryLabel = pane.getAttribute("data-no-entry") || "No entry";
    const rowLabel = pane.getAttribute("data-row-label") || "Row";
    const historyEmptyText = pane.getAttribute("data-history-empty") || "";

    let currentController = null;

    document.querySelectorAll("a.fw-row-link-desktop[data-api-url]").forEach(function (link) {
      link.addEventListener("click", function (event) {
        if (
          window.innerWidth < 1200 ||
          event.ctrlKey ||
          event.metaKey ||
          event.shiftKey ||
          event.button !== 0
        ) {
          return;
        }
        if (hasUnsavedDraft() && !window.confirm(draftConfirmText)) {
          event.preventDefault();
          return;
        }

        const apiUrl = link.getAttribute("data-api-url");
        const href = link.getAttribute("href");
        const standaloneUrl = link.getAttribute("data-standalone-url") || "";
        if (!apiUrl) {
          return;
        }

        event.preventDefault();

        if (currentController) {
          currentController.abort();
        }
        currentController = new AbortController();
        const signal = currentController.signal;

        // Immediately move visual selection highlight without shifting table geometry.
        document.querySelectorAll("tr.fw-case-row").forEach(function (tr) {
          tr.classList.remove("fw-case-row-selected");
        });
        document.querySelectorAll("a.fw-row-link-desktop").forEach(function (a) {
          a.removeAttribute("aria-current");
        });
        const parentRow = link.closest("tr.fw-case-row");
        if (parentRow) {
          parentRow.classList.add("fw-case-row-selected");
        }
        link.setAttribute("aria-current", "true");

        const errBox = card.querySelector("[data-field='api-error']");
        if (errBox) {
          errBox.classList.add("d-none");
          errBox.textContent = "";
        }

        const slowTimer = window.setTimeout(function () {
          announce(loadingText);
          card.setAttribute("aria-busy", "true");
        }, SLOW_NOTICE_MS);

        window
          .fetch(apiUrl, {
            method: "GET",
            headers: { Accept: "application/json" },
            credentials: "same-origin",
            signal: signal,
          })
          .then(function (resp) {
            if (!resp.ok) {
              throw new Error("HTTP " + resp.status);
            }
            return resp.json();
          })
          .then(function (data) {
            window.clearTimeout(slowTimer);
            card.removeAttribute("aria-busy");

            const refEl = card.querySelector("[data-field='reference']");
            if (refEl) {
              refEl.textContent = data.reference;
            }
            const copyBtn = card.querySelector("[data-field='copy-btn']");
            if (copyBtn) {
              copyBtn.setAttribute("data-copy-value", data.reference);
            }
            const standaloneLink = card.querySelector("[data-field='standalone-link']");
            if (standaloneLink && standaloneUrl) {
              standaloneLink.setAttribute("href", standaloneUrl);
            }

            // Sync active diverging bar highlight when selecting via DRF fetch
            document.querySelectorAll(".fw-bar-col").forEach(function (barEl) {
              barEl.classList.toggle(
                "fw-bar-col-selected",
                barEl.getAttribute("data-bar-ref") === data.reference
              );
            });

            // Update reason badge safely (semantic institutional class + label text)
            const badgeWrap = card.querySelector("[data-field='reason-badge-wrap']");
            if (badgeWrap) {
              const badgeEl = badgeWrap.querySelector(".fw-badge");
              if (badgeEl) {
                badgeEl.classList.remove(
                  "fw-badge-matched",
                  "fw-badge-warning",
                  "fw-badge-coral",
                  "fw-badge-info",
                  "fw-badge-ambig"
                );
                let badgeClass = "fw-badge-warning";
                if (data.reason === "MATCHED") {
                  badgeClass = "fw-badge-matched";
                } else if (data.reason === "BANK_ONLY" || data.reason === "LEDGER_ONLY") {
                  badgeClass = "fw-badge-coral";
                } else if (data.reason === "AMBIGUOUS") {
                  badgeClass = "fw-badge-ambig";
                } else if (data.reason === "DATE_MISMATCH") {
                  badgeClass = "fw-badge-info";
                }
                badgeEl.classList.add(badgeClass);
                const spanLabel = badgeEl.querySelector("span");
                if (spanLabel) {
                  spanLabel.textContent = data.reason_label;
                }
              }
            }

            // Update review pill
            const revPill = card.querySelector("[data-field='review-pill']");
            if (revPill) {
              if (data.is_exception && data.review_state_label) {
                revPill.className =
                  "fw-review-pill fw-review-pill-" + String(data.review_state || "open").toLowerCase();
                revPill.textContent = data.is_demo
                  ? data.review_state_label
                  : data.review_state_label + " \u00b7 v" + data.review_version;
              } else {
                revPill.className = "fw-review-pill d-none";
                revPill.textContent = "";
              }
            }

            const secFlag = card.querySelector("[data-field='secondary-date-flag']");
            if (secFlag) {
              if (data.has_date_mismatch && data.reason === "AMOUNT_MISMATCH") {
                secFlag.classList.remove("d-none");
              } else {
                secFlag.classList.add("d-none");
              }
            }

            const deltaEl = card.querySelector("[data-field='delta-display']");
            if (deltaEl) {
              deltaEl.textContent = data.delta_display;
              deltaEl.classList.remove("fw-text-neg", "fw-text-pos");
              if (data.delta_cents < 0) {
                deltaEl.classList.add("fw-text-neg");
              } else if (data.delta_cents > 0) {
                deltaEl.classList.add("fw-text-pos");
              }
            }
            const diffBox = card.querySelector(".fw-detail-diff-box");
            if (diffBox) {
              diffBox.classList.remove("fw-detail-diff-box-matched", "fw-detail-diff-box-neg");
              if (!data.is_exception) {
                diffBox.classList.add("fw-detail-diff-box-matched");
              } else if (data.delta_cents < 0) {
                diffBox.classList.add("fw-detail-diff-box-neg");
              }
            }
            const deltaCentsEl = card.querySelector("[data-field='delta-cents-display']");
            if (deltaCentsEl) {
              deltaCentsEl.textContent = "(" + data.delta_cents_display + ")";
            }
            const expEl = card.querySelector("[data-field='explanation']");
            if (expEl) {
              expEl.textContent = data.explanation;
            }
            const bankTotEl = card.querySelector("[data-field='bank-total']");
            if (bankTotEl) {
              bankTotEl.textContent = data.bank_total_display;
            }
            const ledgerTotEl = card.querySelector("[data-field='ledger-total']");
            if (ledgerTotEl) {
              ledgerTotEl.textContent = data.ledger_total_display;
            }
            const deltaSumEl = card.querySelector("[data-field='delta-summary']");
            if (deltaSumEl) {
              deltaSumEl.textContent = data.delta_display;
            }

            renderSourceRows(
              card.querySelector("[data-field='bank-rows-wrap']"),
              data.bank_rows,
              lang,
              rowLabel,
              noEntryLabel
            );
            renderSourceRows(
              card.querySelector("[data-field='ledger-rows-wrap']"),
              data.ledger_rows,
              lang,
              rowLabel,
              noEntryLabel
            );
            renderHistoryEvents(
              card.querySelector("[data-field='history-body']"),
              data.events,
              historyEmptyText
            );

            // Sync review form target for the newly selected case (if present)
            const reviewForm = card.querySelector(".fw-review-form");
            if (reviewForm) {
              if (!data.is_exception) {
                reviewForm.classList.add("d-none");
              } else {
                reviewForm.classList.remove("d-none");
                if (data.is_demo) {
                  reviewForm.setAttribute("action", "/demo/cases/" + data.id + "/start-review/");
                } else {
                  reviewForm.setAttribute(
                    "action",
                    "/abgleich/" + data.run_id + "/cases/" + data.id + "/review/"
                  );
                  const verInput = reviewForm.querySelector("input[name='version']");
                  if (verInput) {
                    verInput.value = String(data.review_version);
                  }
                }
                const ta = reviewForm.querySelector("textarea[name='note']");
                if (ta) {
                  ta.value = "";
                  ta.setAttribute("data-dirty", "0");
                }
              }
            }

            card.setAttribute("data-drf-loaded-ref", data.reference);
            if (href && window.history && window.history.replaceState) {
              window.history.replaceState({}, "", href);
            }
            announce(data.reference + " \u2014 " + data.reason_label);
          })
          .catch(function (err) {
            window.clearTimeout(slowTimer);
            card.removeAttribute("aria-busy");
            if (err && err.name === "AbortError") {
              return;
            }
            if (errBox) {
              errBox.textContent = networkErrorText;
              errBox.classList.remove("d-none");
            }
          });
      });
    });
  }

  function setupFilterEnhancements() {
    const form = document.getElementById("fwFilterForm");
    if (!form) {
      return;
    }

    const reasonSelect = document.getElementById("fwReasonSelect");
    const reviewStateSelect = document.getElementById("fwReviewStateSelect");
    const sortSelect = document.getElementById("fwSortSelect");
    const searchInput = document.getElementById("fwSearchInput");

    if (reasonSelect) {
      reasonSelect.addEventListener("change", function () {
        form.submit();
      });
    }

    if (reviewStateSelect) {
      reviewStateSelect.addEventListener("change", function () {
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
            // Clipboard permission denied; keep original label silently.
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

  function setupConfirmationModals() {
    const modalEl = document.getElementById("fwConfirmModal");
    if (!modalEl || typeof window.bootstrap === "undefined" || !window.bootstrap.Modal) {
      return;
    }
    const titleEl = document.getElementById("fwConfirmModalTitle");
    const bodyEl = document.getElementById("fwConfirmModalBody");
    const proceedBtn = document.getElementById("fwConfirmModalProceed");
    if (!titleEl || !bodyEl || !proceedBtn) {
      return;
    }

    const modal = new window.bootstrap.Modal(modalEl, { keyboard: true });
    let pendingForm = null;
    let triggerEl = null;

    document.querySelectorAll("form[data-confirm-body]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (form.getAttribute("data-confirmed") === "1") {
          return;
        }
        event.preventDefault();
        pendingForm = form;
        triggerEl = document.activeElement;
        titleEl.textContent = form.getAttribute("data-confirm-title") || "";
        bodyEl.textContent = form.getAttribute("data-confirm-body") || "";
        modal.show();
      });
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && modalEl.classList.contains("show")) {
        pendingForm = null;
        modal.hide();
      }
    });

    proceedBtn.addEventListener("click", function () {
      if (!pendingForm) {
        return;
      }
      const targetForm = pendingForm;
      pendingForm = null;
      formSubmitting = true;
      targetForm.setAttribute("data-confirmed", "1");
      modal.hide();
      targetForm.submit();
    });

    modalEl.addEventListener("hidden.bs.modal", function () {
      if (triggerEl && typeof triggerEl.focus === "function") {
        triggerEl.focus();
      }
      triggerEl = null;
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    setupDraftGuard();
    setupLiveDrfDetailFetch();
    setupFilterEnhancements();
    setupCopyReferenceButtons();
    restoreFocusAfterBackNavigation();
    setupConfirmationModals();
  });
})();
