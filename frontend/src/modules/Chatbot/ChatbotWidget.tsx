import { useState } from 'react';
import { Bot, MessageSquare } from 'lucide-react';
import { ChatWindow } from './ChatWindow';
import './chatbot.css';

export function ChatbotWidget() {
  const [open, setOpen] = useState(false);

  return (
    <>
      {open && <ChatWindow onClose={() => setOpen(false)} />}

      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="fixed bottom-5 right-5 z-[1200] inline-flex items-center gap-2 rounded-full border border-emerald-400/70 bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white shadow-xl shadow-emerald-950/60 hover:bg-emerald-500 transition"
        aria-label="Open DroneAI Assistant"
      >
        {open ? <MessageSquare className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
        <span>DroneAI Assistant</span>
      </button>
    </>
  );
}
