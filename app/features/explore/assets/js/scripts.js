// The whole file is inert outside /explore: the asset registry serves it on
// every page, so each entry point checks for the search form first.
function on_explore_page() {
  return document.getElementById("filters") !== null;
}

document.addEventListener("DOMContentLoaded", () => {
  if (!on_explore_page()) return;
  send_query();
});

function send_query() {
  console.log("send query...");

  document.getElementById("results").innerHTML = "";
  document.getElementById("results_not_found").style.display = "none";
  console.log("hide not found icon");

  const filters = document.querySelectorAll(
    '#filters input, #filters select, #filters [type="radio"]',
  );

  // Sequencing guard: each new query supersedes the previous one, so the
  // in-flight request is aborted before a new one starts. Only the latest
  // response can repaint the result list.
  let inFlightController = null;

  filters.forEach((filter) => {
    // Selects and radios do not fire "input" on every browser (Chrome only
    // fires "change" for a programmatic option click), so both events run
    // the search. When a control fires both, the abort guard collapses
    // them into a single repaint.
    ["input", "change"].forEach((eventType) =>
      filter.addEventListener(eventType, () => {
        const csrfToken = document.getElementById("csrf_token").value;

        const searchCriteria = {
          csrf_token: csrfToken,
          query: document.querySelector("#query").value,
          publication_type: document.querySelector("#publication_type").value,
          sorting: document.querySelector('[name="sorting"]:checked').value,
        };

        console.log(document.querySelector("#publication_type").value);

        if (inFlightController !== null) {
          inFlightController.abort();
        }
        inFlightController = new AbortController();

        fetch("/explore", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(searchCriteria),
          signal: inFlightController.signal,
        })
          .then((response) => response.json())
          .then((data) => {
            console.log(data);
            document.getElementById("results").innerHTML = "";

            // results counter
            const resultCount = data.length;
            const resultText = resultCount === 1 ? "dataset" : "datasets";
            document.getElementById("results_number").textContent =
              `${resultCount} ${resultText} found`;

            if (resultCount === 0) {
              console.log("show not found icon");
              document.getElementById("results_not_found").style.display =
                "block";
            } else {
              document.getElementById("results_not_found").style.display =
                "none";
            }

            data.forEach((dataset) => {
              document
                .getElementById("results")
                .appendChild(buildDatasetCard(dataset));
            });
          })
          .catch((error) => {
            // Aborted requests are superseded queries, not failures.
            if (error.name !== "AbortError") {
              throw error;
            }
          });
      }),
    );
  });
}

// Validate the protocol using the same base URL as the browser's links.
function safeDatasetUrl(value) {
  if (typeof value !== "string" || !value.trim()) return null;

  try {
    const url = new URL(value, document.baseURI);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;

    // Preserve root-relative links used by the existing UI and tests.
    if (
      value.startsWith("/") &&
      !url.pathname.startsWith("//") &&
      url.origin === window.location.origin
    ) {
      return url.pathname + url.search + url.hash;
    }
    return url.href;
  } catch {
    return null;
  }
}

