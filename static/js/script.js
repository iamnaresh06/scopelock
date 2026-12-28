/* ScopeLock minimal vanilla JavaScript interactions.
   Authoritative validation and financial calculations always happen on the server. */

(function () {
  "use strict";

  function formatINR(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "₹0";
    const rounded = Math.round(num * 100) / 100;
    const isWhole = Math.abs(rounded - Math.round(rounded)) < 0.001;
    return "₹" + rounded.toLocaleString("en-IN", {
      minimumFractionDigits: isWhole ? 0 : 2,
      maximumFractionDigits: 2,
    });
  }

  function formatDays(value) {
    const days = parseInt(value, 10);
    if (!Number.isFinite(days) || days <= 0) return "No extra days";
    return days === 1 ? "1 day" : days + " days";
  }

  function showToast(message, isError) {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = "toast" + (isError ? " toast-error" : "");
    toast.textContent = message;
    container.appendChild(toast);
    requestAnimationFrame(function () {
      toast.classList.add("show");
    });
    setTimeout(function () {
      toast.classList.remove("show");
      setTimeout(function () {
        toast.remove();
      }, 220);
    }, 3200);
  }

  async function copyText(text, label, fallbackInput) {
    if (!text) return;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        showToast(label || "Copied to clipboard", false);
        return;
      }
    } catch (_err) {
      // Fall through to legacy selection fallback.
    }

    if (fallbackInput) {
      fallbackInput.focus();
      fallbackInput.select();
      try {
        const ok = document.execCommand("copy");
        if (ok) {
          showToast(label || "Copied to clipboard", false);
          return;
        }
      } catch (_err) {
        // Leave input selected for manual copy.
      }
      showToast("Press Ctrl+C to copy the selected link.", false);
      return;
    }

    const temp = document.createElement("textarea");
    temp.value = text;
    temp.setAttribute("readonly", "");
    temp.style.position = "fixed";
    temp.style.opacity = "0";
    document.body.appendChild(temp);
    temp.select();
    try {
      document.execCommand("copy");
      showToast(label || "Copied to clipboard", false);
    } catch (_err) {
      showToast("Could not copy automatically. Copy manually from the box.", true);
    } finally {
      temp.remove();
    }
  }

  function openModal(modal) {
    if (!modal) return;
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    const closeBtn = modal.querySelector("[data-close-modal]");
    if (closeBtn) closeBtn.focus();
  }

  function closeModal(modal) {
    if (!modal) return;
    modal.hidden = true;
    const anyOpen = document.querySelector(".modal-backdrop:not([hidden])");
    if (!anyOpen) {
      document.body.style.overflow = "";
    }
  }

  function openConfirmDialog(title, body, confirmLabel, onConfirm, isDanger) {
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");

    const modal = document.createElement("div");
    modal.className = "modal modal-sm";

    const header = document.createElement("div");
    header.className = "modal-header";
    const h2 = document.createElement("h2");
    h2.className = "modal-title";
    h2.textContent = title;
    const xBtn = document.createElement("button");
    xBtn.type = "button";
    xBtn.className = "icon-btn";
    xBtn.setAttribute("aria-label", "Close dialog");
    xBtn.innerHTML = "&times;";
    header.appendChild(h2);
    header.appendChild(xBtn);

    const bodyEl = document.createElement("div");
    bodyEl.className = "modal-body";
    const p = document.createElement("p");
    p.className = "modal-copy";
    p.textContent = body;
    bodyEl.appendChild(p);

    const footer = document.createElement("div");
    footer.className = "modal-footer";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn-secondary";
    cancelBtn.textContent = "Cancel";
    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.className = "btn " + (isDanger ? "btn-danger" : "btn-primary");
    confirmBtn.textContent = confirmLabel;
    footer.appendChild(cancelBtn);
    footer.appendChild(confirmBtn);

    modal.appendChild(header);
    modal.appendChild(bodyEl);
    modal.appendChild(footer);
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);
    document.body.style.overflow = "hidden";
    confirmBtn.focus();

    function cleanup() {
      backdrop.remove();
      const anyOpen = document.querySelector(".modal-backdrop:not([hidden])");
      if (!anyOpen) document.body.style.overflow = "";
    }

    xBtn.addEventListener("click", cleanup);
    cancelBtn.addEventListener("click", cleanup);
    backdrop.addEventListener("click", function (e) {
      if (e.target === backdrop) cleanup();
    });
    confirmBtn.addEventListener("click", function () {
      cleanup();
      onConfirm();
    });
  }

  // Global click handlers for modals, copy buttons, and dismissible alerts.
  document.addEventListener("click", function (event) {
    const openTrigger = event.target.closest("[data-open-modal]");
    if (openTrigger) {
      event.preventDefault();
      openModal(document.getElementById(openTrigger.getAttribute("data-open-modal")));
      return;
    }

    const closeTrigger = event.target.closest("[data-close-modal]");
    if (closeTrigger) {
      closeModal(closeTrigger.closest(".modal-backdrop"));
      return;
    }

    if (event.target.classList.contains("modal-backdrop")) {
      closeModal(event.target);
      return;
    }

    const dismissBtn = event.target.closest("[data-dismiss-alert]");
    if (dismissBtn) {
      const alert = dismissBtn.closest(".alert");
      if (alert) alert.remove();
      return;
    }

    const copyTargetBtn = event.target.closest("[data-copy-target]");
    if (copyTargetBtn) {
      const el = document.getElementById(copyTargetBtn.getAttribute("data-copy-target"));
      if (el) {
        copyText(el.value || el.textContent, copyTargetBtn.getAttribute("data-copy-label"), el);
      }
      return;
    }

    const copyValueBtn = event.target.closest("[data-copy-value]");
    if (copyValueBtn) {
      copyText(
        copyValueBtn.getAttribute("data-copy-value"),
        copyValueBtn.getAttribute("data-copy-label"),
        null
      );
      return;
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      document.querySelectorAll(".modal-backdrop:not([hidden])").forEach(closeModal);
    }
  });

  // Dashboard quick-publish & delete confirmation modals.
  document.querySelectorAll("form[data-confirm-submit]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (form.dataset.confirmed === "true") return;
      event.preventDefault();
      openConfirmDialog(
        form.getAttribute("data-confirm-title") || "Confirm action",
        form.getAttribute("data-confirm-submit"),
        form.getAttribute("data-confirm-label") || "Confirm",
        function () {
          form.dataset.confirmed = "true";
          form.submit();
        },
        form.getAttribute("data-confirm-danger") === "true"
      );
    });
  });

  // Password show/hide toggle on login screen.
  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const input = document.getElementById(btn.getAttribute("data-toggle-password"));
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.setAttribute("aria-pressed", String(!showing));
      btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      btn.setAttribute("title", showing ? "Show password" : "Hide password");
      const openIcon = btn.querySelector(".eye-open");
      const offIcon = btn.querySelector(".eye-off");
      if (openIcon) openIcon.hidden = !showing;
      if (offIcon) offIcon.hidden = showing;
      input.focus();
    });
  });

  // Trim accidental whitespace from login username (never alter password).
  const authForm = document.querySelector(".auth-form");
  if (authForm) {
    authForm.addEventListener("submit", function () {
      const usernameInput = authForm.querySelector("#id_username");
      if (usernameInput && typeof usernameInput.value === "string") {
        usernameInput.value = usernameInput.value.trim();
      }
    });
  }

  // Gently auto-dismiss success/info flash alerts (keep errors & warnings visible).
  document.querySelectorAll(".alert-success, .alert-info").forEach(function (alert) {
    setTimeout(function () {
      if (alert.isConnected) alert.remove();
    }, 5500);
  });

  // Editor: dynamic line items, live total calculation, dirty tracking & publish modal.
  const editorForm = document.getElementById("editor-form");
  if (editorForm) {
    const container = document.getElementById("line-items-container");
    const template = document.getElementById("empty-item-template");
    const totalFormsInput = document.getElementById("id_items-TOTAL_FORMS");
    const addBtn = document.getElementById("add-item-btn");
    const liveTotalEl = document.getElementById("live-total");
    const liveDaysEl = document.getElementById("live-days");
    const liveCountEl = document.getElementById("live-item-count");
    const daysInput = document.getElementById("id_additional_days");
    const actionInput = document.getElementById("editor-action");
    const saveBtn = document.getElementById("save-draft-btn");
    const publishTriggerBtn = document.getElementById("publish-trigger-btn");
    const publishModal = document.getElementById("publish-confirm-modal");
    const confirmPublishBtn = document.getElementById("confirm-publish-btn");
    const confirmPublishTotal = document.getElementById("confirm-publish-total");
    const deleteTriggerBtn = document.getElementById("delete-trigger-btn");
    const deleteModal = document.getElementById("delete-confirm-modal");
    const confirmDeleteBtn = document.getElementById("confirm-delete-btn");
    const deleteForm = document.getElementById("delete-request-form");
    const unsavedBadge = document.getElementById("unsaved-badge");
    const maxItems = addBtn ? parseInt(addBtn.getAttribute("data-max-items") || "25", 10) : 25;

    let isDirty = false;
    let isSubmitting = false;

    function getActiveRows() {
      return Array.from(container.querySelectorAll("[data-item-row]")).filter(function (row) {
        return row.dataset.deleted !== "true" && !row.hidden;
      });
    }

    function updateSummary() {
      const rows = getActiveRows();
      let totalPaise = 0;

      rows.forEach(function (row, idx) {
        const badge = row.querySelector(".line-item-index");
        if (badge) badge.textContent = "#" + (idx + 1);
        const priceEl = row.querySelector(".item-price-input");
        if (priceEl && priceEl.value !== "") {
          const parsed = Number(priceEl.value);
          if (Number.isFinite(parsed) && parsed > 0) {
            totalPaise += Math.round(parsed * 100);
          }
        }
      });

      const formattedTotal = formatINR(totalPaise / 100);
      if (liveTotalEl) liveTotalEl.textContent = formattedTotal;
      if (confirmPublishTotal) confirmPublishTotal.textContent = formattedTotal;
      if (liveCountEl) liveCountEl.textContent = String(rows.length);
      if (liveDaysEl && daysInput) liveDaysEl.textContent = formatDays(daysInput.value);
    }

    function markDirty() {
      isDirty = true;
      if (unsavedBadge) unsavedBadge.hidden = false;
    }

    editorForm.addEventListener("input", function () {
      markDirty();
      updateSummary();
    });

    editorForm.addEventListener("change", function () {
      markDirty();
      updateSummary();
    });

    if (addBtn && template && totalFormsInput) {
      addBtn.addEventListener("click", function () {
        if (getActiveRows().length >= maxItems) {
          showToast("Maximum of " + maxItems + " line items reached.", true);
          return;
        }
        const formIdx = parseInt(totalFormsInput.value, 10);
        const html = template.innerHTML.replace(/__prefix__/g, String(formIdx));
        const wrapper = document.createElement("div");
        wrapper.innerHTML = html.trim();
        const newRow = wrapper.firstElementChild;
        container.appendChild(newRow);
        totalFormsInput.value = String(formIdx + 1);
        markDirty();
        updateSummary();
        const nameInput = newRow.querySelector(".item-name-input");
        if (nameInput) nameInput.focus();
      });
    }

    container.addEventListener("click", function (event) {
      const removeBtn = event.target.closest("[data-remove-item]");
      if (!removeBtn) return;
      const row = removeBtn.closest("[data-item-row]");
      if (!row) return;
      if (getActiveRows().length <= 1) {
        showToast("At least one deliverable line item is required.", true);
        return;
      }
      const deleteCheckbox = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
      const idInput = row.querySelector('input[type="hidden"][name$="-id"]');
      if (idInput && idInput.value) {
        if (deleteCheckbox) deleteCheckbox.checked = true;
        row.dataset.deleted = "true";
        row.hidden = true;
      } else {
        row.remove();
      }
      markDirty();
      updateSummary();
    });

    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        if (actionInput) actionInput.value = "save";
      });
    }

    if (publishTriggerBtn && publishModal) {
      publishTriggerBtn.addEventListener("click", function () {
        updateSummary();
        openModal(publishModal);
      });
    }

    if (confirmPublishBtn) {
      confirmPublishBtn.addEventListener("click", function () {
        if (actionInput) actionInput.value = "publish";
        isSubmitting = true;
        confirmPublishBtn.disabled = true;
        confirmPublishBtn.textContent = "Publishing...";
        closeModal(publishModal);
        editorForm.submit();
      });
    }

    if (deleteTriggerBtn && deleteModal) {
      deleteTriggerBtn.addEventListener("click", function () {
        openModal(deleteModal);
      });
    }

    if (confirmDeleteBtn && deleteForm) {
      confirmDeleteBtn.addEventListener("click", function () {
        isSubmitting = true;
        confirmDeleteBtn.disabled = true;
        confirmDeleteBtn.textContent = "Deleting...";
        deleteForm.submit();
      });
    }

    editorForm.addEventListener("submit", function () {
      isSubmitting = true;
      if (saveBtn) {
        saveBtn.disabled = true;
        saveBtn.textContent = "Saving...";
      }
    });

    window.addEventListener("beforeunload", function (event) {
      if (isDirty && !isSubmitting) {
        event.preventDefault();
        event.returnValue = "";
      }
    });

    updateSummary();
  }

  // Public approval confirmation dialog.
  const decisionForm = document.getElementById("decision-form");
  const decisionInput = document.getElementById("decision-input");
  const decisionModal = document.getElementById("decision-confirm-modal");
  const decisionTitle = document.getElementById("decision-modal-title");
  const decisionCopy = document.getElementById("decision-modal-copy");
  const decisionSubmitBtn = document.getElementById("decision-confirm-submit");

  if (decisionForm && decisionModal && decisionInput && decisionTitle && decisionCopy && decisionSubmitBtn) {
    document.querySelectorAll("[data-open-decision]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const decision = btn.getAttribute("data-open-decision");
        decisionInput.value = decision;
        if (decision === "approve") {
          decisionTitle.textContent = decisionCopy.getAttribute("data-approve-title");
          decisionCopy.textContent = decisionCopy.getAttribute("data-approve-copy");
          decisionSubmitBtn.textContent = "Confirm Approval";
          decisionSubmitBtn.className = "btn btn-approve";
        } else {
          decisionTitle.textContent = decisionCopy.getAttribute("data-decline-title");
          decisionCopy.textContent = decisionCopy.getAttribute("data-decline-copy");
          decisionSubmitBtn.textContent = "Confirm Decline";
          decisionSubmitBtn.className = "btn btn-danger";
        }
        openModal(decisionModal);
      });
    });

    decisionSubmitBtn.addEventListener("click", function () {
      decisionSubmitBtn.disabled = true;
      decisionForm.submit();
    });
  }

  // Expose tiny helper for auto-copy after publishing.
  window.ScopeLock = {
    autoCopy: function (url) {
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(url).then(function () {
          showToast("Approval link copied to clipboard", false);
        }).catch(function () {
          // Fallback URL remains prominently visible in the locked banner.
        });
      }
    },
  };
})();
