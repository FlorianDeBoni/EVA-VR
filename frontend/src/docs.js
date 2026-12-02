import "./docs.css";
import { openApiUrl } from "./links.js";
import { LANGUAGES, operations, snippetsOf } from "./snippets.js";

// The API reference, built from the OpenAPI document of the backend: for each route, snippets
// (curl, JavaScript, Python) to copy. They carry `Authorization: Bearer API_KEY`: replace API_KEY.
const root = document.getElementById("docs");
const apiUrl = new URL(import.meta.env.VITE_API_URL, window.location.href).href.replace(/\/$/, "");

const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

/** Text where `code` between backticks becomes <code> (the only markdown of the descriptions). */
function richText(tag, text) {
  const node = el(tag);
  text.split("`").forEach((part, i) => node.append(i % 2 ? el("code", "", part) : part));
  return node;
}

let language = "curl";
try {
  language = LANGUAGES.some((l) => l.id === localStorage.getItem("docs-language"))
    ? localStorage.getItem("docs-language")
    : "curl";
} catch {
  // storage unavailable: curl
}

const blocks = []; // { code, snippets } of every route, redrawn when the language changes
const tabs = [];

function selectLanguage(id) {
  language = id;
  try {
    localStorage.setItem("docs-language", id);
  } catch {
    // not saved, still applied
  }
  tabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.language === id));
  blocks.forEach(({ code, snippets }) => (code.textContent = snippets[id]));
}

function renderOperation(op) {
  const card = el("article", "route");
  const head = el("h3");
  head.append(el("span", `method ${op.method.toLowerCase()}`, op.method), el("code", "path", op.path));
  card.append(head);
  if (op.summary) card.append(el("p", "summary", op.summary));
  if (op.description && op.description !== op.summary) card.append(richText("p", op.description));

  if (op.params.length) {
    const list = el("ul", "params");
    for (const p of op.params) {
      const item = el("li");
      item.append(el("code", "", p.name), ` (${p.in}) ${p.description}`);
      list.append(item);
    }
    card.append(list);
  }

  const snippets = snippetsOf(op, apiUrl);
  const code = el("code", "", snippets[language]);
  const copy = el("button", "copy", "Copy");
  copy.type = "button";
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Copy failed";
    }
    setTimeout(() => (copy.textContent = "Copy"), 1500);
  });
  const pre = el("pre");
  pre.append(code);
  card.append(copy, pre);
  blocks.push({ code, snippets });
  return card;
}

function render(spec) {
  root.replaceChildren();
  const header = el("header");
  header.append(el("h1", "", spec.info.title), richText("p", spec.info.description ?? ""));
  header.append(
    richText("p", `Base URL: \`${apiUrl}\`. Replace \`API_KEY\` in the snippets with your key.`),
  );
  const switcher = el("div", "languages");
  for (const { id, label } of LANGUAGES) {
    const tab = el("button", "", label);
    tab.type = "button";
    tab.dataset.language = id;
    tab.addEventListener("click", () => selectLanguage(id));
    tabs.push(tab);
    switcher.append(tab);
  }
  header.append(switcher);
  root.append(header);

  const byTag = Map.groupBy(operations(spec), (op) => op.tag);
  for (const [tag, ops] of byTag) {
    const section = el("section");
    section.append(el("h2", "", tag));
    ops.forEach((op) => section.append(renderOperation(op)));
    root.append(section);
  }
  selectLanguage(language);
}

fetch(openApiUrl(apiUrl))
  .then((response) => {
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  })
  .then(render)
  .catch((error) => {
    root.replaceChildren(el("p", "error", `Cannot load the API description from ${apiUrl} (${error.message}).`));
  });
