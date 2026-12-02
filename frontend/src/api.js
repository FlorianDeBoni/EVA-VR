/** Error returned by the API (status 0 = the API could not be reached). */
export class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
  }
}

const detailOf = (body) =>
  typeof body?.detail === "string" ? body.detail : JSON.stringify(body?.detail ?? body);

import { readEvents } from "./sse.js";

/** The chunks of a fetch body (a ReadableStream), as an async iterable. */
export async function* readChunks(body) {
  const reader = body.getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      yield value;
    }
  } finally {
    reader.releaseLock();
  }
}

/**
 * Thin client for the backend routes. Every call except the health probe carries
 * `Authorization: Bearer <apiKey>`. `fetchImpl` can be replaced in tests.
 */
export function createApi(baseUrl, fetchImpl = (...args) => fetch(...args), apiKey = "") {
  const url = (path) => `${baseUrl.replace(/\/$/, "")}${path}`;
  const withKey = (init = {}) => ({
    ...init,
    headers: { ...init.headers, ...(apiKey && { Authorization: `Bearer ${apiKey}` }) },
  });

  async function call(path, init) {
    let response;
    try {
      response = await fetchImpl(url(path), withKey(init));
    } catch {
      throw new ApiError(0, `Cannot reach the API at ${baseUrl}`);
    }
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, detailOf(body));
    return body;
  }

  return {
    /** GET /health/ready -> true when the API is up, never throws. */
    async health() {
      try {
        return (await fetchImpl(url("/health/ready"))).ok;
      } catch {
        return false;
      }
    },

    /**
     * An image of the API as an object URL usable in <img src>: a plain <img> cannot send the
     * API key, so the bytes are fetched with it. Release the URL with URL.revokeObjectURL.
     */
    async fetchImage(imageUrl) {
      let response;
      try {
        response = await fetchImpl(imageUrl, withKey());
      } catch {
        throw new ApiError(0, `Cannot reach the API at ${baseUrl}`);
      }
      if (!response.ok) throw new ApiError(response.status, `Image not available (${response.status})`);
      return URL.createObjectURL(await response.blob());
    },

    /** URL of a concept image: kind is "references", "images" or "validated". Show it with fetchImage. */
    conceptImageUrl(sessionId, kind, id) {
      return url(`/concept/${sessionId}/${kind}${id === undefined ? "" : `/${id}`}`);
    },

    /** POST /chat -> { session_id, step, reply, information, concept, spatial_design, detailed_design } */
    chat(sessionId, messages) {
      return call("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, messages }),
      });
    },

    /**
     * POST /chat with `stream: true` -> the same body as `chat`. `onToken(text)` is called with
     * each piece of the reply as the agent writes it; it is only a preview: the `reply` of the
     * returned body is the final one. Throws an ApiError if the turn fails, even midway.
     */
    async chatStream(sessionId, messages, onToken) {
      let response;
      try {
        response = await fetchImpl(
          url("/chat"),
          withKey({
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sessionId, messages, stream: true }),
          }),
        );
      } catch {
        throw new ApiError(0, `Cannot reach the API at ${baseUrl}`);
      }
      if (!response.ok) throw new ApiError(response.status, detailOf(await response.json().catch(() => null)));

      let done = null;
      for await (const { type, ...event } of readEvents(readChunks(response.body))) {
        if (type === "token") onToken?.(event.delta);
        else if (type === "done") done = event;
        else if (type === "error") throw new ApiError(502, event.detail);
      }
      if (!done) throw new ApiError(0, "The answer stopped before it was complete");
      return done;
    },

    /**
     * POST /detailed-design/{session}/validate -> the detailed design, now validated.
     * The final version without going through the chat. `version` defaults to the latest picture.
     * Throws an ApiError (409) saying why when it cannot be validated yet.
     */
    validateDetailedDesign(sessionId, version) {
      return call(`/detailed-design/${sessionId}/validate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version: version ?? null }),
      });
    },

    /** POST /speech/synthesize -> the spoken text as an audio Blob (the API's default voice). */
    async synthesize(text) {
      let response;
      try {
        response = await fetchImpl(
          url("/speech/synthesize"),
          withKey({
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text }),
          }),
        );
      } catch {
        throw new ApiError(0, `Cannot reach the API at ${baseUrl}`);
      }
      if (!response.ok) throw new ApiError(response.status, detailOf(await response.json().catch(() => null)));
      return response.blob();
    },

    /**
     * POST /speech/synthesize with `stream: true` -> { chunks, contentType }: `chunks` is an async
     * iterable of audio bytes (Uint8Array) that arrive while the API generates them. Aborting
     * `signal` stops the download.
     */
    async synthesizeStream(text, signal) {
      let response;
      try {
        response = await fetchImpl(
          url("/speech/synthesize"),
          withKey({
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text, stream: true }),
            signal,
          }),
        );
      } catch (error) {
        if (error.name === "AbortError") throw error;
        throw new ApiError(0, `Cannot reach the API at ${baseUrl}`);
      }
      if (!response.ok) throw new ApiError(response.status, detailOf(await response.json().catch(() => null)));
      return { chunks: readChunks(response.body), contentType: response.headers.get("Content-Type") };
    },

    /**
     * POST /speech/transcribe with `stream=true` -> the transcript text. `onDelta(text)` is called
     * with each piece of text as it is recognized. The API only streams with a gpt-4o-*-transcribe
     * model, otherwise this throws an ApiError.
     */
    async transcribeStream(blob, filename, onDelta) {
      const form = new FormData();
      form.append("file", blob, filename);
      form.append("stream", "true");
      let response;
      try {
        response = await fetchImpl(url("/speech/transcribe"), withKey({ method: "POST", body: form }));
      } catch {
        throw new ApiError(0, `Cannot reach the API at ${baseUrl}`);
      }
      if (!response.ok) throw new ApiError(response.status, detailOf(await response.json().catch(() => null)));

      let text = "";
      for await (const event of readEvents(readChunks(response.body))) {
        if (event.type === "transcript.text.delta") onDelta?.(event.delta);
        else if (event.type === "transcript.text.done") text = event.text;
      }
      return text;
    },

    /** POST /speech/transcribe -> the transcript text */
    async transcribe(blob, filename) {
      const form = new FormData();
      form.append("file", blob, filename);
      return (await call("/speech/transcribe", { method: "POST", body: form })).text;
    },
  };
}
