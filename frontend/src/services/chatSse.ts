/** SSE framing only: UTF-8, LF/CRLF/CR, comments and multiline data. */
export interface SSEFrame { event: string; data: Record<string, unknown> }
export async function* readEvents(body: ReadableStream<Uint8Array>, signal: AbortSignal, ignoreMalformed: (event: string) => boolean = () => false): AsyncGenerator<SSEFrame> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let event = '';
  let data: string[] = [];
  let frameSize = 0;
  const abort = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener('abort', abort, { once: true });
  try {
    if (signal.aborted) return;
    while (!signal.aborted) {
      const chunk = await reader.read();
      if (signal.aborted) return;
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      let index: number;
      while ((index = buffer.search(/[\r\n]/)) >= 0) {
        if (buffer[index] === '\r' && index === buffer.length - 1 && !chunk.done) break;
        const line = buffer.slice(0, index);
        const width = buffer[index] === '\r' && buffer[index + 1] === '\n' ? 2 : 1;
        buffer = buffer.slice(index + width);
        frameSize += line.length;
        if (frameSize > 1_048_576) throw new Error('SSE frame vượt quá dung lượng cho phép.');
        if (!line) {
          const name = event || 'message';
          const lines = data;
          event = ''; data = []; frameSize = 0;
          if (!lines.length) continue;
          let parsed: unknown;
          try { parsed = JSON.parse(lines.join('\n')); }
          catch {
            if (ignoreMalformed(name)) continue;
            throw new Error('SSE chứa JSON không hợp lệ.');
          }
          if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
            if (ignoreMalformed(name)) continue;
            throw new Error('SSE payload phải là một object.');
          }
          yield { event: name, data: parsed as Record<string, unknown> };
          if (signal.aborted) return;
        } else if (!line.startsWith(':')) {
          const colon = line.indexOf(':');
          const field = colon < 0 ? line : line.slice(0, colon);
          let value = colon < 0 ? '' : line.slice(colon + 1);
          if (value.startsWith(' ')) value = value.slice(1);
          if (field === 'event') event = value;
          if (field === 'data') data.push(value);
        }
      }
      if (buffer.length + frameSize > 1_048_576) throw new Error('SSE frame vượt quá dung lượng cho phép.');
      // Per SSE protocol, an unterminated frame is not dispatched at EOF.
      if (chunk.done) return;
    }
  } finally {
    signal.removeEventListener('abort', abort);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
