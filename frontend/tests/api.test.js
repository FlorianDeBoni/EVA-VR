import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, createApi } from "../src/api.js";

const json = (status, body) => ({ ok: status < 400, status, json: async () => body });

test("health is true when the API answers ok, false otherwise, and never throws", async () => {
  const urls = [];
  const ok = createApi("http://api/", async (url) => (urls.push(url), json(200, {})));
  assert.equal(await ok.health(), true);
  assert.deepEqual(urls, ["http://api/health/ready"]);

  assert.equal(await createApi("http://api", async () => json(503, {})).health(), false);
  const down = createApi("http://api", async () => {
    throw new TypeError("fetch failed");
  });
  assert.equal(await down.health(), false);
});

test("chat posts the session id and the whole history as json", async () => {
  let call;
  const api = createApi("http://api", async (url, init) => {
    call = { url, init };
    return json(200, { session_id: "s", reply: "hi", information: {} });
  });
  const messages = [{ role: "user", content: "hello" }];

  const body = await api.chat("s", messages);

  assert.equal(call.url, "http://api/chat");
  assert.equal(call.init.method, "POST");
  assert.equal(call.init.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(call.init.body), { session_id: "s", messages });
  assert.equal(body.reply, "hi");
});

test("chat surfaces the API error detail", async () => {
  const api = createApi("http://api", async () => json(503, { detail: "run `task local:restart` (it seeds the prompts)" }));

  await assert.rejects(api.chat("s", []), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 503);
    assert.match(error.message, /seeds the prompts/);
    return true;
  });
});

test("validation errors (detail as a list) are readable", async () => {
  const api = createApi("http://api", async () => json(422, { detail: [{ msg: "bad" }] }));
  await assert.rejects(api.chat("s", []), /bad/);
});

