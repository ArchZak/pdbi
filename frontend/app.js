import {api, initializeAccount} from "/account.js";
const $ = id => document.getElementById(id);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
let submission, active;
const openKey = "pdbi-open";
const linked = new URLSearchParams(location.search).get("run");
if (linked) {
  // Notification emails link to /?run=<id>; keep it across the sign-in redirect.
  if (/^[0-9a-f-]{36}$/.test(linked)) sessionStorage.setItem(openKey, linked);
  history.replaceState(null, "", "/");
}
function message(id, text, error = false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", error);
}
function fields() {return {organism: Number($("organism").value), motif: $("motif").value, protein_name: $("protein_name").value};}
function fill(query) {
  $("organism").value = query.organism;
  $("motif").value = query.motif || "";
  $("protein_name").value = query.protein_name || "";
}
let wizardHistory = [];
$("reset-wizard").onclick = () => {
  wizardHistory = [];
  $("prompt").value = "";
  message("draft-msg", "");
  $("prompt").focus();
};
$("wizard").onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    $("reset-wizard").disabled = true;
    const text = $("prompt").value;
    const draft = await api("/api/wizard/draft", "POST", {text, history: wizardHistory});
    if (draft.clarification) {
      wizardHistory.push({text, clarification: draft.clarification});
      wizardHistory = wizardHistory.slice(-6);
      $("prompt").value = "";
      $("prompt").focus();
      return message("draft-msg", draft.clarification);
    }
    wizardHistory = [];
    fill((await api("/api/query/validate", "POST", draft)).query);
    message("draft-msg", "Draft ready. Review the fields below.");
    $("organism").focus();
  } catch (err) {message("draft-msg", err.message, true);}
  finally {button.disabled = false; $("reset-wizard").disabled = false;}
};

const statusLabels = {complete: "Complete", needs_resume: "Needs resume", running: "Running", stopped: "Stopped"};

function render(run) {
  $("status").textContent = statusLabels[run.status] || run.status;
  $("detail").textContent = ["Taxon " + run.query.organism, run.query.protein_name && "Name " + run.query.protein_name,
    run.query.motif && "Motif " + run.query.motif].filter(Boolean).join(" · ");
  for (const name of ["uniprot", "pdb"]) {
    const src = run.sources[name];
    $(name).textContent = src
      ? src.pages_completed + " pages · " + (src.complete ? "Complete" : src.paused ? "Paused" : "In progress")
      : "Waiting";
  }
  $("stop").hidden = run.status !== "running";
  $("resume").hidden = !run.can_resume;
  for (const button of document.querySelectorAll("[data-format]")) {
    const partial = button.dataset.format === "parquet" && run.can_download_partial;
    button.dataset.available = String(Boolean(run.can_download || partial));
    button.disabled = button.dataset.available !== "true" || button.dataset.busy === "true";
    if (button.dataset.format === "parquet") {
      button.textContent = partial ? "Download partial Parquet" : "Download Parquet";
    }
  }
}

function resetRunPanel() {
  $("status").textContent = "Loading";
  $("uniprot").textContent = "Waiting";
  $("pdb").textContent = "Waiting";
  $("stop").hidden = true;
  $("resume").hidden = true;
  for (const button of document.querySelectorAll("[data-format]")) {
    button.dataset.available = "false";
    button.disabled = true;
  }
  message("download-msg", "");
}


