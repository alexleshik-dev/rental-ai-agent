<script setup lang="ts">
/** Диалог с ботом: сообщение клиента проходит тот же путь, что и в реальном канале. */
import { nextTick, onMounted, ref, watch } from 'vue'
import { api } from '@/api/client'
import type { WebChatReply } from '@/api/types'

interface Bubble {
  direction: 'inbound' | 'outbound'
  body: string
  toolCalls?: { name: string; arguments: Record<string, unknown> }[]
  fallback?: boolean
  at: string
}

const STORAGE_KEY = 'rental-agent-demo-conversation'

/** Что бот сделал, человеческим языком. Клиенту незачем читать имена функций. */
const TOOL_LABELS: Record<string, string> = {
  save_request: 'запомнил пожелания',
  search_units: 'поискал варианты',
  unit_details: 'посмотрел детали варианта',
  calc_price: 'посчитал стоимость',
  search_knowledge: 'поискал в базе знаний',
  create_booking_request: 'оформил заявку',
  list_cities: 'посмотрел список городов',
}

function toolSummary(calls: { name: string }[]): string {
  const labels = calls.map((c) => TOOL_LABELS[c.name] ?? 'поработал с данными')
  const unique = [...new Set(labels)]
  return `Бот ${unique.join(', ')}`
}

const conversationId = ref('')
const text = ref('')
const sending = ref(false)
const error = ref<string | null>(null)
const bubbles = ref<Bubble[]>([])
const chatEl = ref<HTMLElement | null>(null)
const field = ref<HTMLTextAreaElement | null>(null)

function clock(): string {
  return new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
}

function newConversation(): void {
  const id = `cabinet-${Date.now().toString(36)}`
  window.localStorage.setItem(STORAGE_KEY, id)
  conversationId.value = id
  bubbles.value = []
}

async function loadHistory(): Promise<void> {
  const saved = window.localStorage.getItem(STORAGE_KEY)
  conversationId.value = saved || ''
  if (!conversationId.value) return
  try {
    const data = await api.get<{ messages: { direction: 'inbound' | 'outbound'; body: string }[] }>(
      `/api/webchat/messages?conversation_id=${encodeURIComponent(conversationId.value)}`,
    )
    bubbles.value = data.messages.map((m) => ({
      direction: m.direction,
      body: m.body,
      at: '',
    }))
  } catch {
    // истории нет: это нормально для новой переписки
  }
}

async function send(): Promise<void> {
  const body = text.value.trim()
  if (!body || sending.value) return
  if (!conversationId.value) newConversation()

  bubbles.value.push({ direction: 'inbound', body, at: clock() })
  text.value = ''
  sending.value = true
  error.value = null
  await scrollDown()

  try {
    const result = await api.post<WebChatReply>('/api/webchat/messages', {
      conversation_id: conversationId.value,
      text: body,
    })
    bubbles.value.push({
      direction: 'outbound',
      body: result.reply,
      toolCalls: result.tool_calls,
      fallback: result.used_fallback,
      at: clock(),
    })
    if (result.error) error.value = `замечание сервера: ${result.error}`
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось отправить сообщение'
  } finally {
    sending.value = false
    await scrollDown()
  }
}

async function scrollDown(): Promise<void> {
  await nextTick()
  // лента сообщений растёт целиком, внутренней прокрутки нет: листается страница
  const el = chatEl.value
  const last = el?.lastElementChild as HTMLElement | null
  if (last) last.scrollIntoView({ block: 'end' })
}

/**
 * Поле ввода растёт под текст, чтобы длинное сообщение было видно целиком.
 *
 * Высоту пересчитываем по изменению самого текста, а не по нажатию клавиши:
 * текст подставляется и кнопкой-примером, и при возврате к диалогу, тогда
 * события ввода не происходит и поле остаётся однострочным.
 */
function fitField(): void {
  const el = field.value
  if (!el) return
  el.style.height = 'auto'
  // Пустое поле остаётся в одну строку: подсказку не считаем за текст.
  if (!el.value) return
  el.style.height = `${el.scrollHeight}px`
}

watch(text, () => nextTick(fitField))


const examples = [
  'Нужна квартира на двоих с 20 по 23 ноября, до 5000 рублей за ночь. Что можете предложить?',
  'А какой залог и во сколько заезд?',
  'Есть ли вариант с парковкой? Какой минимальный срок?',
]

function useExample(value: string): void {
  text.value = value
}

