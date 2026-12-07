// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createStreamSmoother } from './lib/streamSmoother';
import Chat from './pages/Chat';
import * as chat from './services/chat';
import * as conversations from './services/conversations';
import { useAuthStore } from './store/authStore';
import { useChatStore } from './store/chatStore';

describe('createStreamSmoother', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('paces a large burst across multiple animation frames without splitting surrogate pairs', () => {
    const queue: Array<() => void> = [];
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
      queue.push(() => cb(performance.now()));
      return queue.length;
    });
    vi.stubGlobal('cancelAnimationFrame', vi.fn());

    const snapshots: string[] = [];
    const smoother = createStreamSmoother(text => snapshots.push(text), {
      minCharsPerFrame: 4,
      divisor: 4,
    });

    const burst = 'Xin chào 👋👋👋 đây là một đoạn văn bản khá dài để kiểm tra bộ làm mượt stream.';
    smoother.push(burst);

    while (queue.length > 0) {
      queue.shift()!();
    }

    expect(snapshots.length).toBeGreaterThan(2);
    expect(snapshots.at(-1)).toBe(burst);
    // Every intermediate snapshot must remain well-formed UTF-16 (no lone surrogate)
    const loneSurrogate = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;
    for (const snap of snapshots) {
      expect(loneSurrogate.test(snap)).toBe(false);
    }
  });

  it('flush delivers remaining text immediately and cancel drops queued tail', () => {
    vi.stubGlobal('requestAnimationFrame', () => 1);
    const cancelRaf = vi.fn();
    vi.stubGlobal('cancelAnimationFrame', cancelRaf);

    const updates: string[] = [];
    const smoother = createStreamSmoother(text => updates.push(text));
    smoother.push('Queued content');
    expect(smoother.getDisplayed()).toBe('');

    const flushed = smoother.flush();
    expect(flushed).toBe('Queued content');
    expect(updates).toEqual(['Queued content']);
    expect(cancelRaf).toHaveBeenCalledWith(1);

    smoother.push('Should be dropped');
    smoother.cancel();
    expect(smoother.getDisplayed()).toBe('Queued content');
  });
});

describe('Chat streaming performance', () => {
  let root: Root;
  let node: HTMLDivElement;
  let client: QueryClient;

  beforeEach(() => {
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
    useAuthStore.setState({
      token: 'qa',
      user: { id: 'perf-user', role: 'user', full_name: 'QA', email: 'qa@example.test' },
    });
    useChatStore.setState({ threads: {}, activeConversations: {} });
    vi.spyOn(conversations, 'getConversations').mockResolvedValue([]);
    node = document.createElement('div');
    document.body.appendChild(node);
    root = createRoot(node);
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    client.clear();
    node.remove();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    useAuthStore.setState({ token: null, user: null });
    useChatStore.setState({ threads: {}, activeConversations: {} });
    sessionStorage.clear();
  });

  it('does not write sessionStorage on every streamed token', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem');
    vi.spyOn(conversations, 'getMessages').mockResolvedValue([
      { id: 'db-1', conversationId: 'conv-1', role: 'assistant', content: 'A'.repeat(40), createdAt: '', status: 'complete' },
    ]);
    vi.spyOn(chat, 'streamChatMessage').mockImplementation(async (_request, options = {}) => {
      await options.onConversationMeta?.({ conversation_id: 'conv-1', title: 'Perf' });
      for (let i = 0; i < 40; i++) {
        await options.onToken?.({ content: 'A' });
      }
      await options.onDone?.({ status: 'completed' });
      return 'completed';
    });

    await act(async () => {
      root.render(
        <QueryClientProvider client={client}>
          <MemoryRouter>
            <Chat />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 20)); });

    setItemSpy.mockClear();
    await act(async () => {
      (node.querySelector('.chat-prompts button') as HTMLButtonElement).click();
    });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 40)); });

    // Start turn + conversation_meta + commit (append + finish) + history sync << 40 token writes
    expect(setItemSpy.mock.calls.length).toBeLessThan(10);
    expect(node.textContent).toContain('A'.repeat(40));
  });
});
