/*
 * CivicPulse Optional Citizen ML Suggestion Preview
 * Displays informational baseline ML category/priority suggestions on explicit user click.
 * Never overrides or auto-selects the citizen's chosen category.
 */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var btn = document.getElementById("mlSuggestBtn");
    var descEl = document.getElementById("complaintDescription");
    var langEl = document.getElementById("complaintLanguage");
    var resultEl = document.getElementById("mlSuggestResult");
    var formEl = document.getElementById("complaintForm");

    if (!btn || !descEl || !resultEl || !formEl) {
      return;
    }

    var endpoint = btn.getAttribute("data-suggest-url");
    if (!endpoint) {
      return;
    }

    btn.addEventListener("click", function () {
      var description = (descEl.value || "").trim();
      var language = langEl ? (langEl.value || "en") : "en";

      resultEl.classList.remove("d-none", "alert-danger", "alert-warning", "alert-info");

      if (description.length < 15) {
        resultEl.classList.add("alert-warning");
        resultEl.textContent = "Please write at least 15 characters in your complaint description first.";
        return;
      }

      var csrfInput = formEl.querySelector('input[name="csrf_token"]');
      var csrfToken = csrfInput ? csrfInput.value : "";

      btn.disabled = true;
      resultEl.classList.add("alert-info");
      resultEl.textContent = "Checking automated baseline suggestion...";

      fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken
        },
        body: JSON.stringify({ description: description, language: language })
      })
        .then(function (resp) {
          return resp.json().then(function (data) {
            return { ok: resp.ok, data: data };
          });
        })
        .then(function (res) {
          resultEl.classList.remove("alert-info", "alert-warning", "alert-danger");
          if (!res.ok || !res.data || !res.data.available) {
            resultEl.classList.add("alert-warning");
            resultEl.textContent = (res.data && res.data.error)
              ? res.data.error
              : "Automated suggestion is currently unavailable. Please keep your selected category.";
            return;
          }

          resultEl.classList.add("alert-info");
          resultEl.textContent =
            "Informational AI Suggestion: Category = " + res.data.predicted_category +
            " | Priority = " + res.data.predicted_priority +
            ". Your selected category above stays unchanged unless you choose to update it.";
        })
        .catch(function () {
          resultEl.classList.remove("alert-info", "alert-warning");
          resultEl.classList.add("alert-warning");
          resultEl.textContent = "Could not load automated suggestion right now. You can still submit normally.";
        })
        .finally(function () {
          btn.disabled = false;
        });
    });
  });
})();
