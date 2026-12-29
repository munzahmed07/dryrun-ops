const $ = (id) => document.getElementById(id);
const icons = {
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  users:
    "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M17 4q6 3 0 7 M18 15q4 1 4 6",
  check: "M4 12l5 5L20 6",
  history: "M3 11a9 9 0 1 1 2 7 M3 4v7h6 M12 7v5l3 2",
  shield: "M12 2l9 4v6q-1 7-9 10-8-3-9-10V6z M8 12l3 3 5-6",
  layers: "M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
  pulse: "M2 12h6l3-9 4 18 3-9h4",
  box: "M3 4h18v5H3z M5 9v11h14V9 M10 13h4",
  play: "M6 3v18l15-9z",
};
const icon = (k) =>
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  icons[k] +
  '"/></svg>';
const esc = (v) =>
  String(v)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const tag = (v, c = "") => '<span class="tag ' + c + '">' + esc(v) + "</span>";
const badge = (v) =>
  tag(
    v,
    ["applied", "passed", "low", "active"].includes(v)
      ? "green"
      : ["pending", "medium", "running"].includes(v)
        ? "amber"
        : ["critical", "high", "review", "interrupted"].includes(v)
          ? "red"
          : "",
  );
const card = (s) => '<section class="card">' + s + "</section>";
const row = (s, extra = "") => '<div class="row ' + extra + '">' + s + "</div>";
const grid = (s) => '<div class="grid">' + s + "</div>";
const stat = (title, v, sub, i, pct) =>
  '<div class="stat">' +
  row("<small>" + title + '</small><span class="push">' + icon(i) + "</span>") +
  '<div class="num">' +
  esc(v) +
  '</div><span class="muted">' +
  esc(sub) +
  "</span>" +
  (pct == null
    ? ""
    : '<div class="bar"><div style="width:' + pct + '%"></div></div>') +
  "</div>";
const btn = (v, a, c = "") =>
  '<button type="button" data-action="' +
  esc(a) +
  '" class="' +
  c +
  '">' +
  esc(v) +
  "</button>";
const table = (cols, rows) =>
  !rows.length
    ? '<div class="empty">No matching records</div>'
    : '<div class="scroll"><table><thead><tr>' +
      cols.map((c) => "<th>" + c + "</th>").join("") +
      "</tr></thead><tbody>" +
      rows
        .map(
          (r) => "<tr>" + r.map((v) => "<td>" + v + "</td>").join("") + "</tr>",
        )
        .join("") +
      "</tbody></table></div>";
const title = (h, p) => "<h1>" + h + "</h1><p>" + p + "</p>";
const stamp = (r) => new Date(Number(r.created) / 1e6).toLocaleString();
const details = (name, data) =>
  "<details><summary>" +
  esc(name) +
  "</summary><pre>" +
  esc(JSON.stringify(data, null, 2)) +
  "</pre></details>";
let user,
  report = null,
  view = 0,
  locked = false;
const operator = () => user.role === "OPERATOR";
let role = "OPERATOR",
  runs = [];
