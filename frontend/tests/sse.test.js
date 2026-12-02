import assert from "node:assert/strict";
import { test } from "node:test";

import { readEvents } from "../src/sse.js";

const bytes = (text) => new TextEncoder().encode(text);

async function* chunksOf(...parts) {
  for (const part of parts) yield typeof part === "string" ? bytes(part) : part;
}

async function all(iterable) {
  const events = [];
  for await (const event of iterable) events.push(event);
  return events;
}

test("each data frame becomes one parsed event", async () => {
  const events = await all(readEvents(chunksOf('data: {"type":"a"}\n\ndata: {"type":"b","n":2}\n\n')));

  assert.deepEqual(events, [{ type: "a" }, { type: "b", n: 2 }]);
});

test("a frame split between two chunks is rebuilt", async () => {
  const events = await all(readEvents(chunksOf('data: {"type":"del', 'ta","delta":"hi"}\n', "\ndata: 1\n\n")));

  assert.deepEqual(events, [{ type: "delta", delta: "hi" }, 1]);
});

test("a multi-byte character cut between two chunks is kept whole", async () => {
  const whole = bytes('data: {"delta":"é"}\n\n');
  const cut = whole.indexOf(0xc3) + 1; // between the two bytes of "é"

  const events = await all(readEvents(chunksOf(whole.slice(0, cut), whole.slice(cut))));

  assert.deepEqual(events, [{ delta: "é" }]);
});

test("frames without data and an unfinished last frame are ignored", async () => {
  const events = await all(readEvents(chunksOf(": keep-alive\n\n", 'data: {"ok":true}\n\n', 'data: {"cut"')));

  assert.deepEqual(events, [{ ok: true }]);
});
