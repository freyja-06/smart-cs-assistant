// @vitest-environment jsdom
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import ChatMarkdown from './components/ChatMarkdown';

function render(content: string) {
  const element = document.createElement('div');
  element.innerHTML = renderToStaticMarkup(<ChatMarkdown content={content} />);
  return element;
}
it('renders headings, emphasis, lists, fenced code and GFM tables', () => {
  const element = render('# Guide\n\n**Important**\n\n- First\n- Second\n\n```js\nconst value = 1;\n```\n\n| Model | Code |\n| --- | --- |\n| LG | E10 |');
  expect(element.querySelector('h1')?.textContent).toBe('Guide');
  expect(element.querySelector('strong')?.textContent).toBe('Important');
  expect(element.querySelectorAll('li')).toHaveLength(2);
  expect(element.querySelector('pre code')?.textContent).toContain('const value = 1;');
  expect(element.querySelector('.chat-markdown-table td')?.textContent).toBe('LG');
});
it('does not execute HTML or allow javascript links', () => {
  const element = render('<script>alert(1)</script>\n\n[Unsafe](javascript:alert%281%29)\n\n[Docs](https://example.com)');
  expect(element.querySelector('script')).toBeNull();
  expect(element.querySelector('a')?.getAttribute('href')).not.toContain('javascript:');
  expect(element.querySelector('a[href="https://example.com"]')?.getAttribute('rel')).toBe('noopener noreferrer');
});
it('handles a partial streaming Markdown fragment', () => {
  expect(render('Answer\n\n**Still typing').textContent).toContain('Still typing');
});

it('announces new tabs for web links and keeps local and email links in the current context', () => {
  const element = render('[Web](https://example.com) [Local](/my-tickets) [Email](mailto:support@example.com)');
  const web = element.querySelector('a[href="https://example.com"]');
  expect(web?.getAttribute('target')).toBe('_blank');
  expect(web?.textContent).toContain('mở tab mới');
  expect(element.querySelector('a[href="/my-tickets"]')?.hasAttribute('target')).toBe(false);
  expect(element.querySelector('a[href^="mailto:"]')?.hasAttribute('target')).toBe(false);
});
