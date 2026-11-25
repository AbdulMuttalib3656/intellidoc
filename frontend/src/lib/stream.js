import { authorizedFetch } from "./api";

/**
 * POST a question and read the server-sent events back.
 * handlers: { onMeta, onToken, onDone, onError }
 * Returns when the stream ends. Pass an AbortSignal to stop early.
 */
export async function streamAnswer(body, handlers, signal) {
  const res = await authorizedFetch("/chat/messages/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok) {
    let detail = "The assistant couldn't answer that. Please try again.";
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* not json */
    }
    handlers.onError?.(detail, res.status);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const event = /^event: (.*)$/m.exec(raw)?.[1];
      const data = /^data: (.*)$/m.exec(raw)?.[1];
      if (!event || data === undefined) continue;
      const payload = JSON.parse(data);
      if (event === "meta") handlers.onMeta?.(payload);
      else if (event === "token") handlers.onToken?.(payload.text);
      else if (event === "done") handlers.onDone?.(payload.message);
      else if (event === "error") handlers.onError?.(payload.detail);
    }
  }
}
