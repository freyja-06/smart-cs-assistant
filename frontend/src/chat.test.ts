// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

beforeEach(() => {
  sessionStorage.clear();
  vi.resetModules();
  vi.stubEnv('VITE_MOCK_AUTH', 'true');
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllEnvs(); });

describe('mock chat replies', () => {
  it('streams multiple chunks that reconstruct the full reply for every turn', async () => {
    vi.useFakeTimers();
    const { buildMockReply, streamChatReply } = await import('./services/chat');
    for (const content of ['Xin chào', 'Tôi muốn hỏi chính sách bảo hành']) {
      const history = [{ role: 'user' as const, content }];
      const chunks: string[] = [];
      const done = (async () => {
        for await (const chunk of streamChatReply(history, new AbortController().signal)) chunks.push(chunk);
      })();
      await vi.runAllTimersAsync();
      await done;
      expect(chunks.length).toBeGreaterThan(1);
      expect(chunks.join('')).toBe(buildMockReply(history));
    }
  });
  it('cancels during streaming and produces no later chunks', async () => {
    vi.useFakeTimers();
    const { streamChatReply } = await import('./services/chat');
    const controller = new AbortController();
    const chunks: string[] = [];
    const done = (async () => {
      try {
        for await (const chunk of streamChatReply([{ role: 'user', content: 'Máy giặt báo E10' }], controller.signal)) {
          chunks.push(chunk);
          if (chunks.length === 2) controller.abort();
        }
      } catch (error) {
        expect((error as DOMException).name).toBe('AbortError');
      }
    })();
    await vi.runAllTimersAsync();
    await done;
    expect(chunks).toHaveLength(2);
    expect(vi.getTimerCount()).toBe(0);
  });
  it('uses model context and does not invent a technical diagnosis or citation', async () => {
    const { buildMockReply } = await import('./services/chat');
    const answer = buildMockReply([
      { role: 'user', content: 'Model WM-INV-X200' },
      { role: 'assistant', content: 'Bạn cần hỗ trợ gì?' },
      { role: 'user', content: 'Máy đang báo E10' },
    ]);
    expect(answer).toContain('WM-INV-X200');
    expect(answer).toContain('E10');
    expect(answer).toContain('chưa kết luận nguyên nhân');
    expect(buildMockReply([{ role: 'user', content: 'Tôi cần kỹ thuật viên' }])).toContain('chưa tạo phiếu');
  });
  it('does not silently use mock replies when mock auth is disabled', async () => {
    vi.stubEnv('VITE_MOCK_AUTH', 'false'); vi.stubEnv('VITE_MOCK_CHAT', 'false');
    const { streamChatReply } = await import('./services/chat');
    await expect(streamChatReply([{ role: 'user', content: 'Xin chào' }], new AbortController().signal).next())
      .rejects.toThrow('Chat thật chưa được kết nối');
  });
});

describe('tab-scoped chat history', () => {
  it('isolates accounts, persists messages and marks interrupted replies as stopped after rehydration', async () => {
    const { useChatStore } = await import('./store/chatStore');
    const store = useChatStore.getState();
    const first = store.startTurn('user-a', 'Câu hỏi của A');
    store.appendToken('user-a', first, 'Đang trả lời A');
    const second = store.startTurn('user-b', 'Câu hỏi của B');
    store.appendToken('user-b', second, 'Trả lời B');
    store.finish('user-b', second, 'complete');
    await useChatStore.persist.rehydrate();
    expect(useChatStore.getState().threads['user-a'][1]).toMatchObject({ content: 'Đang trả lời A', status: 'stopped' });
    expect(useChatStore.getState().threads['user-b'][1]).toMatchObject({ content: 'Trả lời B', status: 'complete' });
    expect(sessionStorage.getItem('smart-cs-mock-chat')).toContain('Câu hỏi của A');
    store.clear('user-a');
    expect(useChatStore.getState().threads['user-a']).toEqual([]);
    expect(useChatStore.getState().threads['user-b']).toHaveLength(2);
  });
  it('ignores late tokens after stop or reset and caps retained history', async () => {
    const { useChatStore } = await import('./store/chatStore');
    const store = useChatStore.getState();
    const id = store.startTurn('a', 'Question');
    store.appendToken('a', id, 'Partial');
    store.finish('a', id, 'stopped');
    store.appendToken('a', id, 'Late token');
    expect(useChatStore.getState().threads.a[1].content).toBe('Partial');
    store.clear('a');
    store.appendToken('a', id, 'Ghost reply');
    expect(useChatStore.getState().threads.a).toEqual([]);
    for (let index = 0; index < 55; index++) {
      const reply = store.startTurn('a', 'Question ' + index);
      store.finish('a', reply, 'complete');
    }
    expect(useChatStore.getState().threads.a).toHaveLength(100);
    expect(useChatStore.getState().threads.a[0].content).toBe('Question 5');
  });
  it('rejects invalid persisted message shapes', async () => {
    sessionStorage.setItem('smart-cs-mock-chat', JSON.stringify({
      state: { threads: { a: [{ id: 'bad', content: 123, role: 'assistant' }], b: 'not-an-array' } }, version: 0,
    }));
    const { useChatStore } = await import('./store/chatStore');
    expect(useChatStore.getState().threads.a).toEqual([]);
    expect(useChatStore.getState().threads.b).toBeUndefined();
  });
});
