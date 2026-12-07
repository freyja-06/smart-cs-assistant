import { describe, it, expect } from 'vitest';
import { parseSseStream } from './sse.js';

describe('parseSseStream', () => {
  it('handles one frame split across two chunks', async () => {
    async function* generateChunks() {
      yield 'event: token\ndata: {"content":';
      yield ' "hello world"}\n\n';
    }

    const events = [];
    for await (const event of parseSseStream(generateChunks())) {
      events.push(event);
    }

    expect(events).toHaveLength(1);
    expect(events[0]).toEqual({
      event: 'token',
      data: { content: 'hello world' },
    });
  });

  it('handles two frames in one chunk', async () => {
    async function* generateChunks() {
      yield 'event: token\ndata: {"content":"a"}\n\nevent: token\ndata: {"content":"b"}\n\n';
    }

    const events = [];
    for await (const event of parseSseStream(generateChunks())) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: 'token', data: { content: 'a' } },
      { event: 'token', data: { content: 'b' } },
    ]);
  });

  it('handles CRLF line endings', async () => {
    async function* generateChunks() {
      yield 'event: token\r\ndata: {"content":"crlf test"}\r\n\r\n';
    }

    const events = [];
    for await (const event of parseSseStream(generateChunks())) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: 'token', data: { content: 'crlf test' } },
    ]);
  });

  it('handles non-JSON data by wrapping in { message: raw }', async () => {
    async function* generateChunks() {
      yield 'event: ping\ndata: raw string pong\n\n';
    }

    const events = [];
    for await (const event of parseSseStream(generateChunks())) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: 'ping', data: { message: 'raw string pong' } },
    ]);
  });

  it('handles multi-line data lines correctly', async () => {
    async function* generateChunks() {
      yield 'event: custom\ndata: {"line1":\ndata: 1}\n\n';
    }

    const events = [];
    for await (const event of parseSseStream(generateChunks())) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: 'custom', data: { line1: 1 } },
    ]);
  });

  it('works with web ReadableStream with Uint8Array chunks', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode('event: token\ndata: {"content":"from web stream"}\n\n'),
        );
        controller.close();
      },
    });

    const events = [];
    for await (const event of parseSseStream(stream)) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: 'token', data: { content: 'from web stream' } },
    ]);
  });

  it('handles null or undefined input gracefully', async () => {
    const eventsNull = [];
    for await (const event of parseSseStream(null)) {
      eventsNull.push(event);
    }
    expect(eventsNull).toEqual([]);

    const eventsUndefined = [];
    for await (const event of parseSseStream(undefined)) {
      eventsUndefined.push(event);
    }
    expect(eventsUndefined).toEqual([]);
  });

  it('handles CRLF split across chunk boundaries and standalone CR endings', async () => {
    async function* generateSplitCrLf() {
      yield 'event: token\r';
      yield '\ndata: {"content":"split"}\r';
      yield '\n\r';
      yield '\nevent: done\rdata: {"status":"completed"}\r\r';
    }

    const events = [];
    for await (const event of parseSseStream(generateSplitCrLf())) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: 'token', data: { content: 'split' } },
      { event: 'done', data: { status: 'completed' } },
    ]);
  });
});
