/**
 * CivicPulse - Frontend Auth Form Validation & UX Helpers
 * Client-side checks improve user experience only; server-side validation
 * is enforced in the Flask backend (Phase 3).
 */

function initPasswordToggles() {
  const toggleButtons = document.querySelectorAll("[data-toggle-password]");
  toggleButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const targetId = button.dataset.togglePassword;
      const input = document.getElementById(targetId);
      if (!input) return;

      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      button.setAttribute("aria-pressed", String(isHidden));
      button.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");

      const icon = button.querySelector("i");
      if (icon) {
        icon.classList.toggle("bi-eye", !isHidden);
        icon.classList.toggle("bi-eye-slash", isHidden);
      }
    });
  });
}

function validatePasswordStrength(passwordInput) {
  const val = passwordInput.value;
  if (!val) {
    passwordInput.setCustomValidity("");
    return;
  }
  const hasMinLength = val.length >= 8;
  const hasLetter = /[A-Za-z]/.test(val);
  const hasDigit = /\d/.test(val);

  if (!hasMinLength || !hasLetter || !hasDigit) {
    passwordInput.setCustomValidity(
      "Password must be at least 8 characters and include a letter and a number."
    );
  } else {
    passwordInput.setCustomValidity("");
  }
}

function validatePasswordMatch(passwordInput, confirmInput) {
  const feedbackEl = document.getElementById("confirmPasswordFeedback");
  if (!confirmInput.value) {
    confirmInput.setCustomValidity("Please confirm your password.");
    if (feedbackEl) feedbackEl.textContent = "Please confirm your password.";
    return;
  }
  if (confirmInput.value !== passwordInput.value) {
    confirmInput.setCustomValidity("Passwords do not match.");
    if (feedbackEl) feedbackEl.textContent = "Passwords do not match.";
  } else {
    confirmInput.setCustomValidity("");
  }
}

function initAuthForms() {
  const strengthInputs = document.querySelectorAll("[data-password-strength]");
  strengthInputs.forEach((input) => {
    ["input", "change"].forEach((evt) => {
      input.addEventListener(evt, () => validatePasswordStrength(input));
    });
  });

  const confirmInputs = document.querySelectorAll("[data-match-password]");
  confirmInputs.forEach((confirmInput) => {
    const sourceId = confirmInput.dataset.matchPassword;
    const passwordInput = document.getElementById(sourceId);
    if (!passwordInput) return;

    const syncMatch = () => validatePasswordMatch(passwordInput, confirmInput);
    ["input", "change"].forEach((evt) => {
      passwordInput.addEventListener(evt, syncMatch);
      confirmInput.addEventListener(evt, syncMatch);
    });
  });

  const forms = document.querySelectorAll("form.needs-validation");
  forms.forEach((form) => {
    form.addEventListener("submit", (event) => {
      form.querySelectorAll("[data-password-strength]").forEach(validatePasswordStrength);
      form.querySelectorAll("[data-match-password]").forEach((confirmInput) => {
        const source = document.getElementById(confirmInput.dataset.matchPassword);
        if (source) validatePasswordMatch(source, confirmInput);
      });

      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initPasswordToggles();
  initAuthForms();
});
