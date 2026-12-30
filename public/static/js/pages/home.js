// Home: the two sections that depend on this browser's history.
import { api } from "../lib/api.js";
import { productsByIds, recent } from "../lib/lists.js";
import { $, productCard } from "../lib/ui.js";
import { syncMarks } from "../app.js";

(async () => {
  const ids = recent.ids();
  if (!ids.length) return;
  let viewed = [];
  try { viewed = await productsByIds(ids); } catch { return; }   // optional sections: stay hidden on failure
  if (!viewed.length) return;

  const section = $("[data-recent]");
  $("[data-recent-list]", section).innerHTML = viewed.map(productCard).join("");
  section.hidden = false;

  // Recommendations: more from the category viewed most often, minus what's already been seen.
  const tally = {};
  viewed.forEach((p) => { if (p.category_slug) tally[p.category_slug] = (tally[p.category_slug] || 0) + 1; });
  const top = Object.keys(tally).sort((a, b) => tally[b] - tally[a])[0];
  if (top) {
    try {
      const result = await api.get(`/api/catalog/products?category=${encodeURIComponent(top)}&sort=rating&per_page=12`);
      const seen = new Set(ids);
      const picks = result.items.filter((p) => !seen.has(p.id)).slice(0, 4);
      if (picks.length) {
        const rec = $("[data-recommended]");
        $("[data-recommended-list]", rec).innerHTML = picks.map(productCard).join("");
        rec.hidden = false;
      }
    } catch { /* optional */ }
  }
  syncMarks();
})();
