const form = document.getElementById("search-form");
const queryInput = document.getElementById("query");
const statusEl = document.getElementById("status");
const resultsEl = document.getElementById("results");

function escapeHtml(value) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderResults(payload) {
  const results = payload.results || [];

  if (results.length === 0) {
    statusEl.textContent = "No close lines found.";
    resultsEl.innerHTML = "";
    return;
  }

  statusEl.textContent = `Showing ${results.length} top result(s) from ${payload.total_candidates} candidate(s).`;

  resultsEl.innerHTML = results
    .map((item) => {
      const poet = escapeHtml(item.poet || "Unknown poet");
      const poem = escapeHtml(item.poem || "Unknown poem");
      const verse = escapeHtml(item.verse || "");
      const score = Number(item.closeness || 0).toFixed(2);
      const exact = item.exact ? '<span class="exact">EXACT MATCH</span>' : "";

      return `
        <article class="card">
          <div class="card-top">
            <div>
              <div class="meta">${poet} / ${poem}</div>
              ${exact}
            </div>
            <div class="score">Closeness: ${score}%</div>
          </div>
          <p class="verse">${verse}</p>
        </article>
      `;
    })
    .join("");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    statusEl.textContent = "Enter a line first.";
    return;
  }

  statusEl.textContent = "Searching...";
  resultsEl.innerHTML = "";

  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(query)}&limit=10`);
    const payload = await response.json();

    if (!response.ok) {
      statusEl.textContent = payload.error || "Search failed.";
      return;
    }

    renderResults(payload);
  } catch (_err) {
    statusEl.textContent = "Request failed. Check server logs.";
  }
});
