const JS_EN_TRANSLATIONS = {
  "Neue Datei ausgewählt. Bitte Dokument prüfen.": "New file selected. Please review the document.",
  "Bitte das ausgewählte Dokument zuerst prüfen.": "Please review the selected document first.",
  "Bitte zuerst ein Dokument auswählen.": "Please select a document first.",
  "Dokument wird lokal geprüft …": "Document is being reviewed locally …",
  "Die Dokumentprüfung ist fehlgeschlagen.": "The document review failed.",
  "OCR wurde nicht durchgeführt, weil das PDF mehr als 20 Seiten hat. Bitte die Angaben manuell ergänzen.": "OCR was not performed because the PDF has more than 20 pages. Please enter the details manually.",
  "Erfolgreich ausgelesen. Bitte die vorgeschlagenen Angaben prüfen.": "Successfully read. Please review the suggested details.",
  "Kein lesbarer Text erkannt. Du kannst die Vertragsdaten manuell eingeben.": "No readable text was recognized. You can enter the contract details manually.",
  "Police": "Policy",
  "Policen": "Policies",
  "gefunden": "found",
};

const t = (message) => {
  if (!message || document.body.dataset.language !== "en") return message;
  return JS_EN_TRANSLATIONS[message] || message;
};

const languageSelect = document.querySelector("[data-language-select]");
if (languageSelect) {
  languageSelect.addEventListener("change", () => languageSelect.form.submit());
}

document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) {
      event.preventDefault();
    }
  });
});

document.querySelectorAll(".provider-icon img").forEach((image) => {
  image.addEventListener("error", () => image.remove(), { once: true });
});

const policySearch = document.querySelector("#policy-search");
if (policySearch) {
  const policyRows = [...document.querySelectorAll("#policy-table tbody tr:not([data-policy-search-empty])")];
  const searchStatus = document.querySelector("#policy-search-status");
  const emptyRow = document.querySelector("[data-policy-search-empty]");
  const normalizeSearchText = (value) => value
    .toLocaleLowerCase("de-DE")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");

  policySearch.addEventListener("input", () => {
    const terms = normalizeSearchText(policySearch.value).trim().split(/\s+/).filter(Boolean);
    let visibleCount = 0;
    for (const row of policyRows) {
      const searchableText = normalizeSearchText(`${row.textContent} ${row.dataset.policySearch}`);
      const matches = terms.every((term) => searchableText.includes(term));
      row.hidden = !matches;
      if (matches) visibleCount += 1;
    }

    emptyRow.hidden = visibleCount !== 0;
    searchStatus.textContent = document.body.dataset.language === "en"
      ? `${visibleCount} ${visibleCount === 1 ? "policy" : "policies"} found`
      : `${visibleCount} ${visibleCount === 1 ? "Police" : "Policen"} gefunden`;
  });
}

const categorySelect = document.querySelector("[data-category-select]");
const customCategoryField = document.querySelector("[data-custom-category-field]");
if (categorySelect && customCategoryField) {
  const toggleCustomCategory = () => {
    customCategoryField.hidden = categorySelect.value !== "__custom__";
  };
  categorySelect.addEventListener("change", toggleCustomCategory);
  toggleCustomCategory();
}

document.querySelectorAll(".pending-review-form, .document-edit-form").forEach((form) => {
  const documentType = form.querySelector("[data-document-type]");
  const premiumAdjustment = form.querySelector("[data-premium-adjustment]");
  if (!documentType || !premiumAdjustment) return;
  const togglePremiumAdjustment = () => {
    premiumAdjustment.hidden = documentType.value !== "Neue Beitragsrechnung";
  };
  documentType.addEventListener("change", togglePremiumAdjustment);
  togglePremiumAdjustment();
});

const policyOcrButton = document.querySelector("#analyze-policy-document");
if (policyOcrButton) {
  const form = document.querySelector("#policy-form");
  const fileInput = document.querySelector("#new-policy-document");
  const status = document.querySelector("#policy-ocr-status");
  const statusMessage = status.querySelector(".ocr-status-message");
  const results = document.querySelector("#policy-ocr-results");
  const ocrFields = new Map();
  const initialValues = new Map(
    ["name", "provider", "provider_domain", "policy_number", "category", "premium_amount", "premium_frequency", "start_date", "end_date", "cancellation_notice_days"]
      .map((name) => [name, form.elements.namedItem(name).value]),
  );
  let analyzedFile = null;
  let manualFile = null;
  const setStatus = (state, message) => {
    status.dataset.state = state;
    statusMessage.textContent = t(message);
  };

  fileInput.addEventListener("change", () => {
    analyzedFile = null;
    manualFile = null;
    for (const [name, value] of ocrFields) {
      const field = form.elements.namedItem(name);
      if (field.value === value) field.value = initialValues.get(name);
    }
    ocrFields.clear();
    results.hidden = true;
    setStatus("", fileInput.files.length ? "Neue Datei ausgewählt. Bitte Dokument prüfen." : "");
  });

  form.addEventListener("submit", (event) => {
    if (fileInput.files.length && fileInput.files[0] !== analyzedFile && fileInput.files[0] !== manualFile) {
      event.preventDefault();
      setStatus("error", "Bitte das ausgewählte Dokument zuerst prüfen.");
    }
  });

  policyOcrButton.addEventListener("click", async () => {
    const file = fileInput.files[0];
    if (!file) {
      setStatus("error", "Bitte zuerst ein Dokument auswählen.");
      return;
    }

    analyzedFile = null;
    manualFile = null;
    policyOcrButton.disabled = true;
    setStatus("loading", "Dokument wird lokal geprüft …");
    const formData = new FormData();
    formData.append("csrf", form.elements.namedItem("csrf").value);
    formData.append("document", file);

    try {
      const response = await fetch(policyOcrButton.dataset.analyzeUrl, {
        method: "POST",
        body: formData,
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Die Dokumentprüfung ist fehlgeschlagen.");

      if (result.ocr_performed === false) {
        manualFile = file;
        form.elements.namedItem("document_type").value = result.document_type;
        form.elements.namedItem("document_summary").value = result.summary || "";
        form.elements.namedItem("document_date").value = result.document_date || "";
        results.hidden = false;
        setStatus("", "OCR wurde nicht durchgeführt, weil das PDF mehr als 20 Seiten hat. Bitte die Angaben manuell ergänzen.");
        return;
      }
      manualFile = null;

      for (const [name, value] of Object.entries(result.fields)) {
        const field = form.elements.namedItem(name);
        const previousSuggestion = ocrFields.get(name);
        if (field && value && (!field.value || field.value === previousSuggestion || field.value === initialValues.get(name))) {
          field.value = value;
          ocrFields.set(name, value);
        }
      }

      form.elements.namedItem("document_type").value = result.document_type;
      form.elements.namedItem("document_summary").value = result.summary;
      form.elements.namedItem("document_date").value = result.document_date;
      results.hidden = false;
      analyzedFile = file;
      setStatus(
        result.has_text ? "success" : "error",
        result.has_text
          ? "Erfolgreich ausgelesen. Bitte die vorgeschlagenen Angaben prüfen."
          : "Kein lesbarer Text erkannt. Du kannst die Vertragsdaten manuell eingeben.",
      );
    } catch (error) {
      analyzedFile = null;
      manualFile = null;
      setStatus("error", error.message || "Die Dokumentprüfung ist fehlgeschlagen.");
    } finally {
      policyOcrButton.disabled = false;
    }
  });
}
