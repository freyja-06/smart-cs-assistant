import { memo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import './ChatMarkdown.css';

const markdownComponents: Components = {
  table: ({ children }) => <div className="chat-markdown-table" role="region" aria-label="Bảng trong câu trả lời" tabIndex={0}><table>{children}</table></div>,
  a: ({ href, children }) => {
    const opensNewTab = !!href && /^https?:\/\//i.test(href);
    return <a href={href} target={opensNewTab ? '_blank' : undefined} rel={opensNewTab ? 'noopener noreferrer' : undefined}>
      {children}{opensNewTab && <small className="chat-link-hint"> (mở tab mới ↗)</small>}
    </a>;
  },
};
const markdownPlugins = [remarkGfm];

/** Raw HTML is never executed; react-markdown also filters unsafe URL protocols. */
export default memo(function ChatMarkdown({ content }: { content: string }) {
  return <div className="chat-markdown"><ReactMarkdown remarkPlugins={markdownPlugins} skipHtml components={markdownComponents}>
    {content}
  </ReactMarkdown></div>;
});