async function api(url, body) {
  if (url === "/runs") return { role, mode: "Offline rules", runs };
  if (url === "/customers") return directoryRows;
  if (url === "/cases") return fixtures.cases;
  if (url === "/evaluate") {
    const result = fixtures.suites[body.policy + body.suite];
    runs = [result, ...runs.filter((r) => r.id !== result.id)];
    return result;
  }
  if (url === "/plans") return proposeDemo(body);
  const [, , id, decision] = url.split("/");
  const r = runs.find((v) => v.id === id);
  if (!r) throw Error("Select a saved run.");
  if (decision) changeDemo(r, decision);
  return r;
}
async function busy(fn, msg = "Loading…") {
  if (locked) return;
  locked = true;
  $("notice").textContent = msg;
  try {
    await fn();
    $("notice").textContent = "";
  } catch (e) {
    $("notice").textContent = e.message;
  } finally {
    locked = false;
  }
}
async function refresh(id) {
  user = await api("/runs");
  const rid = id || user.runs[0]?.id;
  report = rid ? await api("/runs/" + rid) : null;
  await hydrate();
  draw();
}
function draw() {
  $("nav").innerHTML = tabs
    .map(
      ([i, v], n) =>
        '<button class="' +
        (view === n ? "active" : "") +
        '" data-action="view:' +
        n +
        '">' +
        icon(i) +
        v +
        "</button>",
    )
    .join("");
  $("top").innerHTML =
    "<b>" +
    tabs[view][1] +
    '</b><span class="sep">/</span> ' +
    esc(user.role.toLowerCase()) +
    '<span class="push"></span>' +
    '<a href="https://github.com/munzahmed07/dryrun-ops" style="color:var(--a);font-weight:600">View source ↗</a>' +
    btn("Reset demo", "reset", "link") +
    btn(
      operator() ? "Switch to reviewer" : "Switch to operator",
      "logout",
      "cta",
    );
  $("page").innerHTML = render();
}
function history(list) {
  return card(
    row(
      '<h2>Saved runs</h2><span class="push">' +
        tag(list.length + " total") +
        "</span>",
    ) +
      table(
        ["Run", "Created", "Summary", "Engine", "Status", ""],
        list.map((r) => [
          esc(r.id.slice(0, 7)),
          stamp(r),
          esc(r.summary),
          esc(r.model),
          badge(r.status),
          btn("Open →", "open:" + r.id, "link"),
        ]),
      ),
  );
}
function save(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("button")?.dataset.action;
  if (!a || locked) return;
  const [key, arg] = a.split(":");
  if (key === "reset") return location.reload();
  if (key === "logout") {
    role = operator() ? "REVIEWER" : "OPERATOR";
    view = 0;
    draft = null;
    return busy(() => refresh(report?.id));
  }
  if (key === "export")
    return save(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
      report.id + ".json",
    );
  if (key === "view") {
    view = Number(arg);
    draw();
    return;
  }
  if (key === "refresh") return busy(() => refresh(report?.id));
  if (key === "open")
    return busy(async () => {
      view = 0;
      await refresh(arg);
      $("result")?.scrollIntoView();
    });
  action(key, arg);
});
function init() {
  $("mark").innerHTML = icon(logo);
  busy(() => refresh());
}
const directoryRows = structuredClone(fixtures);
const today = new Date();
function cutoffDemo(months) {
  const last = new Date(
    Date.UTC(today.getUTCFullYear(), today.getUTCMonth() - months + 1, 0),
  );
  last.setUTCDate(Math.min(today.getUTCDate(), last.getUTCDate()));
  return last.toISOString().slice(0, 10);
}
directoryRows.forEach((c, i) => {
  c.purchased = cutoffDemo((i * 17) % 48);
});
const recordStep = (r, step, start) =>
  r.trace.push({
    step,
    actor: role,
    at: Date.now() / 1000,
    ms: Math.round((performance.now() - start) * 100) / 100,
  });
