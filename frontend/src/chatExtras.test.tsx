// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import ChatExtras from './components/ChatExtras';
import { buildMockMetadata } from './services/chat';
import { useChatStore } from './store/chatStore';
import type { ChatViewMessage } from './types/chat';
let root: Root;
let container: HTMLDivElement;
const metadata = buildMockMetadata([{ role: 'user', content: 'LG T2310VBTN báo E10' }]);
const message: ChatViewMessage = { id: 'm', role: 'assistant', content: 'Test', status: 'complete', createdAt: '', ...metadata };
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute('open', ''); } });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value: function(this: HTMLDialogElement) { this.removeAttribute('open'); } });
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount()); container.remove(); vi.unstubAllGlobals(); useChatStore.setState({ threads: {} }); sessionStorage.clear();
});
async function render(value = message, demo = true) { await act(async () => root.render(<ChatExtras message={value} demo={demo} />)); }
it('adds RAG demo metadata for E10 and technician requests only', () => {
  expect(metadata.suggested_action?.payload).toMatchObject({ product_model: 'T2310VBTN', error_code: 'E10' });
  expect(metadata.citations?.[0].snippet).toContain('DỮ LIỆU MẪU');
  expect(buildMockMetadata([{ role: 'user', content: 'Tôi cần kỹ thuật viên' }]).suggested_action?.action).toBe('create_ticket');
  expect(buildMockMetadata([{ role: 'user', content: 'Xin chào' }])).toEqual({});
});
it('renders warning and opens source with snippet; closes and restores trigger focus', async () => {
  await render();
  expect(container.textContent).toContain('Cảnh báo an toàn');
  const trigger = container.querySelector('.chat-citation-pill') as HTMLButtonElement;
  trigger.focus();
  await act(async () => trigger.click());
  expect(container.querySelector('dialog[open]')?.textContent).toContain('DỮ LIỆU MẪU');
  expect(container.querySelector('dialog')?.textContent).toContain(metadata.citations![0].section_title);
  await act(async () => container.querySelector('dialog')!.dispatchEvent(new Event('cancel', { cancelable: true })));
  expect(container.querySelector('dialog')).toBeNull();
  expect(document.activeElement).toBe(trigger);
});
it('requires explicit confirmation and truthfully reports demo-only action', async () => {
  await render();
  expect(container.querySelector('[role=status]')).toBeNull();
  await act(async () => (container.querySelector('.chat-ticket-actions .primary-button') as HTMLButtonElement).click());
  expect(container.querySelector('[role=status]')?.textContent).toContain('Chưa tạo phiếu thật');
  expect(container.querySelector('.chat-ticket-actions')).toBeNull();
});
it('can dismiss a suggestion and disables real sending until an API is connected', async () => {
  await render(message, false);
  expect((container.querySelector('.chat-ticket-actions .primary-button') as HTMLButtonElement).disabled).toBe(true);
  await act(async () => (container.querySelector('.chat-ticket-actions .secondary-button') as HTMLButtonElement).click());
  expect(container.querySelector('[role=status]')?.textContent).toContain('Đã bỏ qua');
});
it('supports missing snippets and messages without optional fields', async () => {
  await render({ ...message, safety_warning: null, suggested_action: null, citations: [{ file_name: 'test.pdf', page_number: 1, doc_type: 'manual' }] });
  await act(async () => (container.querySelector('.chat-citation-pill') as HTMLButtonElement).click());
  expect(container.querySelector('dialog')?.textContent).toContain('Chưa có đoạn trích');
});
it('persists metadata on completed replies and does not add it to stopped replies', async () => {
  const store = useChatStore.getState();
  const id = store.startTurn('qa', 'E10');
  store.finish('qa', id, 'complete', metadata);
  await useChatStore.persist.rehydrate();
  expect(useChatStore.getState().threads.qa[1].citations).toEqual(metadata.citations);
  const stopped = store.startTurn('qa', 'E10');
  store.finish('qa', stopped, 'stopped');
  store.finish('qa', stopped, 'complete', metadata);
  expect(useChatStore.getState().threads.qa.at(-1)?.citations).toBeUndefined();
});
