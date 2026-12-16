"use strict";

window.renderEntry = function renderEntry() {
  const limits = data.limits;
  const form = element("form", "", "form-layout");
  const controls = {};
  const head = element("div", "", "page-title");
  head.append(heading("h1", "entryTitle"), heading("p", "entryIntro"));
  main.append(head, form);

  function section(key) {
    const group = element("fieldset", "", "form-grid");
    group.append(heading("legend", key));
    form.append(group);
    return group;
  }

  function input(type = "text", settings = {}) {
    return Object.assign(element("input"), {type, ...settings});
  }

  function select(key, first = null) {
    const choices = data.enums[key].map(value => [value, label(key, value)]);
    return optionSelect(first === null ? choices : [["", t(first)], ...choices]);
  }

  function add(group, key, control, labelKey = key, css = "") {
    controls[key] = control;
    group.append(field(labelKey, control, css));
    return control;
  }

  const slug = {pattern: limits.id, maxLength: limits.slug, required: true, title: t("folderHelp")};
  const short = {maxLength: limits.short};
  const requiredShort = {...short, required: true, pattern: ".*\\S.*"};
  const url = {maxLength: limits.url, pattern: limits.urlPattern};
  form.addEventListener("input", event => {
    const node = event.target;
    if (node.type !== "url") return;
    node.setCustomValidity(!node.value || safeUrl(node.value) ? "" : t("invalidUrl"));
  });
  const numericId = {type: "text", inputMode: "numeric", pattern: "[1-9][0-9]{0,9}"};
  const titleSection = section("titleSection");
  const titleControl = add(titleSection, "title_id", input("text", {...slug, required: false}), "title_id", "wide");
  const titleHelp = heading("small", "titleHelp", "wide");
  titleSection.append(titleHelp);
  const fallback = element("div", "", "form-grid wide");
  add(fallback, "name", input("text", {...requiredShort, maxLength: limits.name}), "name", "wide");
  add(fallback, "folder", input("text", slug));
  add(fallback, "igdb_id", input("text", numericId));
  add(fallback, "steam_appid", input("text", numericId));
  titleSection.append(fallback);

  const core = section("core");
  add(core, "id", input("text", slug));
  add(core, "edition", input("text", short));
  add(core, "build", input("text", short));
  const locale = {pattern: limits.locale, required: true, maxLength: limits.localeLength};
  add(core, "target_locale", input("text", {...locale, value: "de-DE"}));
  add(core, "source_locale", input("text", {...locale, placeholder: "en"}));
  add(core, "mod_type", select("mod_type", "selectOne")).required = true;
  add(core, "handle", input("text", requiredShort));
  add(core, "author_url", input("url", url), "authorUrl");
  add(core, "rating", select("rating")).value = "experimental";
  add(core, "status", select("status")).value = "wip";
  add(core, "install", select("install")).value = "manual";
  const pack = add(core, "pack_id", input("text", {...slug, required: false}));
  add(core, "released", input("date"));
  const now = new Date();
  const date = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map(value => String(value).padStart(2, "0")).join("-");
  add(core, "updated", input("date", {required: true, value: date}));

  const details = section("details");
  const said = add(details, "said", optionSelect([["false", t("no")], ["true", t("yes")]]), "made_with_said");
  const saidVersion = add(details, "said_version", input("text", short), "saidVersion");
  add(details, "scope", select("scope")).value = "partial";
  add(details, "lines_pct", input("number", {min: 0, max: 100, step: "any"}));
  const features = element("div", "", "checks wide");
  for (const value of data.enums.features) {
    const check = input("checkbox", {value});
    const wrap = field(value, check);
    wrap.firstChild.textContent = label("features", value);
    features.append(wrap);
  }
  details.append(features);

  function repeat(group, kind, addKey, fields) {
    const rows = element("div", "", "repeat wide");
    const trigger = button(addKey);
    const column = element("div", "", "repeat");
    rows.append(column, trigger);
    group.append(rows);
    trigger.addEventListener("click", () => {
      const row = element("div", "", "repeat-row");
      const remove = button("remove");
      for (const [key, make] of fields) {
        const node = make();
        node.name = key;
        row.append(field(key, node));
      }
      remove.addEventListener("click", () => {
        row.remove();
        trigger.disabled = false;
        form.dispatchEvent(new Event("input"));
        trigger.focus();
      });
      row.append(remove);
      column.append(row);
      trigger.disabled = column.childElementCount >= limits[kind];
      form.dispatchEvent(new Event("input"));
      row.querySelector("select, input").focus();
    });
    return () => Array.from(column.children, row => Object.fromEntries(
      Array.from(row.querySelectorAll("input, select"), node => [node.name, node.value.trim()]).filter(([, value]) => value)
    ));
  }

  const engines = repeat(details, "engines", "addEngine", [
    ["role", () => select("role")],
    ["name", () => input("text", requiredShort)],
    ["version", () => input("text", short)]
  ]);
  const links = repeat(section("links"), "links", "addLink", [
    ["kind", () => select("link")],
    ["url", () => input("url", {...url, required: true})]
  ]);

  const actions = element("div", "", "actions");
  const submit = button("createJson", "accent");
  submit.type = "submit";
  actions.append(submit);
  form.append(actions);

  const output = element("section", "", "panel stack");
  output.id = "output";
  output.hidden = true;
  const outputPath = element("code");
  const outputJson = element("textarea");
  outputJson.readOnly = true;
  const outputActions = element("div", "", "actions");
  const copy = button("copy");
  const issue = element("a", t("issue"), "button");
  issue.rel = "noreferrer";
  const issueHint = element("p", "", "muted");
  const notice = element("div", "", "muted");
  notice.setAttribute("role", "status");
  outputActions.append(copy, issue);
  output.append(heading("h2", "jsonLabel"), heading("small", "jsonHelp"), outputPath,
    field("jsonLabel", outputJson), outputActions, issueHint, notice);
  form.append(output);

  function sync() {
    const registered = Boolean(titleControl.value);
    fallback.hidden = registered;
    for (const node of fallback.querySelectorAll("input")) node.disabled = registered;
    saidVersion.disabled = said.value !== "true";
    pack.disabled = controls.install.value !== "said_pack";
    const released = controls.released.value;
    controls.updated.setCustomValidity(released && controls.updated.value && controls.updated.value < released
      ? t("invalidDate") : "");
  }

  function value(key) {
    return controls[key].disabled ? "" : controls[key].value.trim();
  }

  function optional(key, property = key) {
    const text = value(key);
    return text ? {[property]: text} : {};
  }

  function number(key) {
    const text = value(key);
    return text ? {[key]: Number(text)} : {};
  }

  form.addEventListener("input", () => {
    sync();
    output.hidden = true;
  });
  form.addEventListener("change", sync);
  sync();

  form.addEventListener("submit", event => {
    event.preventDefault();
    sync();
    for (const node of form.querySelectorAll('input[type="url"]')) {
      node.setCustomValidity(!node.value || safeUrl(node.value) ? "" : t("invalidUrl"));
    }
    if (!form.reportValidity()) return;
    const record = {
      schema: data.schema, kind: "dubmod", id: value("id"),
      ...(titleControl.value ? {title_id: titleControl.value} :
        {title: {name: value("name"), ...number("igdb_id"), ...number("steam_appid")}}),
      ...optional("edition"), ...optional("build"),
      target_locale: value("target_locale"), source_locale: value("source_locale"),
      author: {handle: value("handle"), ...optional("author_url", "url")},
      mod_type: value("mod_type"), engines: engines(),
      made_with_said: {bool: said.value === "true", ...optional("said_version", "version")},
      coverage: {scope: value("scope"), ...number("lines_pct")},
      features: Array.from(features.querySelectorAll("input:checked"), node => node.value),
      rating: value("rating"), status: value("status"), install: value("install"),
      ...optional("pack_id"), links: links(), ...optional("released"), updated: value("updated")
    };
    const path = "community/dubmods/" + (titleControl.value || value("folder")) + "/" + record.id + ".json";
    outputJson.value = JSON.stringify(record) + "\n";
    outputPath.textContent = path;
    notice.textContent = "";
    issue.hidden = true;
    issue.removeAttribute("href");
    issueHint.textContent = t("issueOff");
    if (data.repository) {
      const params = new URLSearchParams({
        title: "Dub mod: " + record.id,
        body: path + "\n\n" + "`".repeat(3) + "json\n" + outputJson.value + "`".repeat(3)
      });
      const href = data.repository + "/issues/new?" + params;
      issue.hidden = href.length > 8000;
      if (!issue.hidden) issue.href = href;
      issueHint.textContent = issue.hidden ? t("issueTooLong") : "";
    }
    output.hidden = false;
    outputJson.focus();
  });

  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(outputJson.value);
    } catch {
      outputJson.select();
      if (!document.execCommand("copy")) return;
    }
    notice.textContent = t("copied");
  });
};