onMounted(async () => {
  await loadHistory()
  if (!conversationId.value) newConversation()
  await nextTick()
  fitField()
})
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Демонстрационный канал. Сообщение проходит тот же путь, что и из Telegram:
      ядро диалога, инструменты, база и языковая модель. Внизу видно, какие
      инструменты вызвал бот.
    </p>

    <div class="toolbar">
      <div class="row chat__session">
        <span class="muted">Переписка:</span>
        <code class="mono">{{ conversationId }}</code>
      </div>
      <div class="row">
        <button class="btn" type="button" @click="newConversation">Новая переписка</button>
      </div>
    </div>

    <div ref="chatEl" class="chat">
      <div v-if="!bubbles.length" class="chat__intro">
        <i class="pi pi-comments chat__intro-icon" aria-hidden="true" />
        <div class="chat__intro-text">
          Напишите боту как клиент: он подберёт варианты из каталога, посчитает
          стоимость и оформит заявку.
        </div>
        <div class="chat__intro-examples">
          <button
            v-for="example in examples"
            :key="example"
            class="chip"
            type="button"
            @click="useExample(example)"
          >
            {{ example }}
          </button>
        </div>
      </div>

      <template v-for="(bubble, index) in bubbles" :key="index">
        <div
          class="chat__bubble"
          :class="bubble.direction === 'inbound' ? 'chat__bubble--in' : 'chat__bubble--out'"
        >
          {{ bubble.body }}
        </div>
        <details
          v-if="bubble.toolCalls && bubble.toolCalls.length"
          class="tool-call"
        >
          <summary class="tool-call__summary">
            <i class="pi pi-bolt" aria-hidden="true" />
            {{ toolSummary(bubble.toolCalls) }}
          </summary>
          <div class="tool-call__raw mono">
            <div v-for="(call, i) in bubble.toolCalls" :key="i">
              → {{ call.name }}({{ JSON.stringify(call.arguments) }})
            </div>
          </div>
        </details>
        <div v-if="bubble.at" class="chat__meta">{{ bubble.at }}</div>
      </template>

      <div v-if="sending" class="chat__meta chat__typing">бот печатает…</div>
    </div>

    <div v-if="error" class="error-box" style="margin-top: 0.5rem">{{ error }}</div>

    <form class="chat__composer" @submit.prevent="send">
      <textarea
        ref="field"
        v-model="text"
        class="area chat__field"
        rows="1"
        placeholder="Напишите сообщение…"
        :disabled="sending"
        @keydown.enter.exact.prevent="send"
      />
      <button
        class="btn btn--primary chat__send"
        type="submit"
        :disabled="sending || !text.trim()"
        aria-label="Отправить сообщение"
      >
        <span class="chat__send-label">Отправить</span>
        <i class="pi pi-send chat__send-icon" aria-hidden="true" />
      </button>
    </form>

  </div>
</template>

<style scoped>

.chat__intro {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
  margin: auto;
  padding: 1.25rem;
  max-width: 520px;
  color: var(--cabinet-muted);
  font-size: 0.92rem;
  line-height: 1.5;
  text-align: center;
}

.chat__intro-icon {
  font-size: 1.7rem;
  color: #b9c6d4;
}

.chat__intro-text {
  max-width: 42ch;
}

.chat__intro-examples {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  width: 100%;
  margin-top: 0.25rem;
}

.chat__field {
  flex: 1;
  min-height: 2.6rem;
  resize: none;
  /* Прокрутки внутри поля нет: поле растёт под текст, листается страница. */
  overflow: hidden;
}

.chat__send {
  align-self: flex-end;
  white-space: nowrap;
}

.chat__send-icon {
  display: none;
}

/* На телефоне служебный номер переписки скрыт: он нужен только при отладке. */
@media (max-width: 700px) {
  .chat__session {
    display: none;
  }
}

/* На телефоне кнопка занимает меньше места: поле ввода важнее. */
@media (max-width: 700px) {
  .chat__send-label {
    display: none;
  }

  .chat__send-icon {
    display: inline;
  }

  .chat__send {
    padding: 0.65rem 0.9rem;
  }
}

.chip {
  border: 1px solid var(--cabinet-border);
  background: #fff;
  border-radius: var(--cabinet-radius-sm);
  padding: 0.5rem 0.75rem;
  font-size: 0.85rem;
  cursor: pointer;
  color: #3d4756;
  text-align: left;
  line-height: 1.4;
  transition: border-color 0.14s ease, background 0.14s ease;
}

.chip:hover {
  border-color: var(--cabinet-accent);
  background: #f7f9fc;
}
</style>
