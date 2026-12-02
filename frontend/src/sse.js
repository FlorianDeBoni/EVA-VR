/**
 * The events of a server-sent event stream: `body` is an async iterable of bytes (see
 * `readChunks`) holding `data: <json>` lines separated by blank lines. Yields each parsed
 * event; a frame can be split between two chunks.
 */
export async function* readEvents(body) {
  const decoder = new TextDecoder();
  let pending = "";
  for await (const chunk of body) {
    pending += decoder.decode(chunk, { stream: true });
    const frames = pending.split("\n\n");
    pending = frames.pop(); // an unfinished frame waits for the next chunk
    for (const frame of frames) {
      const data = frame
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      if (data) yield JSON.parse(data);
    }
  }
}