function buildDatasetCard(dataset) {
  const card = document.createElement("div");
  card.className = "col-12";

  // Static markup only: never interpolate dataset metadata into HTML.
  card.innerHTML = `
    <div class="card">
      <div class="card-body">
        <div class="d-flex align-items-center justify-content-between">
          <h3 class="dataset-title"></h3>
          <div class="dataset-publication"></div>
        </div>
        <p class="text-secondary dataset-date"></p>
        <div class="row mb-2">
          <div class="col-md-4 col-12"><span class="text-secondary">Description</span></div>
          <div class="col-md-8 col-12"><p class="card-text dataset-description"></p></div>
        </div>
        <div class="row mb-2">
          <div class="col-md-4 col-12"><span class="text-secondary">Authors</span></div>
          <div class="col-md-8 col-12 dataset-authors"></div>
        </div>
        <div class="row mb-2">
          <div class="col-md-4 col-12"><span class="text-secondary">Tags</span></div>
          <div class="col-md-8 col-12 dataset-tags"></div>
        </div>
        <div class="row">
          <div class="col-md-4 col-12"></div>
          <div class="col-md-8 col-12 dataset-actions"></div>
        </div>
      </div>
    </div>
  `;

  const detailUrl = safeDatasetUrl(dataset.url);
  const downloadUrl = safeDatasetUrl(dataset.download);
  const title = card.querySelector(".dataset-title");

  if (detailUrl) {
    const link = document.createElement("a");
    link.href = detailUrl;
    link.textContent = dataset.title ?? "";
    title.appendChild(link);
  } else {
    title.textContent = dataset.title ?? "";
  }

  const publicationType = dataset.publication_type ?? "";
  const publicationBadge = document.createElement("span");
  publicationBadge.className = "badge bg-primary";
  publicationBadge.style.cursor = "pointer";
  publicationBadge.textContent = publicationType;
  publicationBadge.addEventListener("click", () => {
    set_publication_type_as_query(publicationType);
  });
  card.querySelector(".dataset-publication").appendChild(publicationBadge);

  card.querySelector(".dataset-date").textContent = formatDate(
    dataset.created_at,
  );
  card.querySelector(".dataset-description").textContent =
    dataset.description ?? "";

  const authorsContainer = card.querySelector(".dataset-authors");
  (dataset.authors ?? []).forEach((author) => {
    const paragraph = document.createElement("p");
    paragraph.className = "p-0 m-0";
    let authorText = author.name ?? "";
    if (author.affiliation) authorText += ` (${author.affiliation})`;
    if (author.orcid) authorText += ` (${author.orcid})`;
    paragraph.textContent = authorText;
    authorsContainer.appendChild(paragraph);
  });

  const tagsContainer = card.querySelector(".dataset-tags");
  (dataset.tags ?? []).forEach((tag) => {
    const badge = document.createElement("span");
    badge.className = "badge bg-primary me-1";
    badge.style.cursor = "pointer";
    badge.textContent = tag;
    badge.addEventListener("click", () => set_tag_as_query(tag));
    tagsContainer.appendChild(badge);
  });

  const actionsContainer = card.querySelector(".dataset-actions");
  function appendAction(url, text) {
    const link = document.createElement("a");
    link.href = url;
    link.className = "btn btn-outline-primary btn-sm me-1";
    link.style.borderRadius = "5px";
    link.textContent = text;
    actionsContainer.appendChild(link);
  }

  if (detailUrl) appendAction(detailUrl, "View dataset");
  if (downloadUrl) {
    appendAction(
      downloadUrl,
      `Download (${dataset.total_size_in_human_format ?? ""})`,
    );
  }
  if (!detailUrl && !downloadUrl) {
    const message = document.createElement("span");
    message.className = "text-secondary small";
    message.textContent = "Public details and downloads are not available yet.";
    actionsContainer.appendChild(message);
  }
  return card;
}

function formatDate(dateString) {
  const options = {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "numeric",
    minute: "numeric",
  };
  const date = new Date(dateString);
  return date.toLocaleString("en-US", options);
}

function set_tag_as_query(tagName) {
  const queryInput = document.getElementById("query");
  queryInput.value = tagName.trim();
  queryInput.dispatchEvent(new Event("input", { bubbles: true }));
}

function set_publication_type_as_query(publicationType) {
  const publicationTypeSelect = document.getElementById("publication_type");
  for (let i = 0; i < publicationTypeSelect.options.length; i++) {
    if (publicationTypeSelect.options[i].text === publicationType.trim()) {
      // Set the value of the select to the value of the matching option
      publicationTypeSelect.value = publicationTypeSelect.options[i].value;
      break;
    }
  }
  publicationTypeSelect.dispatchEvent(new Event("input", { bubbles: true }));
}

// Guarded: the asset registry serves every feature's script on every page, so
// this file also loads where the explore form does not exist.
if (document.getElementById("clear-filters")) {
  document
    .getElementById("clear-filters")
    .addEventListener("click", clearFilters);
}

function clearFilters() {
  // Reset the search query
  let queryInput = document.querySelector("#query");
  queryInput.value = "";
  // queryInput.dispatchEvent(new Event('input', {bubbles: true}));

  // Reset the publication type to its default value
  let publicationTypeSelect = document.querySelector("#publication_type");
  publicationTypeSelect.value = "any"; // replace "any" with whatever your default value is
  // publicationTypeSelect.dispatchEvent(new Event('input', {bubbles: true}));

  // Reset the sorting option
  let sortingOptions = document.querySelectorAll('[name="sorting"]');
  sortingOptions.forEach((option) => {
    option.checked = option.value == "newest"; // replace "default" with whatever your default value is
    // option.dispatchEvent(new Event('input', {bubbles: true}));
  });

  // Perform a new search with the reset filters
  queryInput.dispatchEvent(new Event("input", { bubbles: true }));
}

document.addEventListener("DOMContentLoaded", () => {
  if (!on_explore_page()) return;

  let urlParams = new URLSearchParams(window.location.search);
  let queryParam = urlParams.get("query");

  if (queryParam && queryParam.trim() !== "") {
    const queryInput = document.getElementById("query");
    queryInput.value = queryParam;
    queryInput.dispatchEvent(new Event("input", { bubbles: true }));
    console.log("throw event");
  } else {
    const queryInput = document.getElementById("query");
    queryInput.dispatchEvent(new Event("input", { bubbles: true }));
  }
});
