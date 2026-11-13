export interface SseEvent<T = Record<string, any>> {
  event: string;
  data: T;
}

export type SseStreamInput =
  | ReadableStream<Uint8Array | string>
  | AsyncIterable<Uint8Array | string>
  | null
  | undefined;

/**
 * Shared SSE stream parser.
 * Reads chunks from a web ReadableStream or AsyncIterable,
 * buffers them, splits by double newline (\n\n), and parses event/data lines.
 */
export async function* parseSseStream(
  body: SseStreamInput,
): AsyncGenerator<SseEvent> {
  if (!body) {
    return;
  }

  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const decodeChunk = (chunk: Uint8Array | string): string => {
    return typeof chunk === 'string'
      ? chunk
      : decoder.decode(chunk, { stream: true });
  };

  const processBuffer = function* (): Generator<SseEvent> {
    let boundary = buffer.indexOf('\n\n');
    while (boundary !== -1) {
      const rawFrame = buffer.slice(0, boundary).trim();
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf('\n\n');

      if (!rawFrame) continue;

      let eventName = 'message';
      const dataLines: string[] = [];

      for (const line of rawFrame.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length > 0) {
        const rawData = dataLines.join('\n');
        try {
          const parsed = JSON.parse(rawData) as Record<string, any>;
          yield { event: eventName, data: parsed };
        } catch {
          yield { event: eventName, data: { message: rawData } };
        }
      }
    }
  };

  if ('getReader' in body && typeof (body as any).getReader === 'function') {
    const reader = (body as ReadableStream<Uint8Array | string>).getReader();
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        if (value !== undefined) {
          buffer += decodeChunk(value);
          buffer = buffer.replace(/\r\n/g, '\n');
          for (const ev of processBuffer()) {
            yield ev;
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  } else if (
    Symbol.asyncIterator in body &&
    typeof (body as any)[Symbol.asyncIterator] === 'function'
  ) {
    for await (const chunk of body as AsyncIterable<Uint8Array | string>) {
      buffer += decodeChunk(chunk);
      buffer = buffer.replace(/\r\n/g, '\n');
      for (const ev of processBuffer()) {
        yield ev;
      }
    }
  }
}
