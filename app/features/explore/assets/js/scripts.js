// The asset registry loads this script on every page.
document.addEventListener("DOMContentLoaded", () => {
  const filters = document.getElementById("filters");
  if (!filters) return;

  const query = document.getElementById("query");
  const results = document.getElementById("results");
  const counter = document.getElementById("results_number");
  const empty = document.getElementById("results_not_found");
  const errorMessage = document.getElementById("results_error");
  const publicationType = document.getElementById("publication_type");
  const tag = document.getElementById("tag-filter");
  const author = document.getElementById("author-filter");
  const from = document.getElementById("date-from");
  const through = document.getElementById("date-to");
  const dateCounts = document.getElementById("date-counts");

  const publicationLabels = new Map(
    Array.from(publicationType.options, (option) => [option.value, option.text]),
  );
  for (const option of publicationType.options) {
    option.dataset.label = publicationLabels.get(option.value);
  }

  let pending;
  async function search() {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    errorMessage.hidden = true;

    try {
      const response = await fetch("/explore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: request.signal,
        body: JSON.stringify({
          csrf_token: document.getElementById("csrf_token").value,
          query: query.value,
          sorting: document.querySelector('[name="sorting"]:checked').value,
          publication_type: publicationType.value,
          tags: tag.value ? [tag.value] : [],
          authors: author.value ? [author.value] : [],
          date_from: from.value,
          date_to: through.value,
          include_facets: true,
        }),
      });
      const data = await response.json();
      if (request.signal.aborted) return;
      if (!response.ok) throw new Error(data.error ?? "Could not load search results.");

      const datasets = Array.isArray(data) ? data : data.datasets;
      const count = datasets.length;
      counter.textContent = `${count} ${count === 1 ? "dataset" : "datasets"} found`;
      empty.style.display = count === 0 ? "block" : "none";
      const cards = document.createDocumentFragment();
      for (const dataset of datasets) cards.appendChild(buildDatasetCard(dataset));
      results.replaceChildren(cards);

      const facets = data.facets;
      renderValues(document.getElementById("tag-counts"), facets?.tags);
      renderValues(document.getElementById("author-counts"), facets?.authors);
      const publicationCounts = new Map(
        (facets?.publication_type ?? []).map(({ value, count }) => [value, count]),
      );
      for (const option of publicationType.options) {
        const label = publicationLabels.get(option.value);
        option.text = facets && option.value !== "any"
          ? `${label} (${publicationCounts.get(option.value) ?? 0})`
          : label;
      }

      dateCounts.replaceChildren(new Option("Choose a date", ""));
      for (const { value, count } of facets?.date ?? []) {
        dateCounts.add(new Option(`${value} (${count})`, value));
      }
      document.getElementById("date-facet").hidden = !facets?.date?.length;
    } catch (error) {
      if (!request.signal.aborted) {
        errorMessage.textContent = error.message;
        errorMessage.hidden = false;
      }
    }
  }

  for (const control of [query, publicationType, tag, author, from, through,
    ...filters.querySelectorAll('[name="sorting"]')]) {
    control.addEventListener("input", search);
    control.addEventListener("change", search);
  }
  dateCounts.addEventListener("change", () => {
    if (dateCounts.value) {
      from.value = through.value = dateCounts.value;
      search();
    }
  });
  document.getElementById("clear-filters").addEventListener("click", () => {
    query.value = tag.value = author.value = from.value = through.value = "";
    publicationType.value = "any";
    filters.querySelector('[name="sorting"][value="relevance"]').checked = true;
    search();
  });

  query.value = new URLSearchParams(location.search).get("query") ?? "";
  search();
});

function renderValues(datalist, values = []) {
  datalist.replaceChildren(...values.map(({ value, count }) => {
    const option = document.createElement("option");
    option.value = value;
    option.label = `${value} (${count})`;
    return option;
  }));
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
        <p class="dataset-highlight" hidden></p>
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

  const snippet = card.querySelector(".dataset-highlight");
  for (const part of dataset.highlight ?? []) {
    if (part.match) {
      const mark = document.createElement("mark");
      mark.textContent = part.text;
      snippet.appendChild(mark);
    } else {
      snippet.appendChild(document.createTextNode(part.text));
    }
  }
  snippet.hidden = !snippet.childNodes.length;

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
    if (publicationTypeSelect.options[i].dataset.label === publicationType.trim()) {
      // Set the value of the select to the value of the matching option
      publicationTypeSelect.value = publicationTypeSelect.options[i].value;
      break;
    }
  }
  publicationTypeSelect.dispatchEvent(new Event("input", { bubbles: true }));
}
