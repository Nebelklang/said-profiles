"use strict";

const data = window.SAID;
const page = document.body.dataset.page;
const root = document.body.dataset.root;
const lang = new URLSearchParams(location.search).get("lang") === "en" ? "en" : "de";
const words = data.i18n[lang];
const t = key => words[key] ?? key;
const label = (group, value) => words.enum[group]?.[value] ?? value;
const main = document.querySelector("#main");

function element(tag, value = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  node.className = className;
  return node;
}

function heading(tag, value, className = "") {
  return element(tag, t(value), className);
}

function local(path) {
  return root + path + (lang === "en" ? "?lang=en" : "");
}

function link(value, href, className = "") {
  const node = element("a", value, className);
  node.href = href;
  return node;
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function external(value, url, className = "") {
  const href = safeUrl(url);
  if (!href) return element("span", value, className);
  const node = link(value, href, className);
  node.rel = "noreferrer";
  return node;
}

function button(key, className = "") {
  const node = heading("button", key, className);
  node.type = "button";
  return node;
}

function optionSelect(options) {
  const select = element("select");
  for (const [value, text] of options) select.add(new Option(text, value));
  return select;
}

let fieldSequence = 0;

function field(value, input, className = "") {
  const wrap = element("label", "", className);
  const caption = heading("span", value);
  caption.id = "field-" + (++fieldSequence);
  input.setAttribute("aria-labelledby", caption.id);
  wrap.append(caption, input);
  return wrap;
}

function badge(text, tone = "") {
  const node = element("span", text, "badge");
  node.dataset.tone = tone;
  return node;
}

function bestRating(mods) {
  return data.enums.rating.find(rating => mods.some(mod => mod.rating === rating));
}

function badges(mods) {
  const node = element("div", "", "badges");
  const best = bestRating(mods);
  if (best) node.append(badge(label("rating", best), best));
  for (const type of new Set(mods.map(mod => mod.mod_type))) node.append(badge(label("mod_type", type)));
  if (mods.some(mod => mod.made_with_said)) node.append(badge(t("usedSaid"), "said"));
  return node;
}

function cover(game) {
  const node = element("div", "", "cover");
  node.setAttribute("aria-hidden", "true");
  const letters = game.name.match(/[\p{L}\p{N}]+/gu) ?? [];
  node.append(element("span", letters.slice(0, 2).map(word => Array.from(word)[0]).join("").toUpperCase() || "◈"));
  if (game.steam_appid) {
    const img = element("img");
    img.alt = "";
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("load", () => img.classList.add("ready"), {once: true});
    img.addEventListener("error", () => img.remove(), {once: true});
    img.src = "https://cdn.cloudflare.steamstatic.com/steam/apps/" + game.steam_appid + "/header.jpg";
    node.append(img);
  }
  return node;
}

function plural(count) {
  return count === 1 ? t("gameCountOne") : t("gameCount").replace("{mods}", count);
}

function normalize(value) {
  return value.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
}

function german(locale) {
  return locale.split("-")[0].toLowerCase() === "de";
}

function renderGrid() {
  const hero = element("section", "", "hero");
  const wave = element("div", "", "wave");
  wave.setAttribute("aria-hidden", "true");
  for (const height of [18, 30, 47, 21, 64, 51, 30, 49, 77, 95, 62, 33, 54, 80, 56, 32, 63, 48, 30, 18]) {
    const bar = element("i");
    bar.style.setProperty("--height", height + "%");
    wave.append(bar);
  }
  hero.append(wave, heading("h1", "hero"), heading("p", "intro"));

  const filters = element("div", "", "filters");
  const search = element("input");
  search.type = "search";
  search.placeholder = t("searchPrompt");
  filters.append(field("search", search, "search"));
  const grouped = new Map(data.games.map(game => [game.key, {...game, mods: []}]));
  for (const {game, ...mod} of data.cards) grouped.get(game).mods.push(mod);
  const games = Array.from(grouped.values());
  const mods = data.cards;
  const sorted = items => [...new Set(items)].sort((a, b) => a.localeCompare(b, lang));
  const options = (key, values) => values.map(value => [value, label(key, value)]);
  const selections = {
    mod_type: options("mod_type", data.enums.mod_type),
    engine: options("engine", sorted(mods.flatMap(mod => mod.engines))),
    made_with_said: [["true", t("yes")], ["false", t("no")]],
    target_locale: options("target_locale", sorted(mods.map(mod => mod.target_locale))),
    rating: options("rating", data.enums.rating),
    status: options("status", data.enums.status)
  };
  const selects = Object.entries(selections).map(([key, values]) => {
    const select = optionSelect([["", t("all")], ...values]);
    filters.append(field(key, select));
    return [key, select];
  });
  const result = element("div", "", "results");
  const count = element("output");
  count.setAttribute("aria-live", "polite");
  const clear = button("clear");
  result.append(count, clear);
  const grid = element("div", "", "grid");
  const empty = element("div", "", "empty");
  main.append(hero, filters, result, grid, empty);

  function show() {
    const query = normalize(search.value).trim().split(/\s+/).filter(Boolean);
    const matches = games.map(game => ({
      game,
      matched: game.mods.filter(mod => {
        const haystack = normalize([game.name, mod.id.replaceAll("-", " "), mod.author, ...mod.engines].join(" "));
        return query.every(word => haystack.includes(word)) && selects.every(([key, select]) => {
          if (!select.value) return true;
          return key === "engine" ? mod.engines.includes(select.value) : String(mod[key]) === select.value;
        });
      })
    })).filter(entry => entry.matched.length);
    matches.sort((a, b) => Number(b.matched.some(mod => german(mod.target_locale))) -
      Number(a.matched.some(mod => german(mod.target_locale))) || a.game.name.localeCompare(b.game.name, lang));
    count.textContent = t("results").replace("{games}", matches.length)
      .replace("{mods}", matches.reduce((sum, entry) => sum + entry.matched.length, 0));
    grid.replaceChildren();
    empty.replaceChildren();
    empty.hidden = Boolean(matches.length);
    clear.hidden = !search.value && selects.every(([, select]) => !select.value);
    if (!matches.length) {
      empty.append(heading("p", data.games.length ? "noMatches" : "empty"));
      if (!data.games.length) empty.append(link(t("add"), local("entry/index.html"), "button accent"));
    }
    for (const {game, matched} of matches) {
      const card = link("", local("games/" + game.key + "/index.html"), "card");
      const content = element("div", "", "card-content");
      content.append(element("h2", game.name), badges(matched), element("small", plural(matched.length)));
      card.append(cover(game), content);
      grid.append(card);
    }
  }

  search.addEventListener("input", show);
  for (const [, select] of selects) select.addEventListener("change", show);
  clear.addEventListener("click", () => {
    search.value = "";
    for (const [, select] of selects) select.value = "";
    show();
    search.focus();
  });
  show();
}

function definition(list, key, value) {
  if (value === undefined || value === null || value === "") return;
  const row = element("div");
  const dd = element("dd");
  dd.append(value instanceof Node ? value : String(value));
  row.append(heading("dt", key), dd);
  list.append(row);
}

function renderMod(mod) {
  const box = element("article", "", "mod");
  const title = mod.id.replaceAll("-", " ");
  box.append(element("h2", title.charAt(0).toUpperCase() + title.slice(1)),
    badges([{...mod, made_with_said: mod.made_with_said.bool}]));
  const list = element("dl");
  const author = mod.author;
  definition(list, "author", author.url ? external(author.handle, author.url) : author.handle);
  definition(list, "status", label("status", mod.status));
  definition(list, "target_locale", mod.target_locale);
  definition(list, "source_locale", mod.source_locale);
  definition(list, "engines", mod.engines.map(engine => [label("role", engine.role), engine.name, engine.version]
    .filter(Boolean).join(" · ")).join(", "));
  definition(list, "made_with_said", mod.made_with_said.bool ?
    [t("yes"), mod.made_with_said.version].filter(Boolean).join(" · ") : t("no"));
  definition(list, "coverage", [label("scope", mod.coverage.scope),
    mod.coverage.lines_pct === undefined ? "" : mod.coverage.lines_pct + "%"].filter(Boolean).join(" · "));
  definition(list, "features", mod.features.map(feature => label("features", feature)).join(", "));
  definition(list, "install", label("install", mod.install));
  for (const key of ["pack_id", "edition", "build", "released", "updated"]) definition(list, key, mod[key]);
  box.append(list);
  if (mod.links.length) {
    const links = element("div", "", "actions");
    links.append(...mod.links.map(item => external(label("link", item.kind), item.url, "button")));
    box.append(links);
  }
  return box;
}

function renderProfile(profile) {
  const panel = element("div", "", "panel stack");
  panel.append(heading("h2", "profileScope"));
  const list = element("dl");
  definition(list, "engine", profile.engine || t("unknown"));
  for (const [key, facts] of Object.entries(profile.assets)) {
    const rows = element("ul");
    for (const fact of facts) rows.append(element("li", fact));
    definition(list, key, rows.childElementCount ? rows : t("unknown"));
  }
  panel.append(list, heading("h3", "roundtrip"));
  const roundtrip = element("dl");
  for (const [key, facts] of Object.entries(profile.roundtrip)) {
    const rows = element("ul");
    for (const [stage, status] of Object.entries(facts)) {
      rows.append(element("li", stage + " · " + label("roundtrip", status)));
    }
    if (rows.childElementCount) definition(roundtrip, key, rows);
  }
  panel.append(roundtrip.childElementCount ? roundtrip : heading("p", "unknown", "muted"));
  return panel;
}

function tabs(panels) {
  const bar = element("div", "", "tabs");
  bar.setAttribute("role", "tablist");
  bar.setAttribute("aria-label", t("directory"));
  const buttons = panels.map(([key, panel]) => {
    const tab = button(key);
    tab.id = "tab-" + key;
    panel.id = "panel-" + key;
    tab.setAttribute("role", "tab");
    panel.setAttribute("role", "tabpanel");
    tab.setAttribute("aria-controls", panel.id);
    panel.setAttribute("aria-labelledby", tab.id);
    panel.tabIndex = 0;
    bar.append(tab);
    return tab;
  });
  function select(index, focus) {
    buttons.forEach((tab, position) => {
      tab.setAttribute("aria-selected", String(position === index));
      tab.tabIndex = position === index ? 0 : -1;
      panels[position][1].hidden = position !== index;
    });
    if (focus) buttons[index].focus();
  }
  buttons.forEach((tab, index) => {
    tab.addEventListener("click", () => select(index, false));
    tab.addEventListener("keydown", event => {
      const targets = {ArrowLeft: (index + buttons.length - 1) % buttons.length,
        ArrowRight: (index + 1) % buttons.length, Home: 0, End: buttons.length - 1};
      if (!Object.hasOwn(targets, event.key)) return;
      event.preventDefault();
      select(targets[event.key], true);
    });
  });
  main.append(bar, ...panels.map(([, panel]) => panel));
  select(0, false);
}

function renderGame() {
  const game = data.game;
  main.append(link("← " + t("back"), local("index.html")));
  const head = element("div", "", "game-head");
  const intro = element("div");
  intro.append(element("h1", game.name), badges(data.mods.map(mod => ({...mod, made_with_said: mod.made_with_said.bool}))));
  head.append(cover(game), intro);
  main.append(head);
  const list = element("section", "", "mod-list");
  list.append(...data.mods.sort((a, b) => Number(german(b.target_locale)) - Number(german(a.target_locale)) ||
    b.updated.localeCompare(a.updated)).map(renderMod));
  if (game.profile) tabs([["mods", list], ["profile", renderProfile(game.profile)]]);
  else main.append(list);
}

document.documentElement.lang = lang;
for (const node of document.querySelectorAll("[data-text]")) node.textContent = t(node.dataset.text);
for (const node of document.querySelectorAll(".topbar a:not(.language)")) {
  if (lang === "en") node.href += "?lang=en";
  if (node.dataset.nav === page) node.setAttribute("aria-current", "page");
}
const toggle = document.querySelector("#language");
toggle.textContent = lang === "en" ? "DE" : "EN";
toggle.href = lang === "en" ? "?lang=de" : "?lang=en";
toggle.hreflang = lang === "en" ? "de" : "en";
toggle.setAttribute("aria-label", lang === "en" ? "Deutsch" : "English");
if (data.preview) main.append(heading("p", "demo", "demo"));
if (data.loaded !== data.expected) {
  main.append(heading("p", "dataError", "empty"));
} else if (page === "grid") {
  document.title = "SAID · " + t("directory");
  renderGrid();
} else if (page === "game") {
  renderGame();
} else {
  document.title = "SAID · " + t("entryTitle");
  window.renderEntry();
}
