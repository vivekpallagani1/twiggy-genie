import { describe, expect, it } from "vitest";
import { IncrementalSSEParser, consumeSSEStream } from "@/lib/sse";

describe("IncrementalSSEParser", () => {
  it("parses partial chunks and multiple events in one chunk", () => {
    const parser = new IncrementalSSEParser();
    const first = parser.push('event: tool_start\ndata: {"tool":"search_rest');
    expect(first).toHaveLength(0);

    const second = parser.push(
      'aurants"}\n\nevent: tool_end\ndata: {"tool":"search_restaurants"}\n\n',
    );
    expect(second).toHaveLength(2);
    expect(second[0]).toEqual({
      id: undefined,
      event: "tool_start",
      data: { tool: "search_restaurants" },
    });
    expect(second[1]).toEqual({
      id: undefined,
      event: "tool_end",
      data: { tool: "search_restaurants" },
    });
  });

  it("handles multi-byte UTF-8 characters like ₹ split across chunks", async () => {
    const encoder = new TextEncoder();
    const fullBytes = encoder.encode(
      'event: text_delta\ndata: {"delta":"Total is ₹450"}\n\n',
    );
    // Split right in the middle of the 3-byte ₹ sequence
    const rupeeIndex = fullBytes.indexOf(0xe2);
    const part1 = fullBytes.slice(0, rupeeIndex + 1);
    const part2 = fullBytes.slice(rupeeIndex + 1);

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(part1);
        controller.enqueue(part2);
        controller.close();
      },
    });

    const events: Array<{ event: string; data: Record<string, unknown> }> = [];
    await consumeSSEStream(new Response(stream), (ev) => events.push(ev));
    expect(events).toHaveLength(1);
    expect(events[0].data.delta).toBe("Total is ₹450");
  });
});
