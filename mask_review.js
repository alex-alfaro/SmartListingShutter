"use strict";

const criteria = ["garment", "edges", "background", "label"];
const criterionLabels = {
  garment: "Correct garment", edges: "Preserved edges and openings",
  background: "Removed hands and background", label: "Readable attached label",
};

function outcome(entry, alias, judgments) {
  if (entry.candidates[alias].status !== "ok") return "rework";
  const values = judgments[`${entry.id}/${alias}`]?.criteria || {};
  if (criteria.some(key => values[key] === "rework")) return "rework";
  if (criteria.every(key => values[key] === "pass" || (key === "label" && values[key] === "na"))) return "pass";
  return "pending";
}

function summarize(data, judgments) {
  return data.aliases.flatMap(alias => ["front", "label", "back"].map(position => {
    const entries = data.entries.filter(entry => entry.split === "held-out" && entry.position === position);
    const counts = { alias, position, pass: 0, rework: 0, pending: 0, technical: 0 };
    for (const entry of entries) {
      counts[outcome(entry, alias, judgments)]++;
      if (entry.candidates[alias].status !== "ok") counts.technical++;
    }
    return counts;
  }));
}

function validateReview(data, review) {
  if (review.schema_version !== 1 || review.review_id !== data.review_id) throw Error("This export belongs to a different review.");
  if (!review.judgments || typeof review.judgments !== "object" || Array.isArray(review.judgments)) throw Error("Invalid judgments.");
  const keys = new Set(data.entries.flatMap(entry => data.aliases.map(alias => `${entry.id}/${alias}`)));
  for (const [key, value] of Object.entries(review.judgments)) {
    if (!keys.has(key) || !value || typeof value.notes !== "string" || typeof value.representative !== "boolean" || !value.criteria) throw Error("Invalid judgment entry.");
    for (const [criterion, rating] of Object.entries(value.criteria)) {
      const allowed = criterion === "label" ? ["", "pass", "rework", "na"] : ["", "pass", "rework"];
      if (!criteria.includes(criterion) || !allowed.includes(rating)) throw Error("Invalid criterion rating.");
    }
  }
  if (!review.decision || !["pending", "pipeline", "combination", "trial"].includes(review.decision.kind)
      || typeof review.decision.owner !== "string" || typeof review.decision.rationale !== "string") throw Error("Invalid decision.");
  for (const position of ["all", "front", "label", "back"]) {
    if (!["", ...data.aliases].includes(review.decision[position])) throw Error("Invalid selected candidate.");
  }
  return review;
}

