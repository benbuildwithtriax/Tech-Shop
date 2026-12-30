// Listings work as plain links and forms. This adds: filters that apply
// as soon as they change, and the filter drawer on small screens.
import { $, $$ } from "../lib/ui.js";

const form = $("[data-filter-form]");
if (form) {
  const submit = () => {
    // Empty fields would only clutter the address.
    $$("input", form).forEach((input) => { if (input.value === "" && input.type !== "checkbox") input.disabled = true; });
    form.requestSubmit ? form.requestSubmit() : form.submit();
  };
  form.addEventListener("change", (event) => { if (event.target.matches('input[type="checkbox"], input[type="radio"]')) submit(); });
  form.addEventListener("submit", () => $$('input[type="number"], input[type="radio"]', form).forEach((input) => { if (input.value === "") input.disabled = true; }));
}

const sortForm = $("[data-sort-form]");
if (sortForm) sortForm.addEventListener("change", () => sortForm.submit());

// Small screens: the filter column becomes a drawer.
const panel = $("[data-filters]");
const scrim = $("[data-scrim]");
const opener = $("[data-filters-open]");
if (panel && opener) {
  const close = () => {
    panel.classList.remove("is-open");
    scrim.classList.remove("is-open"); scrim.hidden = true;
    document.documentElement.style.overflow = "";
    opener.setAttribute("aria-expanded", "false"); opener.focus();
  };
  opener.addEventListener("click", () => {
    panel.classList.add("is-open");
    scrim.hidden = false; requestAnimationFrame(() => scrim.classList.add("is-open"));
    document.documentElement.style.overflow = "hidden";
    opener.setAttribute("aria-expanded", "true");
    $("[data-filters-close]", panel).focus();
  });
  $$("[data-filters-close]", panel).forEach((btn) => btn.addEventListener("click", close));
  scrim.addEventListener("click", () => { if (panel.classList.contains("is-open")) close(); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && panel.classList.contains("is-open")) close(); });
}
