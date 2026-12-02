import assert from "node:assert/strict";
import { test } from "node:test";

import { exampleOf, operations, snippetsOf } from "../src/snippets.js";

const spec = {
  paths: {
    "/health/live": { get: { tags: ["health"], summary: "Liveness", responses: { 200: { content: { "application/json": {} } } } } },
    "/chat": {
      post: {
        tags: ["chat"],
        summary: "Chat",
        requestBody: { required: true, content: { "application/json": { schema: { $ref: "#/components/schemas/Chat" } } } },
      },
    },
    "/speech/transcribe": {
      post: {
        tags: ["speech"],
        requestBody: {
          required: true,
          content: { "multipart/form-data": { schema: { type: "object", required: ["file"], properties: { file: { type: "string" }, stream: { type: "boolean" } } } } },
        },
      },
    },
    "/concept/{session_id}/images/{version}": {
      get: {
        tags: ["concept"],
        parameters: [
          { name: "session_id", in: "path", required: true, schema: { type: "string", format: "uuid" } },
          { name: "version", in: "path", required: true, schema: { type: "integer", minimum: 1 } },
        ],
        responses: { 200: { content: { "image/*": {} } } },
      },
    },
  },
  components: {
    schemas: {
      Chat: {
        type: "object",
        required: ["messages"],
        properties: {
          messages: { type: "array", items: { $ref: "#/components/schemas/Message" } },
          stream: { type: "boolean", default: false },
          session_id: { anyOf: [{ type: "string" }, { type: "null" }] },
        },
      },
      Message: { type: "object", required: ["role", "content"], properties: { role: { enum: ["user", "assistant"] }, content: { type: "string" } } },
    },
  },
};
const op = (path) => operations(spec).find((o) => o.path === path);
const BASE = "http://api";

test("an example keeps the required fields only, following the references", () => {
  assert.deepEqual(exampleOf(spec, { $ref: "#/components/schemas/Chat" }), {
    messages: [{ role: "user", content: "string" }],
  });
});

test("a GET carries the key, fills the path placeholders, and saves an image", () => {
  const { curl, javascript, python } = snippetsOf(op("/concept/{session_id}/images/{version}"), BASE);
  assert.match(curl, /curl -X GET "http:\/\/api\/concept\/SESSION_ID\/images\/1"/);
  assert.match(curl, /-H "Authorization: Bearer API_KEY"/);
  assert.match(curl, /-o result\.png/);
  assert.match(javascript, /await response\.blob\(\)/);
  assert.match(python, /requests\.get\(/);
  assert.match(python, /wb"\)\.write\(response\.content\)/);
});

test("a JSON POST sends its body in the three languages", () => {
  const { curl, javascript, python } = snippetsOf(op("/chat"), BASE);
  assert.match(curl, /-H "Content-Type: application\/json"/);
  assert.match(curl, /-d '\{\n {2}"messages"/);
  assert.match(javascript, /body: JSON\.stringify\(\{/);
  assert.match(javascript, /Authorization: "Bearer API_KEY"/);
  assert.match(python, /json=\{\n {8}"messages": \[/);
  assert.match(python, /"Authorization": "Bearer API_KEY"/);
});

test("a multipart POST uploads a file", () => {
  const { curl, javascript, python } = snippetsOf(op("/speech/transcribe"), BASE);
  assert.match(curl, /-F "file=@audio\.webm"/);
  assert.match(javascript, /form\.append\("file", audioBlob/);
  assert.match(python, /files=\{"file": open\("audio\.webm", "rb"\)\}/);
});

test("the base url loses its trailing slash", () => {
  assert.match(snippetsOf(op("/health/live"), "http://api/").curl, /"http:\/\/api\/health\/live"/);
});