function startReview() {
  const data = JSON.parse(document.getElementById("data").textContent);
  const element = id => document.getElementById(id);
  const storageKey = `mask-review-${data.review_id}`;
  let review = { schema_version: 1, review_id: data.review_id, judgments: {},
    decision: { kind: "pending", owner: "", rationale: "", all: "", front: "", label: "", back: "" } };
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved) review = validateReview(data, JSON.parse(saved));
  } catch (error) {
    element("status").textContent = `Local save unavailable or invalid. Export regularly. ${error.message}`;
  }
  function save() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(review));
      element("status").textContent = "Saved in this browser. Export for a portable backup.";
    } catch {
      element("status").textContent = "Browser storage unavailable. Export before closing this page.";
    }
    renderSummary();
  }
  function zoom(url, background) {
    const dialog = element("zoom");
    dialog.querySelector("img").src = url;
    dialog.querySelector(".scroll").style.background = background;
    dialog.showModal();
  }
  element("close").onclick = () => element("zoom").close();
  function preview(url, label, background) {
    const container = document.createElement("div");
    const image = document.createElement("img");
    image.src = url;
    image.alt = label;
    image.style.background = background;
    image.tabIndex = 0;
    image.onclick = () => zoom(url, background);
    image.onkeydown = event => { if (event.key === "Enter") zoom(url, background); };
    const caption = document.createElement("small");
    caption.textContent = label;
    container.append(image, caption);
    return container;
  }
  function renderSummary() {
    const held = data.entries.filter(entry => entry.split === "held-out");
    element("counts").textContent = `${new Set(held.map(entry => entry.recording)).size} held-out garments · ${held.length} views · ${held.length * data.aliases.length} candidate/view pairs`;
    element("summary").replaceChildren();
    for (const row of summarize(data, review.judgments)) {
      const tr = document.createElement("tr");
      for (const value of [`${row.alias} / ${row.position}`, row.pass, row.rework, row.pending, row.technical]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.append(td);
      }
      element("summary").append(tr);
    }
    element("failures").replaceChildren();
    for (const entry of data.entries) for (const alias of data.aliases) {
      const judgment = review.judgments[`${entry.id}/${alias}`];
      if (!judgment?.representative && entry.candidates[alias].status === "ok") continue;
      const li = document.createElement("li");
      const fallback = entry.candidates[alias].status === "ok" ? "Marked by owner" : "Technical failure";
      li.textContent = `${entry.recording} / ${entry.position} / ${alias} (${entry.split}) — ${judgment?.notes || fallback}`;
      element("failures").append(li);
    }
  }
  function render() {
    const entry = data.entries.find(row => row.recording === element("garment").value && row.position === element("position").value);
    element("candidates").replaceChildren();
    if (!entry) return;
    element("heading").textContent = `${entry.recording} · ${entry.position} · ${entry.timestamp_seconds.toFixed(2)} s`;
    element("source").hidden = !entry.source;
    element("source").src = entry.source || "";
    element("source").onclick = () => zoom(entry.source, "white");
    element("source-error").textContent = entry.source_error || "";
    for (const alias of data.aliases) {
      const result = entry.candidates[alias];
      const key = `${entry.id}/${alias}`;
      const judgment = review.judgments[key] || { criteria: {}, notes: "", representative: false };
      const update = () => { review.judgments[key] = judgment; save(); };
      const article = document.createElement("article");
      const title = document.createElement("h2");
      title.textContent = `Candidate ${alias}`;
      article.append(title);
      if (result.status === "ok") {
        article.append(preview(result.mask, "Mask", "#222"));
        const previews = document.createElement("div");
        previews.className = "previews";
        previews.append(preview(result.cutout, "Light background", "#fff"), preview(result.cutout, "Dark background", "#171b20"));
        article.append(previews);
      } else {
        const failure = document.createElement("p");
        failure.className = "failure";
        failure.textContent = result.error;
        article.append(failure);
      }
      for (const criterion of criteria) {
        const label = document.createElement("label");
        label.textContent = criterionLabels[criterion];
        const select = document.createElement("select");
        const options = [["", "Unreviewed"], ["pass", "Pass"], ["rework", "Rework"]];
        if (criterion === "label") options.push(["na", "No readable attached label in source"]);
        for (const [value, text] of options) select.add(new Option(text, value));
        select.value = judgment.criteria[criterion] || "";
        select.disabled = result.status !== "ok";
        select.onchange = () => { judgment.criteria[criterion] = select.value; update(); };
        label.append(select);
        article.append(label);
      }
      const notesLabel = document.createElement("label");
      notesLabel.textContent = "Failure details / notes";
      const notes = document.createElement("textarea");
      notes.value = judgment.notes;
      notes.oninput = () => { judgment.notes = notes.value; update(); };
      notesLabel.append(notes);
      const representativeLabel = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = judgment.representative;
      checkbox.onchange = () => { judgment.representative = checkbox.checked; update(); };
      representativeLabel.append(checkbox, " Include as representative failure");
      article.append(notesLabel, representativeLabel);
      element("candidates").append(article);
    }
    renderSummary();
  }
  function loadGarments() {
    element("garment").replaceChildren();
    const names = new Set(data.entries.filter(entry => entry.split === element("split").value).map(entry => entry.recording));
    for (const name of names) element("garment").add(new Option(name, name));
    render();
  }
  element("split").onchange = loadGarments;
  element("garment").onchange = render;
  element("position").onchange = render;
  for (const [id, step] of [["previous", -1], ["next", 1]]) element(id).onclick = () => {
    const select = element("garment");
    select.selectedIndex = Math.max(0, Math.min(select.options.length - 1, select.selectedIndex + step));
    render();
  };
  function renderDecision() {
    element("owner").value = review.decision.owner;
    element("decision").value = review.decision.kind;
    element("rationale").value = review.decision.rationale;
    element("choices").replaceChildren();
    const positions = review.decision.kind === "pipeline" ? ["all"] : review.decision.kind === "combination" ? ["front", "label", "back"] : [];
    for (const position of positions) {
      const label = document.createElement("label");
      label.textContent = position === "all" ? "All positions" : position;
      const select = document.createElement("select");
      select.add(new Option("Choose candidate", ""));
      for (const alias of data.aliases) select.add(new Option(alias, alias));
      select.value = review.decision[position];
      select.onchange = () => { review.decision[position] = select.value; save(); };
      label.append(select);
      element("choices").append(label);
    }
  }
  element("owner").oninput = () => { review.decision.owner = element("owner").value; save(); };
  element("rationale").oninput = () => { review.decision.rationale = element("rationale").value; save(); };
  element("decision").onchange = () => { review.decision.kind = element("decision").value; renderDecision(); save(); };
  element("export").onclick = () => {
    const exported = { ...review, exported_at: new Date().toISOString(), held_out_summary: summarize(data, review.judgments) };
    const url = URL.createObjectURL(new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "mask-review-judgments.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  element("import").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      const imported = validateReview(data, JSON.parse(await file.text()));
      review = imported;
      save(); renderDecision(); render();
    } catch (error) { element("status").textContent = `Restore failed. ${error.message}`; }
    event.target.value = "";
  };
  renderDecision();
  loadGarments();
}

if (typeof module !== "undefined") module.exports = { outcome, summarize, validateReview };
if (typeof document !== "undefined") startReview();
