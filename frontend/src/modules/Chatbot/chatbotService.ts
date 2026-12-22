import { apiFetch, getApiBaseUrl } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';

export interface ChatSourceRef {
  kind: string;
  label: string;
  detail?: string;
  timestamp?: string | null;
}

export interface ChatMessageItem {
  id: number | string;
  session_id: string;
  role: 'user' | 'assistant';
  content: string;
  sources: ChatSourceRef[];
  data_mode: string;
  timestamp: string;
  retryPrompt?: string;
}

export interface ChatbotStatusRes {
  name: string;
  ready: boolean;
  llm_configured: boolean;
  llm_verified?: boolean | null;
  llm_error?: string | null;
  provider: string;
  model: string;
  available_models?: string[];
  rag_indexed_chunks: number;
  rag_documents: string[];
  rate_limit_per_min: number;
}

export interface ChatMessageJsonRes {
  reply: string;
  session_id: string;
  message_id: number;
  provider: string;
  model: string;
  used_llm: boolean;
  llm_error?: string | null;
  data_mode: string;
  telemetry_timestamp?: string | null;
  sources: ChatSourceRef[];
  timestamp: string;
}

export const chatbotService = {
  getStatus: () => apiFetch<ChatbotStatusRes>('/api/chatbot/status'),

  getHistory: (sessionId = 'default') =>
    apiFetch<{ session_id: string; count: number; messages: ChatMessageItem[] }>(
      `/api/chatbot/history?session_id=${encodeURIComponent(sessionId)}`
    ),

  clearHistory: (sessionId = 'default') =>
    apiFetch<{ status: string; deleted: number }>(
      `/api/chatbot/history?session_id=${encodeURIComponent(sessionId)}`,
      { method: 'DELETE' }
    ),

  uploadRagDoc: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch<{ status: string; filename: string; indexed_chunks: number; warning?: string | null }>('/api/chatbot/rag/upload', {
      method: 'POST',
      body: fd,
    });
  },

  configureLLM: (payload: { provider: 'gemini' | 'openai'; api_key: string; model?: string; persist_to_env?: boolean }) =>
    apiFetch<{ status: string; verified?: boolean | null; llm_error?: string | null; available_models?: string[]; llm_configured: boolean; provider: string; model: string }>('/api/chatbot/config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  verifyConnection: () =>
    apiFetch<{ llm_configured: boolean; provider: string; model: string; verified: boolean; error?: string | null; available_models?: string[] }>(
      '/api/chatbot/verify',
      { method: 'POST' }
    ),

  sendMessage: (payload: { message: string; session_id?: string; include_rag?: boolean }) =>
    apiFetch<ChatMessageJsonRes>('/api/chatbot/message', {
      method: 'POST',
      body: JSON.stringify({
        message: payload.message,
        session_id: payload.session_id || 'default',
        stream: false,
        include_rag: payload.include_rag ?? true,
      }),
    }),

  async streamMessage(
    payload: { message: string; session_id?: string; include_rag?: boolean },
    handlers: {
      onDelta: (text: string) => void;
      onDone: (meta: { message_id?: number; data_mode?: string; used_llm?: boolean; llm_error?: string | null; sources?: ChatSourceRef[] }) => void;
    }
  ): Promise<void> {
    const { apiUrl, apiKey } = useAppStore.getState();
    const base = (apiUrl || getApiBaseUrl()).replace(/\/+$/, '');
    if (!base) {
      throw new Error('Backend API URL is not configured.');
    }
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (apiKey) headers['X-API-Key'] = apiKey;

    const resp = await fetch(`${base}/api/chatbot/message`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        message: payload.message,
        session_id: payload.session_id || 'default',
        stream: true,
        include_rag: payload.include_rag ?? true,
      }),
    });

    if (!resp.ok) {
      let msg = `HTTP ${resp.status}`;
      try {
        const j = await resp.json();
        msg = j.detail || j.message || msg;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }

    const reader = resp.body?.getReader();
    if (!reader) {
      throw new Error('Streaming response body unavailable.');
    }
    const decoder = new TextDecoder();
    let buffer = '';

    const handleLine = (line: string) => {
      const trimmed = line.trim();
      if (!trimmed.startsWith('data: ')) return;
      let evt: { type?: string; content?: string; error?: string; message_id?: number; data_mode?: string; used_llm?: boolean; llm_error?: string | null; sources?: ChatSourceRef[] };
      try {
        evt = JSON.parse(trimmed.slice(6));
      } catch {
        return;
      }
      if (evt.type === 'delta' && evt.content) {
        handlers.onDelta(evt.content);
      } else if (evt.type === 'done') {
        handlers.onDone(evt);
      } else if (evt.type === 'error') {
        throw new Error(evt.error || 'Streaming error from server');
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      for (const line of lines) {
        handleLine(line);
      }
    }
    if (buffer.trim()) {
      handleLine(buffer);
    }
  },
};
