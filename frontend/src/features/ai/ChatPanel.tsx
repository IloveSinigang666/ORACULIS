import { useEffect, useRef, useState } from 'react'

import { api } from '../../lib/api'

interface Message {
  role: 'user' | 'assistant'
  content: string
  engine?: string
}

const QUICK_PROMPTS = [
  'Give me a situational overview of the last 24 hours',
  'Show earthquake activity during the past 24 hours',
  'Which sources are currently failing?',
]

export function ChatPanel({ engine }: { engine?: string }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const send = async (text: string) => {
    if (!text.trim() || busy) return
    const next: Message[] = [...messages, { role: 'user', content: text.trim() }]
    setMessages(next)
    setInput('')
    setBusy(true)
    try {
      const response = await api.aiChat(
        next.map((m) => ({ role: m.role, content: m.content })),
      )
      setMessages([
        ...next,
        { role: 'assistant', content: response.message, engine: response.engine },
      ])
    } catch (e) {
      setMessages([
        ...next,
        { role: 'assistant', content: `Request failed: ${e}`, engine: 'error' },
      ])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex h-full flex-col rounded-xl border border-slate-800 bg-[#1b1b1b]">
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="mt-10 text-center">
            <p className="text-sm text-slate-400">Ask about live platform intelligence.</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  onClick={() => send(prompt)}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:border-sky-500 hover:text-sky-300"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, i) => (
          <div
            key={i}
            className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            <div
              className={`max-w-[85%] rounded-xl px-4 py-2.5 text-sm ${
                m.role === 'user'
                  ? 'bg-sky-600/80 text-white'
                  : 'border border-slate-800 bg-slate-900 text-slate-200'
              }`}
            >
              <div className="whitespace-pre-wrap">{m.content}</div>
              {m.engine && m.role === 'assistant' && (
                <div className="mt-1 text-[10px] text-slate-500">engine: {m.engine}</div>
              )}
            </div>
          </div>
        ))}

        {busy && (
          <div className="flex justify-start">
            <div className="rounded-xl border border-slate-800 bg-slate-900 px-4 py-2.5 text-sm text-slate-500">
              thinking...
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="flex gap-2 border-t border-slate-800 p-3">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && send(input)}
          placeholder="Ask the assistant... (e.g. show quake activity past 24h)"
          className="input"
        />
        <button
          onClick={() => send(input)}
          disabled={busy}
          className="rounded-md bg-sky-600 px-4 py-1.5 text-sm text-white hover:bg-sky-500 disabled:opacity-50"
        >
          Send
        </button>
      </div>
      {engine && <div className="px-3 pb-2 text-[10px] text-slate-600">engine: {engine}</div>}
    </div>
  )
}
