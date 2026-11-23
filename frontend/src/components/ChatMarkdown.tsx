import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import './ChatMarkdown.css';

/** Raw HTML is never executed; react-markdown also filters unsafe URL protocols. */
export default function ChatMarkdown({ content }: { content: string }) {
  return <div className="chat-markdown"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml
    components={{
      table: ({ children }) => <div className="chat-markdown-table" role="region" aria-label="Bảng trong câu trả lời" tabIndex={0}><table>{children}</table></div>,
      a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
    }}
  >{content}</ReactMarkdown></div>;
}
