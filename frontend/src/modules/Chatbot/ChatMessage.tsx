import { useState, type ReactNode } from 'react';
import { Bot, Check, Copy, RotateCcw, User } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import type { ChatMessageItem } from './chatbotService';

function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*|_[^_]+_)/g);
  return parts.map((p, idx) => {
    if (p.startsWith('`') && p.endsWith('`') && p.length >= 2) {
      return (
        <code key={idx} className="rounded bg-slate-800 px-1 py-0.5 font-mono-tech text-[11px] text-emerald-300">
          {p.slice(1, -1)}
        </code>
      );
    }
    if (p.startsWith('**') && p.endsWith('**') && p.length >= 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-100">
          {p.slice(2, -2)}
        </strong>
      );
    }
    if (p.startsWith('_') && p.endsWith('_') && p.length >= 3) {
      return (
        <em key={idx} className="italic text-slate-300">
          {p.slice(1, -1)}
        </em>
      );
    }
    return <span key={idx}>{p}</span>;
  });
}

function CodeBlock({ code, lang }: { code: string; lang?: string }) {
  const [copiedCode, setCopiedCode] = useState(false);
  return (
    <div className="rounded-lg bg-black/80 border border-slate-700 overflow-hidden">
      <div className="flex items-center justify-between px-2.5 py-1 bg-slate-900/90 border-b border-slate-800 text-[10px] font-mono-tech text-slate-400">
        <span>{lang || 'code'}</span>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard?.writeText(code);
            setCopiedCode(true);
            window.setTimeout(() => setCopiedCode(false), 1200);
          }}
          className="inline-flex items-center gap-1 hover:text-emerald-300"
        >
          {copiedCode ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
          {copiedCode ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="p-2.5 overflow-x-auto font-mono-tech text-[11px] text-emerald-300">
        <code>{code}</code>
      </pre>
    </div>
  );
}

function MarkdownContent({ content }: { content: string }) {
  const segments = content.split(/(```[\s\S]*?```)/g);
  return (
    <div className="space-y-1.5 text-xs leading-relaxed">
      {segments.map((seg, i) => {
        if (seg.startsWith('```') && seg.endsWith('```')) {
          const langMatch = seg.slice(3, -3).match(/^([a-zA-Z0-9_-]+)\n([\s\S]*)$/);
          const lang = langMatch?.[1];
          const inner = langMatch ? langMatch[2] : seg.slice(3, -3);
          return <CodeBlock key={i} code={inner.trimEnd()} lang={lang} />;
        }
        return (
          <div key={i} className="space-y-1">
            {seg.split('\n').map((line, li) => {
              if (!line.trim()) return <div key={li} className="h-1" />;
              if (line.startsWith('### ') || line.startsWith('## ') || line.startsWith('# ')) {
                const heading = line.replace(/^#{1,3}\s+/, '');
                return <div key={li} className="font-display font-bold text-emerald-300 text-xs pt-0.5">{renderInline(heading)}</div>;
              }
              if (/^\s*[-*]\s+/.test(line)) {
                return (
                  <div key={li} className={`flex gap-1.5 ${line.startsWith('  ') ? 'pl-4' : 'pl-1'}`}>
                    <span className="text-emerald-400">•</span>
                    <span>{renderInline(line.replace(/^\s*[-*]\s+/, ''))}</span>
                  </div>
                );
              }
              if (/^\s*\d+\.\s+/.test(line)) {
                const m = line.match(/^\s*(\d+\.)\s+(.*)$/);
                return (
                  <div key={li} className="flex gap-1.5 pl-1">
                    <span className="text-emerald-400 font-mono-tech">{m?.[1]}</span>
                    <span>{renderInline(m?.[2] || line)}</span>
                  </div>
                );
              }
              if (line.startsWith('> ')) {
                return (
                  <blockquote key={li} className="border-l-2 border-emerald-500/50 pl-2 text-slate-300 italic">
                    {renderInline(line.slice(2))}
                  </blockquote>
                );
              }
              return <div key={li}>{renderInline(line)}</div>;
            })}
          </div>
        );
      })}
    </div>
  );
}

export function ChatMessage({
  message,
  onRetry,
}: {
  message: ChatMessageItem;
  onRetry?: (prompt: string) => void;
}) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === 'user';
  const isErr = message.data_mode === 'ERROR';

  function handleCopy() {
    void navigator.clipboard?.writeText(message.content);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className={`flex gap-2.5 ${isUser ? 'justify-end' : 'justify-start'}`}>
      {!isUser && (
        <div className="h-7 w-7 rounded-lg bg-emerald-500/20 border border-emerald-500/40 flex items-center justify-center shrink-0 mt-0.5">
          <Bot className="h-4 w-4 text-emerald-400" />
        </div>
      )}

      <div
        className={`max-w-[85%] rounded-xl px-3 py-2.5 border ${
          isUser
            ? 'bg-sky-600/20 border-sky-500/40 text-slate-100'
            : 'bg-slate-900/90 border-slate-700/80 text-slate-200'
        }`}
      >
        <MarkdownContent content={message.content} />

        {!isUser && message.sources && message.sources.length > 0 && (
          <div className="mt-2 pt-1.5 border-t border-slate-800 flex flex-wrap gap-1">
            {message.sources.slice(0, 4).map((s, idx) => (
              <Badge key={idx} variant={s.kind === 'rag_document' ? 'default' : 'outline'} className="text-[10px] py-0 px-1.5">
                {s.label}
              </Badge>
            ))}
          </div>
        )}

        <div className="mt-1.5 flex items-center justify-between gap-3 text-[10px] font-mono-tech text-slate-400">
          <span>
            {message.timestamp ? new Date(message.timestamp).toLocaleTimeString() : 'Now'}
            {!isUser && message.data_mode ? ` · ${message.data_mode}` : ''}
          </span>
          {!isUser && (
            <div className="inline-flex items-center gap-2">
              {isErr && message.retryPrompt && onRetry && (
                <button
                  type="button"
                  onClick={() => onRetry(message.retryPrompt!)}
                  className="inline-flex items-center gap-1 text-amber-300 hover:text-amber-200 transition"
                  title="Retry request"
                >
                  <RotateCcw className="h-3 w-3" />
                  Retry
                </button>
              )}
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1 hover:text-emerald-300 transition"
                title="Copy response"
              >
                {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                {copied ? 'Copied' : 'Copy'}
              </button>
            </div>
          )}
        </div>
      </div>

      {isUser && (
        <div className="h-7 w-7 rounded-lg bg-sky-500/20 border border-sky-500/40 flex items-center justify-center shrink-0 mt-0.5">
          <User className="h-4 w-4 text-sky-400" />
        </div>
      )}
    </div>
  );
}
