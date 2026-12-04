function initAsignaturaDropzone() {
  const area = document.getElementById("asignatura-dropzone");
  const input = document.getElementById("archivos");

  if (!area || !input || !window.Dropzone || !window.DataTransfer) {
    return;
  }

  const dropzone = new window.Dropzone(area, {
    url: area.closest("form").action,
    clickable: "#asignatura-elegir-archivos",
    autoProcessQueue: false,
    acceptedFiles: ".json",
    maxFilesize: 1,
    addRemoveLinks: true,
    dictRemoveFile: "Quitar",
    dictInvalidFileType: "Selecciona un archivo .json.",
    dictFileTooBig: "El archivo supera 1 MiB.",
  });

  area.classList.add("dropzone");
  area.hidden = false;

  function syncInput() {
    const selection = new DataTransfer();

    for (const file of dropzone.getAcceptedFiles()) {
      selection.items.add(file);
    }

    input.files = selection.files;
  }

  dropzone.on("addedfile", () => queueMicrotask(syncInput));
  dropzone.on("removedfile", syncInput);

  input.addEventListener("change", () => {
    const selectedFiles = Array.from(input.files);

    dropzone.removeAllFiles();

    for (const file of selectedFiles) {
      dropzone.addFile(file);
    }

    syncInput();
  });
}

function initAsignaturaAuthors() {
  const authors = document.getElementById("asignatura-authors");
  const addButton = document.getElementById("asignatura-add-author");
  const template = document.getElementById("asignatura-author-template");

  if (!authors || !addButton || !template) {
    return;
  }

  let nextIndex = 0;

  for (const input of authors.querySelectorAll('input[name^="authors-"]')) {
    const match = input.name.match(/^authors-(\d+)-/);

    if (match) {
      nextIndex = Math.max(nextIndex, Number(match[1]) + 1);
    }
  }

  addButton.addEventListener("click", () => {
    const fragment = template.content.cloneNode(true);
    const index = nextIndex++;

    for (const input of fragment.querySelectorAll("input[data-author-field]")) {
      input.name = `authors-${index}-${input.dataset.authorField}`;
      input.id = input.name;
    }

    for (const label of fragment.querySelectorAll("label[data-author-field]")) {
      label.htmlFor = `authors-${index}-${label.dataset.authorField}`;
    }

    const nameInput = fragment.querySelector('input[data-author-field="name"]');
    authors.append(fragment);
    nameInput.focus();
  });

  authors.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove-author]");

    if (button) {
      button.closest("[data-author]").remove();
      addButton.focus();
    }
  });
}

function initAsignaturaUpload() {
  initAsignaturaAuthors();
  initAsignaturaDropzone();

  const alerta = document.getElementById("asignatura-alerta-errores");
  const cerrar = document.getElementById("asignatura-cerrar-errores");

  if (alerta && cerrar) {
    cerrar.addEventListener("click", () => {
      alerta.remove();
      document.getElementById("asignatura-elegir-archivos")?.focus();
    });
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initAsignaturaUpload);
} else {
  initAsignaturaUpload();
}
