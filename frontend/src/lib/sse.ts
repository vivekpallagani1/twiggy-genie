import type { ParsedSSEEvent } from "./types";

/**
 * Incremental SSE parser supporting partial chunks, UTF-8 boundaries,
 * and multiple events per network chunk.
 */
export class IncrementalSSEParser {
  private buffer = "";

  push(chunkText: string): ParsedSSEEvent[] {
    this.buffer += chunkText.replace(/\r\n/g, "\n");
    const events: ParsedSSEEvent[] = [];

    let boundaryIdx = this.buffer.indexOf("\n\n");
    while (boundaryIdx !== -1) {
      const rawBlock = this.buffer.slice(0, boundaryIdx);
      this.buffer = this.buffer.slice(boundaryIdx + 2);
      const parsed = this.parseBlock(rawBlock);
      if (parsed) {
        events.push(parsed);
      }
      boundaryIdx = this.buffer.indexOf("\n\n");
    }
    return events;
  }

  flush(): ParsedSSEEvent[] {
    if (!this.buffer.trim()) {
      this.buffer = "";
      return [];
    }
    const parsed = this.parseBlock(this.buffer);
    this.buffer = "";
    return parsed ? [parsed] : [];
  }

  private parseBlock(rawBlock: string): ParsedSSEEvent | null {
    let eventName = "message";
    let eventId: string | undefined;
    const dataLines: string[] = [];

    for (const line of rawBlock.split("\n")) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("id:")) {
        eventId = line.slice(3).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return null;
    const joined = dataLines.join("\n");
    try {
      const data = JSON.parse(joined) as Record<string, unknown>;
      return { id: eventId, event: eventName, data };
    } catch {
      return { id: eventId, event: eventName, data: { raw: joined } };
    }
  }
}

export async function consumeSSEStream(
  response: Response,
  onEvent: (ev: ParsedSSEEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (!response.body) {
    throw new Error("Streaming response has no body.");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = new IncrementalSSEParser();

  try {
    while (true) {
      if (signal?.aborted) {
        await reader.cancel();
        break;
      }
      const { value, done } = await reader.read();
      if (done) {
        for (const ev of parser.push(decoder.decode())) {
          onEvent(ev);
        }
        for (const ev of parser.flush()) {
          onEvent(ev);
        }
        break;
      }
      const text = decoder.decode(value, { stream: true });
      for (const ev of parser.push(text)) {
        onEvent(ev);
      }
    }
  } finally {
    reader.releaseLock();
  }
}