async function watch(path) {
  while (active === path) {
    const run = await api(path);
    if (active !== path) return;
    render(run);
    if (run.can_download || run.can_resume) return;
    await wait(1000);
  }
}
$("manual").onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const raw = fields();
    const query = (await api("/api/query/validate", "POST", raw)).query;
    if (raw.motif !== (query.motif || "") || raw.protein_name !== (query.protein_name || "")) {
      fill(query);
      return message("run-msg", "Query normalized. Review it and click Run query to confirm.");
    }
    const signature = JSON.stringify(query);
    if (submission?.signature !== signature) submission = {signature, key: crypto.randomUUID()};
    const result = await api("/api/query", "POST", query, {"Idempotency-Key": submission.key});
    submission = undefined;
    active = result.status_url;
    resetRunPanel();
    message("run-msg", "Query submitted.");
    await watch(active);
    await loadHistory();
  } catch (err) {message("run-msg", err.message, true);}
  finally {button.disabled = false;}
};
$("resume").onclick = async () => {
  const path = active;
  try {
    render(await api(path + "/resume", "POST"));
    message("run-msg", "");
    await watch(path);
    await loadHistory();
  } catch (err) {message("run-msg", err.message, true);}
};
$("stop").onclick = async () => {
  const path = active;
  const button = $("stop");
  button.disabled = true;
  try {
    const run = await api(path + "/stop", "POST");
    if (active === path) {
      render(run);
      message("run-msg", "Run stopped. Select Resume run to continue it.");
    }
    await loadHistory();
  } catch (err) {message("run-msg", err.message, true);}
  finally {button.disabled = false;}
};
for (const btn of document.querySelectorAll("[data-format]")) {
  btn.onclick = async () => {
    const path = active;
    const url = path + "/download?format=" + btn.dataset.format;
    const label = btn.textContent;
    btn.dataset.busy = "true";
    btn.disabled = true;
    try {
      let result = await api(url, "POST");
      while (result.status === "preparing" && active === path) {
        message("download-msg", result.poll_url ? "Preparing partial Parquet…" : "Preparing CSV…");
        await wait(result.poll_url ? 1500 : 400);
        result = await api(result.poll_url || url);
      }
      if (active !== path) return;
      if (result.status !== "ready") throw new Error("Export could not finish. Select " + label + " to retry.");
      const link = document.createElement("a");
      link.href = result.url; link.download = ""; link.click();
      message("download-msg", result.snapshot ? "Partial Parquet downloaded. Resume the run to collect more records." : "Download ready.");
    } catch (err) {message("download-msg", err.message, true);}
    finally {
      delete btn.dataset.busy;
      btn.disabled = btn.dataset.available !== "true";
    }
  };
}

async function openRun(runId) {
  active = "/api/query/" + runId;
  resetRunPanel();
  $("status").scrollIntoView({block:"center"});
  await watch(active);
}

function showNotify(state) {
  $("notify").hidden = !state.available && state.status === "off";
  $("notify-toggle").checked = state.status !== "off";
  message("notify-msg", {
    off: "",
    pending: "Confirm the subscription email sent to " + state.email + " (check spam too). Emails start after you confirm.",
    on: "Run emails go to " + state.email + "."
  }[state.status]);
}
async function loadNotify() {
  try {showNotify(await api("/api/notifications"));}
  catch (err) {$("notify").hidden = false; message("notify-msg", err.message, true);}
}
$("notify-toggle").onchange = async () => {
  const box = $("notify-toggle");
  box.disabled = true;
  try {showNotify(await api("/api/notifications", box.checked ? "POST" : "DELETE"));}
  catch (err) {box.checked = !box.checked; message("notify-msg", err.message, true);}
  finally {box.disabled = false;}
};

let nextCursor;
async function loadHistory(more = false) {
  try {
    const page = await api("/api/history" + (more && nextCursor ? "?cursor=" + encodeURIComponent(nextCursor) : ""));
    const list = $("history-items");
    if (!more) list.replaceChildren();
    for (const item of page.items) {
      const row = document.createElement("article");
      const title = document.createElement("strong");
      title.textContent = ["Taxon " + item.query.organism, item.query.protein_name,
        item.query.motif && "Motif " + item.query.motif].filter(Boolean).join(" · ");
      const info = document.createElement("p");
      info.textContent = new Date(item.submitted_ms).toLocaleString() + " · " + item.status.replaceAll("_", " ");
      row.append(title, info);
      for (const [label, action] of [
        ["Open", () => openRun(item.run_id)],
        ["Run again", () => {
          submission = undefined;
          fill(item.query);
          $("manual").scrollIntoView({block:"center"});
          message("run-msg", "Previous criteria loaded. Select Run query to start a new run.");
        }],
        ["Remove from history", async () => {
          await api("/api/history/" + item.run_id, "DELETE");
          await loadHistory();
        }]
      ]) {
        const button = document.createElement("button");
        button.textContent = label;
        button.onclick = async () => { try {await action();} catch (err) {message("history-msg", err.message, true);} };
        row.append(button);
      }
      list.append(row);
    }
    nextCursor = page.next_cursor;
    $("more-history").hidden = !nextCursor;
    message("history-msg", list.childElementCount ? "" : "Your submitted queries will appear here.");
  } catch (err) {message("history-msg", err.message, true);}
}
$("refresh-history").onclick = () => loadHistory();
$("more-history").onclick = () => loadHistory(true);
initializeAccount().then(ready => {
  if (!ready) return;
  loadHistory();
  loadNotify();
  const pending = sessionStorage.getItem(openKey);
  sessionStorage.removeItem(openKey);
  if (pending) openRun(pending).catch(err => message("run-msg", err.message, true));
}).catch(err => {
  $("signin").hidden = false;
  message("login-msg", err.message, true);
});
