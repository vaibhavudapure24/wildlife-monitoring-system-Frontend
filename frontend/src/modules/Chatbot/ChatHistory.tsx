import { useEffect, useRef } from 'react';
import { Bot } from 'lucide-react';
import { ChatMessage } from './ChatMessage';
import { SuggestedQuestions } from './SuggestedQuestions';
import type { ChatMessageItem } from './chatbotService';

export function ChatHistory({
  messages,
  isTyping,
  onSuggest,
  onRetry,
}: {
  messages: ChatMessageItem[];
  isTyping: boolean;
  onSuggest: (q: string) => void;
  onRetry?: (prompt: string) => void;
}) {
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isTyping]);

  return (
    <div className="flex-1 overflow-y-auto p-3 space-y-3 droneai-scroll">
      {messages.length === 0 ? (
        <div className="space-y-4 py-4">
          <div className="flex flex-col items-center text-center space-y-1.5">
            <div className="h-10 w-10 rounded-xl bg-emerald-500/20 border border-emerald-500/40 flex items-center justify-center">
              <Bot className="h-5 w-5 text-emerald-400" />
            </div>
            <div className="font-display text-sm font-bold text-slate-100">DroneAI Assistant</div>
            <p className="text-xs text-slate-400 max-w-xs">
              Real-time UAV telemetry, 4S2P BMS diagnostics, ROS 2 node health, YOLO11 wildlife records, and RAG docs.
            </p>
          </div>
          <SuggestedQuestions onSelect={onSuggest} disabled={isTyping} />
        </div>
      ) : (
        messages.map((m) => <ChatMessage key={m.id} message={m} onRetry={onRetry} />)
      )}

      {isTyping && (
        <div className="flex items-center gap-2 text-xs text-slate-400 pl-2">
          <div className="flex gap-1 rounded-xl bg-slate-900 border border-slate-700 px-3 py-2">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 droneai-typing-dot" />
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 droneai-typing-dot" />
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 droneai-typing-dot" />
          </div>
        </div>
      )}
      <div ref={endRef} />
    </div>
  );
}
