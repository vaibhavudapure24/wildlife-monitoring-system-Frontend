import { useEffect, useState } from 'react';
import { Bot, FileUp, KeyRound, Loader2, Maximize2, Minimize2, RefreshCw, Trash2, Wifi, WifiOff, X } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useAppStore } from '@/store/useAppStore';
import { ChatHistory } from './ChatHistory';
import { ChatInput } from './ChatInput';
import { chatbotService, type ChatbotStatusRes, type ChatMessageItem } from './chatbotService';

export function ChatWindow({
  onClose,
}: {
  onClose: () => void;
}) {
  const { apiUrl, apiKey, backendOnline, pushToast } = useAppStore();
  const [fullScreen, setFullScreen] = useState(false);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [isTyping, setIsTyping] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [statusInfo, setStatusInfo] = useState<ChatbotStatusRes | null>(null);
  const [showKeyPanel, setShowKeyPanel] = useState(false);
  const [googleApiKey, setGoogleApiKey] = useState('');
  const [geminiModel, setGeminiModel] = useState('gemini-flash-lite-latest');

  async function refreshStatusAndHistory() {
    const [st, hist] = await Promise.all([
      chatbotService.getStatus().catch(() => null),
      chatbotService.getHistory('default').catch(() => null),
    ]);
    if (st) {
      setStatusInfo(st);
      if (st.model && st.llm_configured) setGeminiModel(st.model);
    }
    if (hist) setMessages(hist.messages);
  }

  useEffect(() => {
    void refreshStatusAndHistory();
  }, [apiUrl, apiKey]);

  async function handleVerifyLLM() {
    setIsVerifying(true);
    try {
      const res = await chatbotService.verifyConnection();
      const st = await chatbotService.getStatus().catch(() => null);
      if (st) setStatusInfo(st);
      pushToast({
        title: res.verified ? `Gemini verified (${res.model})` : 'External LLM unavailable',
        description: res.verified ? 'API key authenticated successfully.' : res.error || 'Check API key permissions.',
        variant: res.verified ? 'success' : 'warning',
      });
    } catch (e) {
      pushToast({ title: 'Verification failed', description: (e as Error).message, variant: 'destructive' });
    } finally {
      setIsVerifying(false);
    }
  }

  async function handleSend(question: string) {
    const userMsg: ChatMessageItem = {
      id: `u-${Date.now()}`,
      session_id: 'default',
      role: 'user',
      content: question,
      sources: [],
      data_mode: 'USER',
      timestamp: new Date().toISOString(),
    };
    const tempBotId = `a-${Date.now()}`;
    setMessages((prev) => [...prev, userMsg]);
    setIsTyping(true);

    let streamedText = '';
    try {
      try {
        await chatbotService.streamMessage(
          { message: question, session_id: 'default', include_rag: true },
          {
            onDelta: (delta) => {
              streamedText += delta;
              setMessages((prev) => {
                const exists = prev.some((m) => m.id === tempBotId);
                if (!exists) {
                  return [
                    ...prev,
                    {
                      id: tempBotId,
                      session_id: 'default',
                      role: 'assistant',
                      content: streamedText,
                      sources: [],
                      data_mode: 'SYSTEM',
                      timestamp: new Date().toISOString(),
                    },
                  ];
                }
                return prev.map((m) => (m.id === tempBotId ? { ...m, content: streamedText } : m));
              });
            },
            onDone: (meta) => {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === tempBotId
                    ? {
                        ...m,
                        id: meta.message_id ?? tempBotId,
                        data_mode: meta.data_mode ?? 'SYSTEM',
                        sources: meta.sources ?? [],
                      }
                    : m
                )
              );
              setStatusInfo((prev) =>
                prev
                  ? {
                      ...prev,
                      llm_verified: meta.used_llm ? true : meta.llm_error ? false : prev.llm_verified,
                      llm_error: meta.used_llm ? null : (meta.llm_error ?? prev.llm_error),
                    }
                  : prev
              );
            },
          }
        );
      } catch (streamErr) {
        if (streamedText.trim()) {
          throw streamErr;
        }
      }

      if (!streamedText.trim()) {
        const res = await chatbotService.sendMessage({ message: question, session_id: 'default', include_rag: true });
        setMessages((prev) => [
          ...prev.filter((m) => m.id !== tempBotId),
          {
            id: res.message_id,
            session_id: res.session_id,
            role: 'assistant',
            content: res.reply,
            sources: res.sources || [],
            data_mode: res.data_mode || 'SYSTEM',
            timestamp: res.timestamp || new Date().toISOString(),
          },
        ]);
        setStatusInfo((prev) =>
          prev ? { ...prev, llm_verified: res.used_llm, llm_error: res.llm_error ?? null } : prev
        );
      }
    } catch (e) {
      const errMsg = (e as Error).message || 'Request failed';
      pushToast({ title: 'DroneAI query failed', description: errMsg, variant: 'destructive' });
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempBotId),
        {
          id: `err-${Date.now()}`,
          session_id: 'default',
          role: 'assistant',
          content: `**Connection/Auth Error:** ${errMsg}\n\nCheck Backend URL & API Key in **Settings**, or click **Retry** below.`,
          sources: [],
          data_mode: 'ERROR',
          timestamp: new Date().toISOString(),
          retryPrompt: question,
        },
      ]);
    } finally {
      setIsTyping(false);
    }
  }

  async function handleClear() {
    try {
      await chatbotService.clearHistory('default');
      setMessages([]);
      pushToast({ title: 'Chat history cleared', variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Could not clear history', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function handleRagUpload(file?: File) {
    if (!file) return;
    try {
      const res = await chatbotService.uploadRagDoc(file);
      const st = await chatbotService.getStatus();
      setStatusInfo(st);
      pushToast({
        title: res.warning ? `Uploaded ${res.filename} (0 text chunks)` : `Indexed ${res.filename}`,
        description: res.warning || `${res.indexed_chunks} RAG chunks searchable`,
        variant: res.warning ? 'warning' : 'success',
      });
    } catch (e) {
      pushToast({ title: 'RAG upload failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function handleSaveGoogleKey() {
    const key = googleApiKey.trim();
    if (!key) return;
    setIsVerifying(true);
    try {
      const res = await chatbotService.configureLLM({
        provider: 'gemini',
        api_key: key,
        model: geminiModel,
        persist_to_env: true,
      });
      setGoogleApiKey('');
      const st = await chatbotService.getStatus();
      setStatusInfo(st);
      if (res.verified === false) {
        pushToast({
          title: `Google key saved, but Gemini returned an error`,
          description: res.llm_error || 'Verify Generative Language API is enabled for this key.',
          variant: 'warning',
        });
      } else {
        setShowKeyPanel(false);
        pushToast({
          title: `Google Gemini connected (${res.model})`,
          description: 'Verified and stored securely in backend environment only.',
          variant: 'success',
        });
      }
    } catch (e) {
      pushToast({ title: 'Failed to connect Google API key', description: (e as Error).message, variant: 'destructive' });
    } finally {
      setIsVerifying(false);
    }
  }

  return (
    <div
      className={`fixed z-[1300] flex flex-col border border-slate-700 bg-slate-950/95 backdrop-blur-xl shadow-2xl ${
        fullScreen
          ? 'inset-4 rounded-2xl'
          : 'bottom-20 right-4 w-[calc(100vw-2rem)] sm:w-[440px] h-[560px] max-h-[80vh] rounded-2xl'
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 border-b border-slate-800">
        <div className="flex items-center gap-2 min-w-0">
          <Bot className="h-4 w-4 text-emerald-400 shrink-0" />
          <div className="truncate">
            <div className="font-display text-xs font-bold text-slate-100 flex items-center gap-1.5">
              <span>DroneAI Assistant</span>
              {backendOnline ? (
                <Wifi className="h-3 w-3 text-emerald-400" aria-label="Backend online" />
              ) : (
                <WifiOff className="h-3 w-3 text-rose-400" aria-label="Backend offline" />
              )}
            </div>
            <div className="text-[10px] font-mono-tech text-slate-400 truncate">
              {statusInfo
                ? `${statusInfo.llm_verified === true ? 'Gemini Verified' : statusInfo.llm_error ? 'Gemini Error · Local Active' : statusInfo.provider} | RAG ${statusInfo.rag_indexed_chunks}`
                : 'Connecting...'}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <Badge
            variant={statusInfo?.llm_verified === true ? 'default' : 'outline'}
            className={`text-[10px] hidden sm:inline-flex ${
              statusInfo?.llm_verified === false || statusInfo?.llm_error ? 'border-amber-500/60 text-amber-300' : ''
            }`}
          >
            {statusInfo?.llm_verified === true
              ? statusInfo.model
              : statusInfo?.llm_error
                ? 'GEMINI UNAVAILABLE'
                : statusInfo?.llm_configured
                  ? statusInfo.provider
                  : 'GROUNDED RAG'}
          </Badge>
          <button
            type="button"
            onClick={() => void handleVerifyLLM()}
            disabled={isVerifying}
            className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300 disabled:opacity-50"
            title="Verify Gemini / Chatbot connection"
          >
            {isVerifying ? <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-400" /> : <RefreshCw className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => setShowKeyPanel((s) => !s)}
            className={`p-1.5 rounded-lg hover:bg-slate-800 ${statusInfo?.llm_configured ? 'text-emerald-400' : 'text-amber-300'}`}
            title="Connect Google Gemini API Key"
          >
            <KeyRound className="h-3.5 w-3.5" />
          </button>
          <label
            className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300 cursor-pointer"
            title="Upload PDF/MD manual to RAG"
          >
            <FileUp className="h-3.5 w-3.5" />
            <input type="file" accept=".pdf,.md,.txt,.yaml,.yml" className="hidden" onChange={(e) => void handleRagUpload(e.target.files?.[0])} />
          </label>
          <button type="button" onClick={() => void handleClear()} className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300" title="Clear conversation">
            <Trash2 className="h-3.5 w-3.5" />
          </button>
          <button type="button" onClick={() => setFullScreen((f) => !f)} className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300" title="Toggle fullscreen">
            {fullScreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>
          <button type="button" onClick={onClose} className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300" title="Minimize">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* History */}
      {showKeyPanel && (
        <div className="px-3.5 py-2.5 border-b border-slate-800 bg-slate-900/90 space-y-2 text-xs">
          <div className="font-semibold text-emerald-300">Connect Google Gemini API Key (Backend Only)</div>
          <div className="flex flex-wrap gap-1.5">
            <input
              type="password"
              name="droneai_gemini_api_key"
              autoComplete="new-password"
              value={googleApiKey}
              onChange={(e) => setGoogleApiKey(e.target.value)}
              placeholder="Paste Google Gemini key (AIza...)"
              className="flex-1 min-w-[160px] rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs font-mono-tech text-slate-100"
            />
            <select
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs font-mono-tech text-slate-100"
            >
              {Array.from(
                new Set(['gemini-flash-lite-latest', 'gemini-3.1-flash-lite-preview', 'gemini-2.5-flash', ...(statusInfo?.available_models || [])])
              ).map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            <Button type="button" size="sm" onClick={() => void handleSaveGoogleKey()} disabled={isVerifying || !googleApiKey.trim()}>
              {isVerifying ? 'Checking...' : 'Connect'}
            </Button>
          </div>
          <div className="text-[10px] text-slate-400">
            Stored in backend <code>.env</code> (`GEMINI_API_KEY`); never exposed in frontend code or browser storage.
          </div>
        </div>
      )}
      {statusInfo?.llm_error && (
        <div className="px-3.5 py-2 border-b border-amber-500/30 bg-amber-500/10 text-[11px] text-amber-200 flex items-start justify-between gap-2">
          <div className="leading-snug">
            <span className="font-semibold text-amber-300">Gemini API Issue:</span> {statusInfo.llm_error} — Grounded local telemetry/RAG replies remain active.
          </div>
          <button
            type="button"
            onClick={() => setShowKeyPanel(true)}
            className="shrink-0 underline text-amber-300 hover:text-amber-100"
          >
            Update Key
          </button>
        </div>
      )}
      <ChatHistory messages={messages} isTyping={isTyping} onSuggest={(q) => void handleSend(q)} onRetry={(q) => void handleSend(q)} />

      {/* Quick Guidance Chips during active conversations */}
      {messages.length > 0 && (
        <div className="px-3 py-1.5 border-t border-slate-800/80 flex flex-wrap gap-1.5">
          {[
            { label: 'Guide me', prompt: 'Guide me step by step on how to use this system' },
            { label: 'Fix Gemini Key', prompt: 'How to fix and connect the Google Gemini API key?' },
            { label: 'Viva Q&A', prompt: 'Prepare me for my final-year project Viva Q&A' },
            { label: 'Battery Safe?', prompt: 'What is my battery status and is it safe?' },
          ].map((chip) => (
            <button
              key={chip.label}
              type="button"
              disabled={isTyping}
              onClick={() => void handleSend(chip.prompt)}
              className="rounded-md border border-slate-700/80 bg-slate-900/70 px-2 py-0.5 text-[10px] text-slate-300 hover:border-emerald-500/50 hover:text-emerald-300 disabled:opacity-50"
            >
              {chip.label}
            </button>
          ))}
        </div>
      )}

      {/* Input */}
      <div className="p-3 border-t border-slate-800">
        <ChatInput onSend={(txt) => void handleSend(txt)} disabled={isTyping} />
      </div>
    </div>
  );
}
