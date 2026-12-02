/**
 * Turns the OpenAPI document of the backend into the list of its routes and into ready-to-copy
 * request snippets (curl, JavaScript, Python). The snippets carry `Authorization: Bearer API_KEY`.
 */

export const LANGUAGES = [
  { id: "curl", label: "curl" },
  { id: "javascript", label: "JavaScript" },
  { id: "python", label: "Python" },
];

const METHODS = ["get", "post", "put", "patch", "delete"];

/** Follows a local `$ref` ("#/components/schemas/X"). */
function deref(spec, schema) {
  let current = schema ?? {};
  while (current.$ref) {
    current = current.$ref
      .replace(/^#\//, "")
      .split("/")
      .reduce((node, key) => node?.[key], spec) ?? {};
  }
  return current;
}

/** An example value of a schema: only the required fields of an object, to keep snippets short. */
export function exampleOf(spec, schema, name = "value") {
  const s = deref(spec, schema);
  if (s.example !== undefined) return s.example;
  if (s.default !== undefined && s.default !== null) return s.default;
  if (s.enum) return s.enum[0];
  const variants = s.anyOf ?? s.oneOf;
  if (variants) {
    const first = variants.find((v) => deref(spec, v).type !== "null") ?? variants[0];
    return exampleOf(spec, first, name);
  }
  switch (s.type) {
    case "string":
      return s.format === "uuid" ? name.toUpperCase() : "string";
    case "integer":
    case "number":
      return s.minimum ?? 1;
    case "boolean":
      return false;
    case "array":
      return [exampleOf(spec, s.items, name)];
    case "object": {
      const required = s.required ?? [];
      return Object.fromEntries(
        Object.entries(s.properties ?? {})
          .filter(([key]) => required.includes(key))
          .map(([key, value]) => [key, exampleOf(spec, value, key)]),
      );
    }
    default:
      return null;
  }
}

/** The routes of the document, in the order of the document. */
export function operations(spec) {
  const list = [];
  for (const [path, item] of Object.entries(spec.paths ?? {})) {
    for (const method of METHODS.filter((m) => item[m])) {
      const op = item[method];
      const [contentType, content] = Object.entries(op.requestBody?.content ?? {})[0] ?? [];
      const responseTypes = Object.keys(op.responses?.["200"]?.content ?? {});
      list.push({
        method: method.toUpperCase(),
        path,
        tag: op.tags?.[0] ?? "other",
        summary: op.summary ?? "",
        description: op.description ?? "",
        params: (op.parameters ?? [])
          .filter((p) => p.in === "path" || p.in === "query")
          .map((p) => ({
            name: p.name,
            in: p.in,
            required: Boolean(p.required),
            description: p.description ?? "",
            example: exampleOf(spec, p.schema, p.name),
          })),
        body: content
          ? { contentType, example: exampleOf(spec, content.schema), required: Boolean(op.requestBody.required) }
          : null,
        // A route whose answer is a file (image, audio), not JSON.
        download: responseTypes.find((t) => /^(image|audio)\//.test(t)) ?? null,
      });
    }
  }
  return list;
}

const extensionOf = (mime) => ({ "image/*": "png", "audio/*": "mp3" })[mime] ?? "bin";

/** The path with its parameters filled with placeholders, and the query string if any. */
function urlOf(op, baseUrl) {
  const path = op.path.replace(/\{(\w+)\}/g, (_, name) => {
    const param = op.params.find((p) => p.name === name);
    return String(param?.example ?? name.toUpperCase());
  });
  const query = op.params
    .filter((p) => p.in === "query" && p.required)
    .map((p) => `${p.name}=${encodeURIComponent(p.example)}`)
    .join("&");
  return `${baseUrl}${path}${query ? `?${query}` : ""}`;
}

const isMultipart = (op) => op.body?.contentType === "multipart/form-data";
const isJson = (op) => op.body && !isMultipart(op);

function curl(op, url) {
  const lines = [`curl -X ${op.method} "${url}"`, `-H "Authorization: Bearer API_KEY"`];
  if (isJson(op)) {
    lines.push(`-H "Content-Type: application/json"`);
    lines.push(`-d '${JSON.stringify(op.body.example, null, 2)}'`);
  } else if (isMultipart(op)) {
    for (const [key, value] of Object.entries(op.body.example)) {
      lines.push(key === "file" ? `-F "file=@audio.webm"` : `-F "${key}=${value}"`);
    }
  }
  if (op.download) lines.push(`-o result.${extensionOf(op.download)}`);
  return lines.join(" \\\n  ");
}

function javascript(op, url) {
  const options = [`  method: "${op.method}",`];
  const headers = [`    Authorization: "Bearer API_KEY",`];
  let before = "";
  if (isJson(op)) {
    headers.push(`    "Content-Type": "application/json",`);
    const json = JSON.stringify(op.body.example, null, 2).replace(/\n/g, "\n  ");
    options.push(`  headers: {\n${headers.join("\n")}\n  },`, `  body: JSON.stringify(${json}),`);
  } else if (isMultipart(op)) {
    const fields = Object.entries(op.body.example).map(([key, value]) =>
      key === "file" ? `form.append("file", audioBlob, "audio.webm");` : `form.append("${key}", "${value}");`,
    );
    before = `const form = new FormData();\n${fields.join("\n")}\n\n`;
    options.push(`  headers: { Authorization: "Bearer API_KEY" },`, `  body: form,`);
  } else {
    options.push(`  headers: { Authorization: "Bearer API_KEY" },`);
  }
  const read = op.download ? "await response.blob()" : "await response.json()";
  return `${before}const response = await fetch("${url}", {\n${options.join("\n")}\n});\nconsole.log(${read});`;
}

/** A JSON value as a Python literal. */
function pyLiteral(value, indent = 0) {
  const pad = "    ".repeat(indent + 1);
  const end = "    ".repeat(indent);
  if (value === null) return "None";
  if (value === true) return "True";
  if (value === false) return "False";
  if (Array.isArray(value)) {
    return value.length ? `[\n${value.map((v) => `${pad}${pyLiteral(v, indent + 1)},`).join("\n")}\n${end}]` : "[]";
  }
  if (typeof value === "object") {
    const entries = Object.entries(value);
    return entries.length
      ? `{\n${entries.map(([k, v]) => `${pad}${JSON.stringify(k)}: ${pyLiteral(v, indent + 1)},`).join("\n")}\n${end}}`
      : "{}";
  }
  return JSON.stringify(value);
}

function python(op, url) {
  const args = [`    "${url}",`, `    headers={"Authorization": "Bearer API_KEY"},`];
  if (isJson(op)) args.push(`    json=${pyLiteral(op.body.example, 1)},`);
  if (isMultipart(op)) {
    const data = Object.entries(op.body.example).filter(([key]) => key !== "file");
    args.push(`    files={"file": open("audio.webm", "rb")},`);
    if (data.length) {
      args.push(`    data=${pyLiteral(Object.fromEntries(data), 1)},`);
    }
  }
  const after = op.download
    ? `open("result.${extensionOf(op.download)}", "wb").write(response.content)`
    : "print(response.json())";
  return `import requests\n\nresponse = requests.${op.method.toLowerCase()}(\n${args.join("\n")}\n)\n${after}`;
}

/** The copyable snippets of a route: { curl, javascript, python }. */
export function snippetsOf(op, baseUrl) {
  const url = urlOf(op, baseUrl.replace(/\/$/, ""));
  return { curl: curl(op, url), javascript: javascript(op, url), python: python(op, url) };
}
