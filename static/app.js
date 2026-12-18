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
  const setStatus = (state, message) => {
    status.dataset.state = state;
    statusMessage.textContent = message;
  };

  fileInput.addEventListener("change", () => {
    analyzedFile = null;
    for (const [name, value] of ocrFields) {
      const field = form.elements.namedItem(name);
      if (field.value === value) field.value = initialValues.get(name);
    }
    ocrFields.clear();
    results.hidden = true;
    setStatus("", fileInput.files.length ? "Neue Datei ausgewählt. Bitte OCR-Auswertung starten." : "");
  });

  form.addEventListener("submit", (event) => {
    if (fileInput.files.length && fileInput.files[0] !== analyzedFile) {
      event.preventDefault();
      setStatus("error", "Bitte die ausgewählte Datei zuerst per OCR auslesen.");
    }
  });

  policyOcrButton.addEventListener("click", async () => {
    const file = fileInput.files[0];
    if (!file) {
      setStatus("error", "Bitte zuerst ein Dokument auswählen.");
      return;
    }

    policyOcrButton.disabled = true;
    setStatus("loading", "Dokument wird lokal ausgewertet …");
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
      if (!response.ok) throw new Error(result.detail || "Die OCR-Auswertung ist fehlgeschlagen.");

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
      setStatus("error", error.message || "Die OCR-Auswertung ist fehlgeschlagen.");
    } finally {
      policyOcrButton.disabled = false;
    }
  });
}