function proposeDemo(body) {
  const start = performance.now();
  let text = body.text.trim();
  if (body.draft) {
    if (!/^\d{1,2} (months?|years?)$/i.test(text))
      throw Error("Enter a duration such as 12 months.");
    text = original + " for " + text;
  }
  const t = text
    .toLowerCase()
    .replaceAll("’", "'")
    .replace(/[?.!]$/, "")
    .replace("the past year", "12 months");
  const match = t.match(
    /^(?:(?:can|could) you (?:please )?)?(archive|reactivate|restore|flag|categorize) (?:all )?(?:inactive )?customers(?: (?:inactive for|who haven't (?:bought anything|made a purchase|purchased) in(?: the last)?|for) (\d+) (months?|years?))?(?: as (vip|priority|standard))?$/,
  );
  if (!match)
    throw Error("Choose a sample action below and edit its inactivity period.");
  const op = match[1] === "restore" ? "reactivate" : match[1];
  if (!match[2])
    return {
      status: "clarify",
      draft: "duration",
      question: "How long have these customers been inactive? Try 12 months.",
    };
  const months = Number(match[2]) * (match[3].startsWith("year") ? 12 : 1);
  if (months < 1 || months > 60) throw Error("Use 1–60 months.");
  if ((op === "categorize") !== !!match[4])
    throw Error(
      "Use “as VIP”, “as standard” or “as priority” for categorization only.",
    );
  const [field, value, impact] = {
    archive: [
      "archived",
      true,
      "Hide active accounts while retaining their data.",
    ],
    reactivate: [
      "archived",
      false,
      "Return archived accounts to active searches.",
    ],
    flag: ["flagged", true, "Mark active accounts for review."],
    categorize: [
      "category",
      match[4],
      "Change the category on active accounts.",
    ],
  }[op];
  const before = cutoffDemo(months);
  const rows = structuredClone(
    directoryRows.filter(
      (c) =>
        c.purchased <= before &&
        c.archived === (op === "reactivate") &&
        c[field] !== value,
    ),
  );
  const n = rows.length;
  if (n > 250)
    throw Error("More than 250 matches. Increase the inactivity period.");
  const r = {
    id: crypto.randomUUID(),
    text,
    created: String(Date.now() * 1e6),
    status: n ? "pending" : "empty",
    summary:
      op[0].toUpperCase() +
      op.slice(1) +
      " · " +
      n +
      " matches · " +
      months +
      " months",
    trace: [],
    before,
    field,
    value,
    rows,
    impact,
    risk:
      n >= 100
        ? "high"
        : n && (n >= 25 || field === "archived")
          ? "medium"
          : "low",
    model: "Browser simulation",
    expires: Date.now() / 1000 + 86400,
  };
  recordStep(r, "Preview", start);
  runs.unshift(r);
  return r;
}
function changeDemo(r, decision) {
  const start = performance.now(),
    undo = decision === "rollback";
  if (role !== "REVIEWER" || r.status !== (undo ? "applied" : "pending"))
    throw Error("Review an eligible batch first.");
  if (decision !== "reject") {
    if (!undo && r.expires < Date.now() / 1000)
      throw Error("Expired. Preview again.");
    const changes = r.rows.map((row) => [
      directoryRows.find((c) => c.id === row.id),
      row,
    ]);
    if (
      changes.some(([c, row]) => !c || c.version !== row.version + Number(undo))
    )
      throw Error("The records changed. Create a new preview.");
    for (const [c, row] of changes) {
      c[r.field] = undo ? row[r.field] : r.value;
      c.version++;
    }
    r.verified = true;
  }
  r.status = undo ? "reversed" : decision === "reject" ? "rejected" : "applied";
  recordStep(r, decision, start);
}
const tabs = [
  ["grid", "Operations"],
  ["users", "Customers"],
  ["check", "Approval queue"],
  ["history", "Run history"],
];
const logo = "layers",
  subtitle =
    "Plan customer changes, inspect the impact and review each decision.";
let customers = [],
  draft = null,
  original = "",
  sample = 0;
const examples = [
  "Archive customers inactive for 12 months",
  "Reactivate customers inactive for 18 months",
  "Flag customers inactive for 24 months",
  "Categorize customers inactive for 36 months as VIP",
  "Archive inactive customers",
];
async function hydrate() {
  customers = await api("/customers");
}
function directory(filter = "all", q = "") {
  const rows = customers.filter(
    (c) =>
      (filter === "all" ||
        (filter === "flagged"
          ? c.flagged
          : filter === "active"
            ? !c.archived
            : c.archived)) &&
      c.name.toLowerCase().includes(q.toLowerCase()),
  );
  return table(
    ["Account", "Last purchase", "Status", "Category", "Review", "Version"],
    rows.map((c) => [
      esc(c.name),
      esc(c.purchased),
      badge(c.archived ? "archived" : "active"),
      esc(c.category),
      c.flagged ? tag("flagged", "amber") : "—",
      c.version,
    ]),
  );
}
const show = (field, v) =>
  field === "archived"
    ? v
      ? "Archived"
      : "Active"
    : field === "flagged"
      ? v
        ? "Flagged"
        : "Unflagged"
      : esc(v);
function review(r) {
  const undo = r.status === "reversed";
  const actions = !operator()
    ? r.status === "pending"
      ? btn("Reject", "reject", "danger") +
        btn("Approve batch", "approve", "cta")
      : r.status === "applied"
        ? btn("Rollback", "rollback", "danger")
        : ""
    : "";
  const buttons = row(
    '<h2 id="result">' +
      esc(r.summary) +
      "</h2>" +
      badge(r.status) +
      badge(r.risk + "") +
      '<span class="push"></span>' +
      btn("Export JSON", "export", "link") +
      actions,
  );
  const change = table(
    ["Customer", "Last purchase", "Snapshot version", "Before", "After"],
    r.rows.map((c) => [
      esc(c.name),
      esc(c.purchased),
      "v" + c.version,
      show(r.field, undo ? r.value : c[r.field]),
      show(r.field, undo ? c[r.field] : r.value),
    ]),
  );
  const meta =
    "<p>" +
    esc(r.text) +
    '</p><div class="notice"><b>Scope</b> · Last purchase on or before ' +
    esc(r.before) +
    " · " +
    esc(r.impact) +
    "</div>" +
    (r.explanation
      ? "<p><b>Model summary · advisory</b> " + esc(r.explanation) + "</p>"
      : "") +
    "<p>" +
    esc(r.model) +
    " · " +
    esc(r.id.slice(0, 7)) +
    " · " +
    (r.status === "pending"
      ? "Approval expires " + new Date(r.expires * 1000).toLocaleString()
      : r.verified
        ? "Demo change applied"
        : "No changes applied") +
    "</p>";
  return (
    card(buttons + meta + change) +
    card(
      "<h2>Audit trail</h2>" +
        row(
          r.trace
            .map((t) => tag(t.step + " · " + t.ms + " ms", "accent"))
            .join(" → "),
          "spaced",
        ),
    ) +
    details("Execution trace and evidence", r)
  );
}
function render() {
  const pending = user.runs.filter((r) => r.status === "pending");
  if (view === 1)
    return (
      title(
        "Customer directory",
        "Search the current database, including archived accounts.",
      ) +
      card(
        row(
          '<input id="search" placeholder="Search by customer name" aria-label="Search"><select id="filter" aria-label="Status"><option value="all">All accounts</option><option value="active">Active</option><option value="archived">Archived</option><option value="flagged">Flagged</option></select>',
        ) +
          '<div id="directory">' +
          directory() +
          "</div>",
      )
    );
  if (view === 2)
    return (
      title(
        "Approval queue",
        "Open a pending snapshot to inspect the full change. Only reviewers can approve or reject it.",
      ) + history(pending)
    );
  if (view === 3)
    return (
      title(
        "Run history",
        "Open a saved preview to view its evidence and export the audit record.",
      ) + history(user.runs)
    );
  const active = customers.filter((c) => !c.archived).length;
  const done = user.runs.filter((r) => r.status === "applied").length;
  const metrics = grid(
    stat(
      "Active accounts",
      active,
      customers.length - active + " archived",
      "users",
      (100 * active) / customers.length || 0,
    ) +
      stat("Awaiting review", pending.length, "Pending snapshots", "history") +
      stat(
        "Applied batches",
        done,
        user.runs.filter((r) => r.status === "reversed").length + " reversed",
        "check",
      ),
  );
  const composer = !operator()
    ? ""
    : card(
        row(
          "<h2>" +
            (draft ? "Complete your request" : "Plan a change") +
            '</h2><span class="push"></span>' +
            (!draft
              ? tag("Preview only", "green")
              : btn("Cancel", "cancel", "link")),
        ) +
          (draft
            ? "<p>" +
              esc(original) +
              '</p><div class="notice">' +
              esc(draft.question) +
              "</div>"
            : "") +
          '<form id="plan" class="row"><input aria-label="Request" id="request" maxlength="350" required value="' +
          (draft ? "" : esc(examples[sample])) +
          '" placeholder="12 months"><select aria-label="Planning engine" id="engine">' +
          (user.mode !== "Offline rules"
            ? '<option value="model">Model + policy</option>'
            : "") +
          '<option value="rules">Local rules</option></select><button class="cta" id="run">Preview changes →</button></form>' +
          (draft
            ? ""
            : row(
                [
                  "Archive",
                  "Reactivate",
                  "Flag",
                  "Categorize",
                  "Ask for duration",
                ]
                  .map((v, i) => btn(v, "example:" + i, "link"))
                  .join(""),
                "spaced",
              )),
      );
  return (
    title(
      operator() ? "Operations desk" : "Batch review",
      operator()
        ? "Browser simulation · Preview a change, then switch to reviewer to approve or reverse it. All 300 accounts are fictional."
        : "Demo reviewer · Approve, reject or roll back a batch. Changes stay in this tab.",
    ) +
    metrics +
    composer +
    (draft
      ? ""
      : report
        ? review(report)
        : card(
            '<div class="empty">No saved previews yet. Select a sample action and click Preview changes.</div>',
          ))
  );
}
document.addEventListener("input", (e) => {
  if (["search", "filter"].includes(e.target.id))
    $("directory").innerHTML = directory($("filter").value, $("search").value);
});
document.addEventListener("submit", (e) => {
  if (e.target.id !== "plan") return;
  e.preventDefault();
  const text = $("request").value;
  busy(async () => {
    const r = await api("/plans", {
      text,
      draft: draft?.draft,
      offline: $("engine").value === "rules",
    });
    if (r.status === "clarify") {
      original = text;
      draft = r;
      const engine = $("engine").value;
      draw();
      $("engine").value = engine;
      $("request").focus();
      return;
    }
    draft = null;
    await refresh(r.id);
  }, "Validating scope and preparing a read-only preview…");
});
function action(key, arg) {
  if (key === "cancel") {
    draft = null;
    draw();
    return;
  }
  if (key === "example") {
    sample = Number(arg);
    $("request").value = examples[sample];
    return;
  }
  if (
    ["approve", "reject", "rollback"].includes(key) &&
    confirm(key.toUpperCase() + " · " + report.summary + "?\n" + report.impact)
  ) {
    busy(async () => {
      const r = await api("/runs/" + report.id + "/" + key, {});
      await refresh(r.id);
    });
  }
}
init();
