/* Platform JS helpers: CSRF fetch with envelope errors, toasts, confirm modal, sidebar, form loading. */
(function () {
  "use strict";

  function getCookie(name) {
    var value = null;
    document.cookie.split(";").forEach(function (part) {
      var c = part.trim();
      if (c.startsWith(name + "=")) value = decodeURIComponent(c.substring(name.length + 1));
    });
    return value;
  }

  window.showToast = function (title, message, type) {
    var container = document.getElementById("toastContainer");
    if (!container) { return; }
    var toastEl = document.createElement("div");
    toastEl.className = "toast align-items-center text-bg-" + (type || "success") + " border-0";
    toastEl.setAttribute("role", "alert");
    toastEl.innerHTML =
      '<div class="d-flex"><div class="toast-body"><strong>' + title + "</strong> " + message + "</div>" +
      '<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button></div>';
    container.appendChild(toastEl);
    var toast = new bootstrap.Toast(toastEl, {delay: 4500});
    toast.show();
    toastEl.addEventListener("hidden.bs.toast", function () { toastEl.remove(); });
  };

  window.apiFetch = function (url, options) {
    options = options || {};
    var headers = Object.assign({"Content-Type": "application/json", "Accept": "application/json"}, options.headers || {});
    var csrftoken = getCookie("csrftoken");
    if (csrftoken) headers["X-CSRFToken"] = csrftoken;
    return fetch(url, Object.assign({}, options, {headers: headers, credentials: "same-origin"}))
      .then(function (resp) {
        return resp.json().catch(function () { return {}; }).then(function (payload) {
          if (!resp.ok || payload.success === false) {
            var msg = payload.message || ("Request failed (" + resp.status + ")");
            window.showToast("Error", msg, "danger");
            throw new Error(msg);
          }
          return payload;
        });
      });
  };

  var pendingConfirm = null;
  window.confirmAction = function (message, onYes) {
    document.getElementById("confirmModalBody").textContent = message;
    pendingConfirm = onYes;
    var modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("confirmModal"));
    modal.show();
  };

  document.addEventListener("DOMContentLoaded", function () {
    var toggle = document.getElementById("sidebarToggle");
    if (toggle) {
      toggle.addEventListener("click", function () { document.body.classList.toggle("sidebar-collapsed"); });
    }
    var yesBtn = document.getElementById("confirmModalYes");
    if (yesBtn) {
      yesBtn.addEventListener("click", function () {
        var modal = bootstrap.Modal.getInstance(document.getElementById("confirmModal"));
        if (modal) modal.hide();
        if (pendingConfirm) { pendingConfirm(); pendingConfirm = null; }
      });
    }
    // Generic activate/deactivate buttons (accounts user list)
    document.querySelectorAll(".js-toggle-active").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var url = btn.getAttribute("data-url");
        var name = btn.getAttribute("data-username");
        var action = btn.getAttribute("data-action");
        window.confirmAction("Are you sure you want to " + action + " user '" + name + "'?", function () {
          window.apiFetch(url, {method: "POST", body: JSON.stringify({})})
            .then(function (payload) {
              window.showToast("Done", payload.message || "Updated.", "success");
              setTimeout(function () { window.location.reload(); }, 600);
            })
            .catch(function () { /* toast already shown */ });
        });
      });
    });
    // Form loading state: prevent double-submit, show Saving…
    document.querySelectorAll(".js-loading-form").forEach(function (form) {
      form.addEventListener("submit", function () {
        var btn = form.querySelector(".js-submit-btn");
        if (btn) {
          btn.disabled = true;
          btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving…';
        }
      });
    });
  });
})();
