# ADR-008: Next.js 15 + assistant-ui como Frontend

- **Status**: Accepted
- **Date**: 2026-02-21

---

## Context

O Life OS precisa de um frontend de chat que suporte streaming de tokens em tempo real, human-in-the-loop (confirmação antes de ações irreversíveis), múltiplos agentes com UX diferenciada por contexto, e gerenciamento de histórico de conversas por thread.

Os requisitos técnicos eram:

- **Streaming nativo**: exibir tokens do LLM em tempo real sem buffering
- **Integração com LangGraph**: consumir o protocolo de streaming do LangGraph Server sem adaptadores customizados
- **Human-in-the-loop**: suporte a interrupts do LangGraph — exibir prompt de confirmação quando o grafo pausa aguardando input do usuário
- **Thread management**: criar, listar e retomar conversas por `thread_id`
- **Componentes de UI polidos**: não queremos construir bolhas de mensagem, scroll automático e estados de loading do zero

A questão central era: framework React + biblioteca de chat ou solução all-in-one Python?

---

## Decision

Usaremos **Next.js 15 com App Router** como framework e **assistant-ui** como runtime de chat, com shadcn/ui para componentes base, Tailwind CSS v4 para styling e Zustand para client state.

### Por que Next.js mesmo sem necessidade de SEO

É válida a objeção: o Life OS é um servidor pessoal — não há SEO, não há SSR para conteúdo público, não há múltiplos usuários para escalar. Por que não Vite + React puro?

A resposta está no **ecossistema LangGraph**. O template oficial do LangGraph para frontend é Next.js:

```bash
npx create-assistant-ui@latest -t langgraph
```

Isso não é acidente. O assistant-ui, o LangGraph JS SDK, e os exemplos oficiais da LangChain são desenvolvidos e testados primariamente com Next.js App Router. Usar Vite + React puro significaria:

- Configurar manualmente roteamento, bundling e Server Components sem o tooling do Next.js
- Perder a integração do `useStream()` com Route Handlers do Next.js para o streaming SSE
- Ficar fora do caminho feliz da documentação — toda referência assume App Router

O overhead do Next.js (configuração inicial, conceito de Server vs Client Components) é pago uma única vez e traz vantagens concretas: Server Components para fetch inicial de threads sem waterfall, Route Handlers como camada de proxy para o LangGraph Server sem expor credenciais ao browser, e hot reload melhor em desenvolvimento.

### Template de bootstrap

```bash
npx create-assistant-ui@latest -t langgraph
cd my-app
pnpm install
pnpm dev
```

O template gera uma estrutura Next.js com assistant-ui pré-configurado para LangGraph, incluindo o `useStream()` hook e a configuração de streaming.

### Integração com LangGraph via `useStream()`

O assistant-ui conecta ao LangGraph Server via `useStream()` — hook que gerencia a conexão SSE, deserialização de eventos de streaming, e estado de mensagens:

```typescript
// frontend/src/app/chat/[threadId]/page.tsx
'use client'

import { useStream } from '@langchain/langgraph-sdk/react'
import { Thread } from '@assistant-ui/react'

export default function ChatPage({ params }: { params: { threadId: string } }) {
  const { messages, submit, isLoading, interrupt } = useStream({
    apiUrl: process.env.NEXT_PUBLIC_LANGGRAPH_API_URL,
    assistantId: 'supervisor',
    threadId: params.threadId,
    streamMode: ['messages', 'updates'],  // tokens + tool calls
  })

  return (
    <Thread
      messages={messages}
      onSubmit={submit}
      isLoading={isLoading}
      // Human-in-the-loop: exibe UI de confirmação quando grafo pausa
      interrupt={interrupt}
    />
  )
}
```

### Human-in-the-loop com interrupts do LangGraph

Quando o supervisor chama `interrupt()` para aguardar confirmação do usuário, o `useStream()` expõe o estado de interrupt e o assistant-ui renderiza automaticamente o prompt de confirmação:

```typescript
// frontend/src/components/chat/InterruptHandler.tsx
'use client'

import { useStream } from '@langchain/langgraph-sdk/react'

export function InterruptHandler() {
  const { interrupt, resume } = useStream({ ... })

  if (!interrupt) return null

  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
      <p className="text-sm font-medium text-amber-800">
        {interrupt.value.question}
      </p>
      <div className="mt-3 flex gap-2">
        <button onClick={() => resume({ action: 'confirm' })}>
          Confirmar
        </button>
        <button onClick={() => resume({ action: 'cancel' })}>
          Cancelar
        </button>
      </div>
    </div>
  )
}
```

### Gerenciamento de estado em 3 camadas

Cada camada tem responsabilidade exclusiva — sem sobreposição:

```
┌─────────────────────────────────────────────────────────────┐
│ Camada 1: useStream() — chat e streaming                     │
│  • Mensagens do thread atual                                 │
│  • Estado de loading / streaming / interrupt                 │
│  • Submissão de mensagens e resume de interrupts             │
├─────────────────────────────────────────────────────────────┤
│ Camada 2: Zustand — client state efêmero                     │
│  • Sidebar aberta/fechada                                    │
│  • Thread selecionado na lista                               │
│  • Preferências de UI (tema, tamanho de fonte)               │
├─────────────────────────────────────────────────────────────┤
│ Camada 3: TanStack Query — server state                      │
│  • Lista de threads (GET /threads)                           │
│  • Dados de domínio (metas, treinos, transações)             │
│  • Cache e invalidation automáticos                          │
└─────────────────────────────────────────────────────────────┘
```

```typescript
// frontend/src/store/ui.ts — Zustand para client state
import { create } from "zustand";

interface UIStore {
  sidebarOpen: boolean;
  selectedThreadId: string | null;
  setSidebarOpen: (open: boolean) => void;
  setSelectedThread: (id: string) => void;
}

export const useUIStore = create<UIStore>((set) => ({
  sidebarOpen: true,
  selectedThreadId: null,
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  setSelectedThread: (id) => set({ selectedThreadId: id }),
}));
```

```typescript
// frontend/src/lib/queries/threads.ts — TanStack Query para server state
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";

export function useThreads() {
  return useQuery({
    queryKey: ["threads"],
    queryFn: () => fetch("/api/threads").then((r) => r.json()),
    staleTime: 30_000,
  });
}

export function useCreateThread() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (agentSlug: string) =>
      fetch("/api/threads", {
        method: "POST",
        body: JSON.stringify({ agent_slug: agentSlug }),
      }).then((r) => r.json()),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["threads"] }),
  });
}
```

### Arquitetura de componentes — Server vs Client

```
app/
├── layout.tsx                    ← Server — providers globais
├── page.tsx                      ← Server — redirect para /chat
└── chat/
    ├── layout.tsx                ← Server — busca lista de threads (sem waterfall)
    ├── page.tsx                  ← Server — redirect para thread recente
    └── [threadId]/
        └── page.tsx              ← Server — metadata do thread

components/
├── chat/
│   ├── ChatPanel.tsx             ← 'use client' — useStream(), mensagens, input
│   ├── ThreadList.tsx            ← 'use client' — Zustand + TanStack Query
│   ├── InterruptHandler.tsx      ← 'use client' — resume() de interrupts
│   └── ToolCallDisplay.tsx       ← 'use client' — exibe tool calls em progresso
└── ui/                           ← shadcn/ui — Server-safe, sem hooks
```

Regra: `'use client'` apenas em leaf nodes que usam hooks. Server Components buscam dados e passam como props.

### shadcn/ui como base de componentes

```bash
pnpm dlx shadcn@latest init
pnpm dlx shadcn@latest add button input scroll-area separator sheet
```

Os componentes do shadcn/ui se integram com os slots de customização do assistant-ui:

```typescript
// frontend/src/components/chat/ChatPanel.tsx
'use client'

import { Thread, ThreadMessages, ThreadInput } from '@assistant-ui/react'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Button } from '@/components/ui/button'

export function ChatPanel() {
  return (
    <Thread.Root>
      <ScrollArea className="flex-1">
        <ThreadMessages />
      </ScrollArea>
      <ThreadInput>
        <ThreadInput.Submit asChild>
          <Button size="icon" variant="ghost">↑</Button>
        </ThreadInput.Submit>
      </ThreadInput>
    </Thread.Root>
  )
}
```

---

## Alternatives Considered

### 1. Vite + React puro (SPA sem framework)

React SPA bundlada com Vite, servida como arquivos estáticos pelo backend FastAPI:

```bash
npm create vite@latest frontend -- --template react-ts
```

**Razão para rejeição**: Sai do caminho feliz do ecossistema LangGraph/assistant-ui. O template oficial `npx create-assistant-ui@latest -t langgraph` gera Next.js — significa que toda a documentação, exemplos e issues da comunidade assumem App Router. Com Vite, seria necessário configurar manualmente o streaming SSE do LangGraph, o roteamento de threads via URL, e o proxy para o LangGraph Server (para não expor credenciais ao browser). O overhead de configuração supera o ganho de simplicidade do Vite. Além disso, Server Components do Next.js resolvem o problema de fetch inicial de dados sem waterfall de forma elegante — seria necessário reimplementar com `useEffect` no Vite.

---

### 2. Remix

Framework React com roteamento file-based e foco em web standards:

```bash
npx create-remix@latest
```

