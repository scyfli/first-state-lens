// Search and filter one lawmaker's recorded votes. Nothing typed here leaves the browser.
(() => {
  const WORD = { Y: "Yes", N: "No", A: "Absent", NV: "Not voting", C: "Conflict" }, PAGE = 25;
  const day = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  const plain = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  document.querySelectorAll("[data-votes]").forEach(async (box) => {
    let data;
    try { const r = await fetch(box.dataset.votes); if (!r.ok) return; data = await r.json(); } catch { return; }
    const codes = data.votes[box.dataset.member];
    if (!codes) return;
    const find = box.querySelector(".find"), [text, dissent] = find.querySelectorAll("input"), pick = find.querySelector("select");
    const body = box.querySelector("tbody"), status = box.querySelector("[role=status]"), more = box.querySelector("button.more");
    const all = data.rolls.map((r, i) => ({ r, c: codes[i], k: plain(r[1] + " " + r[2]), n: plain(r[1]).replace(/ /g, "") })).filter((v) => v.c);
    let shown = PAGE;
    const cell = (tag, label, main, sub) => {
      const el = document.createElement(tag); if (label) el.dataset.k = label; else el.scope = "row";
      el.append(main);
      if (sub) { const s = document.createElement("span"); s.className = "sub"; s.textContent = sub; el.append(s); }
      return el;
    };
    const draw = () => {
      const q = plain(text.value), tight = q.replace(/ /g, ""), bill = /^[a-z]+\d+$/.test(tight);
      const hits = all.filter((v) => (!pick.value || v.c === pick.value) && (!dissent.checked || v.r[5] > 0)
        && (!q || (bill ? v.n === tight || v.n.endsWith("for" + tight) || v.n.startsWith(tight + "w") : q.split(" ").every((w) => v.k.includes(w)))));
      body.replaceChildren(...hits.slice(0, shown).map(({ r, c }) => {
        const tr = document.createElement("tr");
        let name = document.createTextNode(r[1] || "No bill number");
        if (r[6]) { const a = document.createElement("a"); a.href = "https://legis.delaware.gov/BillDetail?LegislationId=" + r[6]; a.rel = "noopener"; a.append(name); name = a; }
        const vote = cell("td", "Vote", WORD[c]); vote.className = "vote";
        tr.append(cell("th", "", name, r[2]), vote, cell("td", "Result", r[3] || "Not listed", r[4] + " yes, " + r[5] + " no"), cell("td", "Date", day(r[0])));
        return tr;
      }));
      more.hidden = hits.length <= shown;
      status.textContent = hits.length ? `Showing ${Math.min(shown, hits.length)} of ${hits.length.toLocaleString("en-US")} ${hits.length === 1 ? "vote" : "votes"}, newest first.` : "No votes match. Try a different word or bill number.";
    };
    const reset = () => { shown = PAGE; draw(); };
    text.addEventListener("input", reset); pick.addEventListener("change", reset); dissent.addEventListener("change", reset);
    more.addEventListener("click", () => { shown += PAGE; draw(); });
    find.hidden = false; more.hidden = all.length <= body.rows.length;
  });
})();
