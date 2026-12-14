const $ = (id) => document.getElementById(id);
const db = JSON.parse($("data").textContent);
const { queries, reports, replay } = db;
const products = Object.create(null);
for (const [sku, [brand, variant, price]] of Object.entries(db.products)) {
  const [suffix, kind, color, dept, tag] = db.variants[variant];
  products[sku] = [brand + " " + suffix, price, kind, color, dept, tag];
}
delete db.products;
delete db.variants;
$("data").remove();
const ids = Object.keys(products),
  prompts = Object.keys(queries);
const html = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const title = {
  django: "Django",
  semantic: "Semantic",
  hybrid: "Hybrid",
  balanced: "Hybrid 50/50",
  adaptive: "Adaptive hybrid",
};
const names = { postgres: "PostgreSQL + pgvector", sqlite: "SQLite + FAISS" };
const groups = {
  sku: "SKU",
  name: "Full name",
  attribute: "Features",
  intent: "Use case",
  russian: "Russian",
};
const presets = [
  "Plum noise cancelling Headphones",
  "VX45925",
  "charge my mobile without a wall socket",
  "коврик для йоги",
];
const bag = new Map();
let current = presets[0],
  page = 0,
  serial = 0;
function card(sku, rank = 0, hit = false) {
  const [name, price, kind, color, dept, tag] = products[sku];
  return (
    '<button class="card ' +
    (rank < 2 ? "hero" : "") +
    '" data-product="' +
    sku +
    '">' +
    '<span class="photo" style="--tone:color-mix(in srgb,' +
    paint[color] +
    ' 23%,#faf9f7)">' +
    (rank === 1 ? '<span class="rank">#1</span>' : "") +
    art(kind, color) +
    (hit ? '<span class="yes" title="Matches the relevance label">✓</span>' : "") +
    '</span><span class="info"><b>' +
    html(name) +
    "</b><small>" +
    sku +
    " · " +
    html(tag) +
    '</small></span><span class="price">$' +
    price +
    "</span></button>"
  );
}
function shortcuts() {
  $("shortcuts").innerHTML =
    presets
      .map(
        (q, i) =>
          '<button data-ask="' +
          prompts.indexOf(q) +
          '" class="chip ' +
          (current === q ? "active" : "") +
          '">' +
          ["Features", "SKU", "Use case", "Russian"][i] +
          "</button>",
      )
      .join("") + '<button class="chip" id="questions">All 100 queries ↗</button>';
}
function render(query, response) {
  const relevant = queries[query]?.[1];
  const hybrid = { auto: "adaptive", 70: "hybrid", 50: "balanced" }[$("mix").value];
  const methods = ["django", "semantic", hybrid];
  const ranking = response[hybrid].ranking;
  const caption =
    ranking?.reason === "exact_sku"
      ? "Exact SKU"
      : ranking
        ? "Auto · " +
          Math.round(100 * ranking.semantic_weight) +
          " / " +
          Math.round(100 * ranking.keyword_weight)
        : "RRF · " + $("mix").selectedOptions[0].text;
  $("results").innerHTML = methods
    .map((key, i) => {
      const { ids: found, ms } = response[key],
        match = found.filter((id) => relevant?.includes(id)).length;
      const accent = ["#455573", "#5142d9", "#00725c"][i],
        wash = ["#eef2f8", "#f0efff", "#e3f6ee"][i];
      const label = !relevant
        ? found.length + " results"
        : match
          ? match + " of " + found.length + " relevant"
          : "No relevant hits";
      return (
        '<article class="column" style="--accent:' +
        accent +
        ";--wash:" +
        wash +
        '"><div class="mode"><i></i>' +
        (i === 2 ? "Hybrid" : title[key]) +
        '<span class="ms">' +
        ms.toFixed(1) +
        " ms</span></div>" +
        '<div class="caption"><span>' +
        ["All terms · icontains", "Vector similarity", caption][i] +
        '</span><span class="' +
        (relevant ? (match ? "match" : "miss") : "") +
        '">' +
        label +
        "</span></div>" +
        (found.length
          ? found.map((sku, index) => card(sku, index + 1, relevant?.includes(sku))).join("")
          : '<div class="empty"><b>No results</b>Try a shorter query or a product code.</div>') +
        (found.length > 3
          ? '<button class="more" data-more>Show all ' + found.length + "</button>"
          : "") +
        "</article>"
      );
    })
    .join("");
  $("note").textContent =
    (replay
      ? "Recorded results from round 1. Times show the median of five runs."
      : "Live times include query embedding and database access. The first request loads the model.") +
    (relevant
      ? " Green checks mark products that match the predefined relevance label."
      : " This query has no preassigned relevance labels.");
}
async function submitQuery(q) {
  const call = ++serial;
  current = q.trim();
  $("query").value = current;
  $("status").textContent = "";
  shortcuts();
  if (replay) {
    const found = reports[$("engine").value].answers[current];
    if (found) render(current, found);
    else {
      $("results").innerHTML = "";
      $("note").textContent = "";
      $("status").textContent =
        "This replay has 100 recorded queries. Choose one from the list or run the Django app for free text.";
    }
    return;
  }
  $("status").textContent = "Searching all three methods…";
  try {
    const request = await fetch(
      "/search/?" + new URLSearchParams({ q: current, mix: $("mix").value }),
    );
    if (call !== serial) return;
    if (!request.ok)
      throw new Error(
        request.status === 400
          ? "Use 1–20 words, up to 160 characters."
          : "Search failed. Check the index and server log.",
      );
    const result = await request.json();
    if (call !== serial) return;
    render(current, result);
    $("status").textContent = "";
  } catch (err) {
    if (call !== serial) return;
    $("results").innerHTML = "";
    $("note").textContent = "";
    $("status").textContent = err.message;
  }
}
function tab(key) {
  for (const section of document.querySelectorAll("main section"))
    section.hidden = section.id !== key;
  for (const btn of document.querySelectorAll("nav button"))
    btn.classList.toggle("selected", btn.dataset.tab === key);
  if (key === "browse") browse();
  window.scrollTo(0, 0);
}
let searchText;
function browse() {
  const q = $("filter").value.toLowerCase(),
    dept = $("department").value;
  if (q && !searchText) {
    searchText = ids.map((id) => [id, ...products[id]].join(" ").toLowerCase());
  }
  const subset =
    !dept && !q
      ? ids
      : ids.filter(
          (id, index) =>
            (!dept || products[id][4] === dept) && (!q || searchText[index].includes(q)),
        );
  const size = 20;
  $("items").innerHTML =
    subset
      .slice(page * size, (page + 1) * size)
      .map((id) => card(id))
      .join("") || "<p>No matching products.</p>";
  $("page").textContent = subset.length
    ? page * size +
      1 +
      "–" +
      Math.min(subset.length, (page + 1) * size) +
      " of " +
      subset.length.toLocaleString("en-US")
    : "0 products";
  $("prev").disabled = page === 0;
  $("next").disabled = (page + 1) * size >= subset.length;
}
function modal(markup) {
  $("contents").innerHTML = markup;
  if (!$("modal").open) $("modal").showModal();
  $("modal").scrollTop = 0;
}
function showBag() {
  let cost = 0,
    quantity = 0;
  const lines = Array.from(bag, ([sku, n]) => {
    const [name, price] = products[sku];
    cost += price * n;
    quantity += n;
    return (
      '<div class="entry"><span>' +
      n +
      " × " +
      html(name) +
      "</span><b>$" +
      price * n +
      '</b><button class="soft" data-remove="' +
      sku +
      '">−1</button></div>'
    );
  });
  $("quantity").textContent = quantity;
  modal(
    "<h2>Your bag</h2>" +
      (lines.join("") || "Your bag is empty.") +
      "<h2>Total $" +
      cost +
      "</h2><small>Demo only. No charges or orders.</small>",
  );
}
function allQuestions() {
  modal(
    '<h2>100 test queries</h2><input id="find" type="search" placeholder="Find a query" aria-label="Filter queries" style="width:100%;padding:10px">' +
      prompts
        .map(
          (q, i) =>
            '<button data-ask="' +
            i +
            '" class="choice"><small>' +
            groups[queries[q][0]] +
            "</small><br>" +
            html(q) +
            "</button>",
        )
        .join(""),
  );
  $("find").oninput = () =>
    document.querySelectorAll(".choice").forEach((el) => {
      el.hidden = !el.textContent.toLowerCase().includes($("find").value.toLowerCase());
      el.style.display = el.hidden ? "none" : "block";
    });
  $("find").focus();
}
function stats() {
  $("tables").innerHTML = Object.entries(reports)
    .map(
      ([key, { summary }]) =>
        "<h2>" +
        names[key] +
        '</h2><div class="table"><table><thead><tr><th>Method</th><th>p50, ms</th><th>p95, ms</th><th>MRR@10</th><th>nDCG@10</th><th>Hit@1</th><th>Hit@10</th></tr></thead><tbody>' +
        Object.entries(title)
          .map(([mode, name]) => {
            const v = summary[mode + ".all"];
            if (!v) return "";
            return (
              "<tr><td>" +
              (mode === "hybrid" ? "Hybrid 70/30" : name) +
              "</td><td>" +
              v.p50_ms.toFixed(2) +
              "</td><td>" +
              v.p95_ms.toFixed(2) +
              "</td><td>" +
              v.mrr10.toFixed(3) +
              "</td><td>" +
              v.ndcg10.toFixed(3) +
              "</td><td>" +
              Math.round(100 * v.hit1) +
              "%" +
              '</td><td style="--fill:' +
              100 * v.hit10 +
              '%">' +
              Math.round(v.hit10 * 100) +
              "%</td></tr>"
            );
          })
          .join("") +
        "</tbody></table></div>",
    )
    .join("");
}
document.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if (data.tab) tab(data.tab);
  if (data.ask !== undefined) {
    $("modal").close();
    submitQuery(prompts[data.ask]);
  }
  if (data.product) {
    const [name, price, kind, color, dept, tag] = products[data.product];
    modal(
      '<div class="photo" style="--tone:' +
        paint[color] +
        '44">' +
        art(kind, color) +
        "</div><h2>" +
        html(name) +
        "</h2><p>" +
        html(dept) +
        " · " +
        html(tag) +
        " · " +
        data.product +
        '</p><button class="primary" data-add="' +
        data.product +
        '">Add to bag · $' +
        price +
        "</button>",
    );
  }
  if (data.add) {
    bag.set(data.add, (bag.get(data.add) || 0) + 1);
    showBag();
  }
  if (data.remove) {
    const n = bag.get(data.remove);
    if (n > 1) bag.set(data.remove, n - 1);
    else bag.delete(data.remove);
    showBag();
  }
  if (data.more !== undefined) {
    const expanded = button.parentElement.classList.toggle("expanded");
    button.textContent = expanded ? "Show less" : "Show all";
  }
  if (button.id === "questions") allQuestions();
});
$("department").innerHTML += db.departments.map((s) => "<option>" + html(s) + "</option>").join("");
$("bag").onclick = showBag;
$("prev").onclick = () => {
  page--;
  browse();
  window.scrollTo(0, 0);
};
$("next").onclick = () => {
  page++;
  browse();
  window.scrollTo(0, 0);
};
$("filter").oninput = $("department").onchange = () => {
  page = 0;
  browse();
};
$("source").textContent = replay ? "Benchmark replay" : "Live store";
$("engine").value = replay ? "postgres" : db.backend;
$("engine").disabled = !replay;
$("engine").onchange = $("mix").onchange = () => submitQuery(current);
$("searchBox").onsubmit = (e) => {
  e.preventDefault();
  submitQuery($("query").value);
};
if (replay) {
  $("query").readOnly = true;
  $("query").onclick = allQuestions;
  $("searchButton").textContent = "Choose";
  $("searchBox").onsubmit = (e) => {
    e.preventDefault();
    allQuestions();
  };
}
stats();
submitQuery(current);