**Razão para rejeição**: Remix é excelente para aplicações com formulários complexos e mutações frequentes via `action` — não é o padrão de uso do Life OS, que é dominado por streaming unidirecional (LLM → cliente). O ecossistema de integrações de AI (Vercel AI SDK, assistant-ui, LangGraph JS) é centrado em Next.js, não em Remix. Migrar o template `create-assistant-ui -t langgraph` para Remix exigiria trabalho de adaptação sem benefício equivalente.

---

### 3. Streamlit (Python)

Interface de chat construída em Python puro, co-localizada com o backend:

```python
# app.py
import streamlit as st
from src.supervisor.graph import supervisor

st.title("Life OS")
if prompt := st.chat_input("Como posso ajudar?"):
    with st.chat_message("assistant"):
        st.write_stream(supervisor.stream(...))
```

**Razão para rejeição**: Streamlit oferece prototipagem rápida mas customização limitada — impossível implementar a UX de thread management, sidebar com histórico, human-in-the-loop com UI de confirmação e visualização de tool calls com os widgets disponíveis. O Streamlit re-executa o script Python inteiro a cada interação do usuário, tornando gerenciamento de estado complexo. Para um sistema pessoal que será usado diariamente, a qualidade de UX do assistant-ui + shadcn/ui justifica o frontend separado.

---

### 4. Gradio

Biblioteca Python para UIs de demo de ML, com suporte a chat:

```python
import gradio as gr

def chat(message, history):
    return supervisor.invoke(...)

gr.ChatInterface(chat).launch()
```

**Razão para rejeição**: Gradio é projetado para demos de modelos ML — não para produtos. Não suporta streaming nativo do LangGraph, human-in-the-loop com interrupts, nem customização de UX além do tema padrão. Thread management (criar, listar, retomar conversas) exigiria extensões não suportadas nativamente. O Gradio não é uma base adequada para um sistema pessoal de uso contínuo.

---

### 5. Chat UI do zero (React sem biblioteca)

Construir todos os componentes de chat — bolhas de mensagem, input, scroll automático, estados de loading — sem biblioteca:

```typescript
// Implementação hipotética do zero
function ChatMessage({ role, content }: Message) {
  return (
    <div className={cn("flex", role === "user" ? "justify-end" : "justify-start")}>
      <div className={cn("rounded-lg px-4 py-2", role === "user" ? "bg-blue-500" : "bg-gray-100")}>
        {content}
      </div>
    </div>
  )
}

function useStreamingChat(threadId: string) {
  // Implementar SSE, reconexão automática, deserialização de eventos do LangGraph...
  // ~500 linhas de código que o assistant-ui já implementou
}
```

**Razão para rejeição**: Reinventa soluções para problemas resolvidos: scroll automático para última mensagem, renderização incremental de streaming, cancelamento de geração em andamento, estados (idle / streaming / error / interrupt), suporte a Markdown no conteúdo, visualização de tool calls. O assistant-ui tem 200K+ downloads/mês no npm, está em desenvolvimento ativo e resolve todos esses problemas com API bem definida. O custo de manutenção de uma UI de chat custom supera qualquer vantagem de controle total para um projeto pessoal.

---

## Consequences

### Positivas

- **Bootstrap em minutos**: `npx create-assistant-ui@latest -t langgraph` gera um projeto funcional com streaming e integração LangGraph configurados — primeiro chat funcionando antes do fim do dia
- **Human-in-the-loop sem trabalho extra**: `useStream()` expõe o estado de interrupt do LangGraph automaticamente; basta renderizar a UI de confirmação
- **Estado separado por responsabilidade**: 3 camadas distintas sem sobreposição — `useStream()` para chat, Zustand para UI efêmera, TanStack Query para dados de servidor
- **Componentes shadcn/ui customizáveis**: ao contrário de bibliotecas de componentes que abstraem o CSS, shadcn/ui copia o código para o projeto — total controle sobre styling sem lutar contra especificidade CSS
- **Ecossistema alinhado**: Next.js + assistant-ui é o stack oficial do LangGraph para frontends — toda documentação, exemplo e issue da comunidade é aplicável diretamente

### Negativas

- **Overhead de Next.js para app local**: Server Components e App Router têm curva de aprendizado; para uma SPA simples sem SSR, o Next.js adiciona conceitos (Server vs Client boundary, Route Handlers) que não seriam necessários com Vite — custo pago uma vez na configuração inicial
- **Dependência de ecossistema jovem**: assistant-ui é relativamente novo (2024); a API pode ter breaking changes entre versões menores — mitigado com lock de versão no `package.json` e revisão do changelog antes de updates
- **`'use client'` como disciplina**: a regra de manter Server Components como padrão e `'use client'` apenas em leaf nodes requer atenção constante; um componente Client alto na árvore força todos os filhos a serem Client também — mitigado com ESLint rule que alerta sobre `'use client'` em componentes que não usam hooks
