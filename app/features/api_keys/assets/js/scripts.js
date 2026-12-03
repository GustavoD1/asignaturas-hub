document.addEventListener("DOMContentLoaded", () => {
  const manager = document.getElementById("api-key-manager");

  if (!manager) {
    return;
  }

  const apiUrl = manager.dataset.apiUrl;

  const form = document.getElementById("api-key-form");
  const createButton = document.getElementById("api-key-create");
  const rows = document.getElementById("api-key-rows");

  const feedback = document.getElementById("api-key-feedback");
  const secretBox = document.getElementById("api-key-secret-box");
  const secretValue = document.getElementById("api-key-secret");
  const copyButton = document.getElementById("api-key-copy");
  const revokeDialog = document.getElementById("api-key-revoke-dialog");

  let pendingRevokeButton = null;

  let csrfToken = null;

  function showMessage(message, isError = false) {
    feedback.textContent = message;
    feedback.className = `alert mt-3 alert-${isError ? "danger" : "success"}`;
  }

  function hideSecret() {
    secretValue.textContent = "";
    secretBox.classList.add("d-none");
  }

  async function requestJson(url, options = {}) {
    const response = await fetch(url, {
      credentials: "same-origin",
      cache: "no-store",
      ...options,
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(data.error || `HTTP error ${response.status}`);
    }

    return data;
  }

  function createCell(value) {
    const cell = document.createElement("td");
    cell.textContent = value;
    return cell;
  }

  function renderKeys(keys) {
    rows.replaceChildren();

    if (keys.length === 0) {
      const row = document.createElement("tr");
      const cell = createCell("No API keys created yet.");

      cell.colSpan = 5;
      row.appendChild(cell);
      rows.appendChild(row);
      return;
    }

    for (const key of keys) {
      const row = document.createElement("tr");

      row.appendChild(createCell(key.name));
      row.appendChild(createCell(key.scopes.join(", ")));
      row.appendChild(createCell(key.created_at.replace("T", " ")));
      row.appendChild(createCell(key.revoked_at ? "Revoked" : "Active"));

      const actionCell = document.createElement("td");

      if (!key.revoked_at) {
        const button = document.createElement("button");

        button.type = "button";
        button.className = "btn btn-sm btn-danger";
        button.textContent = "Revoke";
        button.dataset.keyId = key.id;

        actionCell.appendChild(button);
      } else {
        actionCell.textContent = "—";
      }

      row.appendChild(actionCell);
      rows.appendChild(row);
    }
  }

  async function loadKeys() {
    const data = await requestJson(apiUrl);

    csrfToken = data.csrf_token;
    renderKeys(data.api_keys);

    createButton.disabled = false;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();

    if (!csrfToken) {
      showMessage("Unable to create the key. CSRF token unavailable.", true);
      return;
    }

    const name = document.getElementById("api-key-name").value.trim();

    const scopes = Array.from(
      form.querySelectorAll('input[name="api-key-scope"]:checked'),
    ).map((input) => input.value);

    createButton.disabled = true;
    hideSecret();

    try {
      const data = await requestJson(apiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify({ name, scopes }),
      });

      secretValue.textContent = data.key;
      secretBox.classList.remove("d-none");

      form.reset();

      await loadKeys();

      showMessage("API key created successfully.");
    } catch (error) {
      showMessage(error.message, true);
    } finally {
      createButton.disabled = !csrfToken;
    }
  });

  // Open the confirmation dialog when the user clicks Revoke.
  rows.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-key-id]");

    if (!button || revokeDialog.open) {
      return;
    }

    pendingRevokeButton = button;
    revokeDialog.returnValue = "cancel";
    revokeDialog.showModal();
  });

  // Revoke the key only if the user confirms the action.
  revokeDialog.addEventListener("close", async () => {
    const button = pendingRevokeButton;
    pendingRevokeButton = null;

    if (revokeDialog.returnValue !== "confirm" || !button) {
      return;
    }

    button.disabled = true;

    try {
      await requestJson(`${apiUrl}/${button.dataset.keyId}/revoke`, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
        },
      });

      await loadKeys();

      showMessage("API key revoked successfully.");
    } catch (error) {
      showMessage(error.message, true);
      button.disabled = false;
    }
  });

  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(secretValue.textContent);
      showMessage("API key copied to clipboard.");
    } catch {
      showMessage("Unable to copy the key automatically.", true);
    }
  });

  loadKeys().catch((error) => {
    showMessage(`Unable to load API keys: ${error.message}`, true);
  });
});
