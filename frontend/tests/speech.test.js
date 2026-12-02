import assert from "node:assert/strict";
import { test } from "node:test";

import { hasSpeech, playAudioStream } from "../src/speech.js";

const limits = { minMs: 500, minLevel: 0.01 };

test("a long enough and loud enough recording is sent", () => {
  assert.equal(hasSpeech({ peak: 0.2, durationMs: 3000 }, limits), true);
  assert.equal(hasSpeech({ peak: 0.01, durationMs: 500 }, limits), true);
});

test("a silent recording is not sent", () => {
  assert.equal(hasSpeech({ peak: 0, durationMs: 3000 }, limits), false);
  assert.equal(hasSpeech({ peak: 0.004, durationMs: 3000 }, limits), false);
});

test("a recording that is too short is not sent", () => {
  assert.equal(hasSpeech({ peak: 0.5, durationMs: 120 }, limits), false);
});

// ---- playAudioStream

async function* chunksOf(...parts) {
  for (const part of parts) yield part;
}

/** Browser globals that record what is played. `streamable` tells if MediaSource accepts the type. */
function fakeBrowser({ streamable }) {
  const log = { appended: [], ended: false, played: 0, blobs: [], buffer: null };
  class FakeBuffer {
    #listeners = {};
    addEventListener(name, listener) {
      this.#listeners[name] = listener;
    }
    appendBuffer(chunk) {
      log.appended.push(chunk);
      queueMicrotask(() => this.#listeners.updateend?.());
    }
  }
  class MediaSource {
    static isTypeSupported = () => streamable;
    addEventListener(name, listener) {
      if (name === "sourceopen") queueMicrotask(listener);
    }
    addSourceBuffer(type) {
      log.type = type;
      return (log.buffer = new FakeBuffer());
    }
    endOfStream() {
      log.ended = true;
    }
  }
  class Audio {
    constructor(src) {
      this.src = src;
    }
    async play() {
      log.played++;
    }
  }
  class FakeBlob {
    constructor(parts, options) {
      log.blobs.push({ parts, ...options });
    }
  }
  const URL = { createObjectURL: (source) => (source instanceof MediaSource ? "blob:source" : "blob:whole") };
  return { log, env: { MediaSource, Audio, URL, Blob: FakeBlob } };
}

test("a stream the browser can play is fed to the player chunk by chunk", async () => {
  const { log, env } = fakeBrowser({ streamable: true });

  const { audio, done } = await playAudioStream({ chunks: chunksOf("a", "b", "c"), contentType: "audio/mpeg" }, env);
  await done;

  assert.equal(audio.src, "blob:source");
  assert.equal(log.played, 1);
  assert.equal(log.type, "audio/mpeg");
  assert.deepEqual(log.appended, ["a", "b", "c"]);
  assert.equal(log.ended, true);
});

test("playback starts without waiting for the end of the download", async () => {
  const { log, env } = fakeBrowser({ streamable: true });
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  async function* slow() {
    yield "first";
    await gate;
    yield "second";
  }

  const { done } = await playAudioStream({ chunks: slow(), contentType: "audio/mpeg" }, env);

  assert.equal(log.played, 1);
  assert.equal(log.ended, false);
  release();
  await done;
  assert.deepEqual(log.appended, ["first", "second"]);
});

test("without MediaSource support the whole audio is awaited and played as one file", async () => {
  const { log, env } = fakeBrowser({ streamable: false });

  const { audio, done } = await playAudioStream({ chunks: chunksOf("a", "b"), contentType: "audio/mpeg" }, env);
  await done;

  assert.equal(audio.src, "blob:whole");
  assert.deepEqual(log.blobs, [{ parts: ["a", "b"], type: "audio/mpeg" }]);
  assert.equal(log.played, 1);
  assert.deepEqual(log.appended, []);
});

test("a download that fails midway rejects `done` and nothing else", async () => {
  const { env } = fakeBrowser({ streamable: true });
  async function* broken() {
    yield "a";
    throw new Error("connection lost");
  }

  const { done } = await playAudioStream({ chunks: broken(), contentType: "audio/mpeg" }, env);

  await assert.rejects(done, /connection lost/);
});
