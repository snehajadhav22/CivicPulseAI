/**
 * CivicPulse - Shared Frontend Utilities
 * Handles alert auto-dismissal, active navigation highlight, and form submit states.
 */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Auto-dismiss flash alerts after 5 seconds (if Bootstrap Alert is available)
  const alerts = document.querySelectorAll(".alert.cp-auto-dismiss");
  alerts.forEach((alertEl) => {
    setTimeout(() => {
      if (window.bootstrap && window.bootstrap.Alert) {
        const bsAlert = window.bootstrap.Alert.getOrCreateInstance(alertEl);
        bsAlert.close();
      }
    }, 5000);
  });

  // 2. Show loading state on forms marked with [data-loading-form]
  const loadingForms = document.querySelectorAll("form[data-loading-form]");
  loadingForms.forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        return;
      }
      const submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn) {
        setTimeout(() => {
          if (event.defaultPrevented) {
            return;
          }
          const loadingText = submitBtn.dataset.loadingText || "Processing...";
          submitBtn.disabled = true;
          submitBtn.innerHTML =
            `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${loadingText}`;
        }, 0);
      }
    });
  });
});
