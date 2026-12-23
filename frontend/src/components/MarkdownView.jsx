import { Fragment } from "react";
import { Copy } from "lucide-react";

function renderInline(text) {
  const parts = [];
  const regex = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g;
  let lastIndex = 0;
  let match;
  let key = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(<Fragment key={key++}>{text.slice(lastIndex, match.index)}</Fragment>);
    }
    const token = match[0];
    if (token.startsWith("`")) {
      parts.push(
        <code key={key++} className="inline">
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("**")) {
      parts.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("[")) {
      const m = token.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
      if (m) {
        parts.push(
          <a key={key++} href={m[2]} target="_blank" rel="noreferrer">
            {m[1]}
          </a>
        );
      } else {
        parts.push(<Fragment key={key++}>{token}</Fragment>);
      }
    }
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    parts.push(<Fragment key={key++}>{text.slice(lastIndex)}</Fragment>);
  }
  return parts;
}

export default function MarkdownView({ content = "" }) {
  // Split fenced code blocks first so their contents stay literal.
  const segments = content.split(/(```[a-zA-Z0-9_+-]*\n[\s\S]*?```)/g);

  return (
    <div className="md-view">
      {segments.map((seg, idx) => {
        if (seg.startsWith("```") && seg.endsWith("```")) {
          const nl = seg.indexOf("\n");
          const lang = seg.slice(3, nl).trim() || "code";
          const code = seg.slice(nl + 1, -3);
          return (
            <div key={idx} className="md-code-block">
              <div className="md-code-head">
                <span>{lang}</span>
                <button
                  type="button"
                  className="btn-icon"
                  title="Copy code"
                  onClick={() => navigator.clipboard?.writeText(code)}
                >
                  <Copy size={13} />
                </button>
              </div>
              <pre>
                <code>{code}</code>
              </pre>
            </div>
          );
        }

        const lines = seg.split("\n");
        const nodes = [];
        let listItems = [];

        function flushList(key) {
          if (listItems.length > 0) {
            nodes.push(
              <ul key={`ul-${key}`}>
                {listItems.map((li, i) => (
                  <li key={i}>{renderInline(li)}</li>
                ))}
              </ul>
            );
            listItems = [];
          }
        }

        lines.forEach((line, i) => {
          const trimmed = line.trim();
          if (!trimmed) {
            flushList(i);
            return;
          }
          if (trimmed.startsWith("### ")) {
            flushList(i);
            nodes.push(<h3 key={i}>{renderInline(trimmed.slice(4))}</h3>);
          } else if (trimmed.startsWith("## ")) {
            flushList(i);
            nodes.push(<h2 key={i}>{renderInline(trimmed.slice(3))}</h2>);
          } else if (trimmed.startsWith("# ")) {
            flushList(i);
            nodes.push(<h1 key={i}>{renderInline(trimmed.slice(2))}</h1>);
          } else if (/^[-*]\s+/.test(trimmed)) {
            listItems.push(trimmed.slice(2));
          } else {
            flushList(i);
            nodes.push(<p key={i}>{renderInline(trimmed)}</p>);
          }
        });
        flushList("end");
        return <Fragment key={idx}>{nodes}</Fragment>;
      })}
    </div>
  );
}