test("an unreachable API gives a clear error with status 0", async () => {
  const api = createApi("http://api", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(api.chat("s", []), (error) => error.status === 0 && /Cannot reach/.test(error.message));
});

test("transcribe uploads the audio as multipart and returns the text", async () => {
  let init;
  const api = createApi("http://api", async (url, options) => {
    init = options;
    assert.equal(url, "http://api/speech/transcribe");
    return json(200, { text: "hello world" });
  });

  const text = await api.transcribe(new Blob(["x"], { type: "audio/webm" }), "recording.webm");

  assert.equal(text, "hello world");
  assert.ok(init.body instanceof FormData);
  assert.equal(init.body.get("file").name, "recording.webm");
});

test("synthesize posts the text and returns the audio blob", async () => {
  let call;
  const api = createApi("http://api", async (url, init) => {
    call = { url, init };
    return new Response(new Blob(["AUDIO"], { type: "audio/mpeg" }), { status: 200 });
  });

  const blob = await api.synthesize("Hello");

  assert.equal(call.url, "http://api/speech/synthesize");
  assert.deepEqual(JSON.parse(call.init.body), { text: "Hello" });
  assert.equal(await blob.text(), "AUDIO");
});

test("synthesize throws an ApiError with the API's detail", async () => {
  const api = createApi("http://api", async () => json(422, { detail: "text is empty" }));

  await assert.rejects(api.synthesize("x"), (error) => error.status === 422 && error.message === "text is empty");
});

test("conceptImageUrl builds the URL of each kind of concept image", () => {
  const api = createApi("http://api.test/");

  assert.equal(api.conceptImageUrl("s1", "references", 2), "http://api.test/concept/s1/references/2");
  assert.equal(api.conceptImageUrl("s1", "images", 3), "http://api.test/concept/s1/images/3");
  assert.equal(api.conceptImageUrl("s1", "validated"), "http://api.test/concept/s1/validated");
});

test("validateDetailedDesign posts the picture version and returns the validated design", async () => {
  const calls = [];
  const design = { details: [], latest_image_version: 6, is_validated: true };
  const api = createApi("http://api.test", async (url, init) => {
    calls.push({ url, init });
    return json(200, design);
  });

  assert.deepEqual(await api.validateDetailedDesign("s1", 6), design);

  assert.equal(calls[0].url, "http://api.test/detailed-design/s1/validate");
  assert.equal(calls[0].init.method, "POST");
  assert.deepEqual(JSON.parse(calls[0].init.body), { version: 6 });
  // Without a version, the server keeps the latest picture.
  await api.validateDetailedDesign("s1");
  assert.deepEqual(JSON.parse(calls[0].init.body), { version: 6 });
  assert.deepEqual(JSON.parse(calls.at(-1).init.body), { version: null });
});

test("validateDetailedDesign explains why the server refused", async () => {
  const api = createApi("http://api.test", async () =>
    json(409, { detail: "Cannot validate yet: no piece of furniture was recorded." }),
  );

  await assert.rejects(
    api.validateDetailedDesign("s1", 6),
    (error) => error.status === 409 && /no piece of furniture/.test(error.message),
  );
});

test("every call sends the API key as a bearer token, health excepted", async () => {
  const seen = [];
  const api = createApi("http://api", async (url, init) => (seen.push([url, init?.headers]), json(200, {})), "k3y");

  await api.chat("s", []);
  await api.transcribe(new Blob(["x"]), "a.webm");
  await api.validateDetailedDesign("s");

  assert.equal(seen.length, 3);
  for (const [, headers] of seen) assert.equal(headers.Authorization, "Bearer k3y");
  assert.equal(seen[0][1]["Content-Type"], "application/json"); // other headers are kept
});

test("no Authorization header when no key is configured", async () => {
  let headers;
  const api = createApi("http://api", async (url, init) => ((headers = init.headers), json(200, {})));

  await api.chat("s", []);

  assert.equal("Authorization" in headers, false);
});

test("fetchImage fetches with the key and returns an object URL", async () => {
  let call;
  const api = createApi(
    "http://api",
    async (url, init) => {
      call = { url, init };
      return { ok: true, status: 200, blob: async () => new Blob(["png"], { type: "image/png" }) };
    },
    "k3y",
  );

  const objectUrl = await api.fetchImage("http://api/concept/s/final");

  assert.equal(call.url, "http://api/concept/s/final");
  assert.equal(call.init.headers.Authorization, "Bearer k3y");
  assert.match(objectUrl, /^blob:/);
  URL.revokeObjectURL(objectUrl);
});

test("fetchImage reports a refused or missing picture with its status", async () => {
  const api = createApi("http://api", async () => ({ ok: false, status: 401 }));
  await assert.rejects(api.fetchImage("http://api/x"), (e) => e instanceof ApiError && e.status === 401);

  const down = createApi("http://api", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(down.fetchImage("http://api/x"), (e) => e.status === 0);
});

const streamOf = (...parts) =>
  new ReadableStream({
    start(controller) {
      for (const part of parts) controller.enqueue(new TextEncoder().encode(part));
      controller.close();
    },
  });

async function collect(chunks) {
  const decoder = new TextDecoder();
  let text = "";
  for await (const chunk of chunks) text += decoder.decode(chunk);
  return text;
}

test("synthesizeStream asks for a stream and exposes the audio chunks as they come", async () => {
  let call;
  const api = createApi("http://api", async (url, init) => {
    call = { url, init };
    return new Response(streamOf("AU", "DIO"), { status: 200, headers: { "Content-Type": "audio/mpeg" } });
  });
  const controller = new AbortController();

  const { chunks, contentType } = await api.synthesizeStream("Hello", controller.signal);

  assert.equal(call.url, "http://api/speech/synthesize");
  assert.deepEqual(JSON.parse(call.init.body), { text: "Hello", stream: true });
  assert.equal(call.init.signal, controller.signal);
  assert.equal(contentType, "audio/mpeg");
  assert.equal(await collect(chunks), "AUDIO");
});

test("synthesizeStream throws an ApiError when the API refuses before streaming", async () => {
  const api = createApi("http://api", async () => json(502, { detail: "upstream down" }));

  await assert.rejects(api.synthesizeStream("x"), (error) => error.status === 502 && error.message === "upstream down");
});

test("synthesizeStream reports an unreachable API, but lets an abort through", async () => {
  const down = createApi("http://api", async () => {
    throw new TypeError("failed to fetch");
  });
  await assert.rejects(down.synthesizeStream("x"), (error) => error.status === 0 && /Cannot reach/.test(error.message));

  const aborted = createApi("http://api", async () => {
    throw new DOMException("aborted", "AbortError");
  });
  await assert.rejects(aborted.synthesizeStream("x"), (error) => error.name === "AbortError");
});

test("the audio stream carries the API key", async () => {
  let headers;
  const api = createApi("http://api", async (url, init) => ((headers = init.headers), new Response(streamOf("A"))), "k3y");

  await api.synthesizeStream("x");

  assert.equal(headers.Authorization, "Bearer k3y");
});

const sse = (...events) => events.map((event) => `data: ${JSON.stringify(event)}\n\n`);

test("transcribeStream posts the audio with stream=true and returns the final text", async () => {
  let call;
  const api = createApi("http://api", async (url, init) => {
    call = { url, init };
    return new Response(
      streamOf(
        ...sse(
          { type: "transcript.text.delta", delta: "bon" },
          { type: "transcript.text.delta", delta: "jour" },
          { type: "transcript.text.done", text: "bonjour" },
        ),
      ),
      { status: 200, headers: { "Content-Type": "text/event-stream" } },
    );
  });
  const deltas = [];

  const text = await api.transcribeStream(new Blob(["x"]), "recording.webm", (delta) => deltas.push(delta));

  assert.equal(call.url, "http://api/speech/transcribe");
  assert.equal(call.init.body.get("stream"), "true");
  assert.equal(call.init.body.get("file").name, "recording.webm");
  assert.deepEqual(deltas, ["bon", "jour"]);
  assert.equal(text, "bonjour");
});

test("transcribeStream throws the API's detail when the model cannot stream", async () => {
  const api = createApi("http://api", async () => json(502, { detail: "whisper-1 cannot stream" }));

  await assert.rejects(
    api.transcribeStream(new Blob(["x"]), "a.webm"),
    (error) => error.status === 502 && /cannot stream/.test(error.message),
  );
});

test("transcribeStream reports an unreachable API and carries the key", async () => {
  const down = createApi("http://api", async () => {
    throw new TypeError("failed to fetch");
  });
  await assert.rejects(down.transcribeStream(new Blob(["x"]), "a.webm"), (error) => error.status === 0);

  let headers;
  const api = createApi("http://api", async (url, init) => ((headers = init.headers), new Response(streamOf())), "k3y");
  assert.equal(await api.transcribeStream(new Blob(["x"]), "a.webm"), "");
  assert.equal(headers.Authorization, "Bearer k3y");
});

const BODY = { session_id: "s", step: 1, reply: "Who will use the room?" };

const eventStream = (events) =>
  new Response(streamOf(...sse(...events)), { status: 200, headers: { "Content-Type": "text/event-stream" } });

test("chatStream posts stream=true, previews the tokens and returns the final body", async () => {
  let call;
  const api = createApi("http://api", async (url, init) => {
    call = { url, init };
    return eventStream([
      { type: "token", delta: "Who " },
      { type: "token", delta: "will" },
      { type: "done", ...BODY },
    ]);
  });
  const tokens = [];

  const body = await api.chatStream("s", [{ role: "user", content: "hi" }], (t) => tokens.push(t));

  assert.equal(call.url, "http://api/chat");
  assert.deepEqual(JSON.parse(call.init.body), {
    session_id: "s",
    messages: [{ role: "user", content: "hi" }],
    stream: true,
  });
  assert.deepEqual(tokens, ["Who ", "will"]);
  assert.deepEqual(body, BODY); // the event type is not part of the body
});

test("chatStream throws the API's detail for an error before and during the stream", async () => {
  const before = createApi("http://api", async () => json(503, { detail: "prompt missing" }));
  await assert.rejects(before.chatStream("s", []), (error) => error.status === 503 && error.message === "prompt missing");

  const during = createApi("http://api", async () =>
    eventStream([{ type: "token", delta: "Who" }, { type: "error", detail: "upstream down" }]),
  );
  await assert.rejects(during.chatStream("s", []), (error) => error.status === 502 && error.message === "upstream down");
});

test("chatStream throws when the stream ends without a final event", async () => {
  const api = createApi("http://api", async () => eventStream([{ type: "token", delta: "Who" }]));

  await assert.rejects(api.chatStream("s", []), /stopped before it was complete/);
});

test("chatStream reports an unreachable API and carries the key", async () => {
  const down = createApi("http://api", async () => {
    throw new TypeError("failed to fetch");
  });
  await assert.rejects(down.chatStream("s", []), (error) => error.status === 0);

  let headers;
  const api = createApi("http://api", async (url, init) => ((headers = init.headers), eventStream([{ type: "done", ...BODY }])), "k3y");
  await api.chatStream("s", []);
  assert.equal(headers.Authorization, "Bearer k3y");
});
