<script setup lang="ts">
/** Один диалог: что писал клиент и что ответил бот. */
import { onMounted, ref } from 'vue'
import { bookingStatusLabel, leadStatusLabel } from '@/utils/labels'
import { dateRange } from '@/utils/format'
import { useRoute } from 'vue-router'
import { api } from '@/api/client'
import type { ChatMessage, ConversationSummary, LeadSummary } from '@/api/types'

const route = useRoute()
const conversationId = route.params.id as string

const conversation = ref<ConversationSummary | null>(null)
const messages = ref<ChatMessage[]>([])
const lead = ref<LeadSummary | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)

function when(value?: string): string {
  if (!value) return ''
  return new Date(value).toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const data = await api.get<{
      conversation: ConversationSummary
      messages: ChatMessage[]
      lead: LeadSummary | null
    }>(`/api/conversations/${conversationId}`)
    conversation.value = data.conversation
    messages.value = data.messages
    lead.value = data.lead
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось загрузить переписку'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <RouterLink to="/conversations" class="link">← Все переписки</RouterLink>

    <div v-if="error" class="error-box" style="margin-top: 1rem">{{ error }}</div>
    <div v-else-if="loading" class="empty">Загрузка…</div>

    <template v-else-if="conversation">
      <h2 class="page__title" style="margin-top: 0.75rem">
        {{ conversation.guest_name }}
      </h2>
      <p class="page__hint">
        Канал: {{ conversation.provider }} ·
        внутренний id: <code class="mono">{{ conversation.external_conversation_id }}</code>
      </p>

      <div v-if="lead" class="lead-card">
        <div class="row row--between">
          <strong>Заявка по этой переписке</strong>
          <span class="badge">{{ leadStatusLabel(lead.status) }}</span>
        </div>
        <div class="lead-card__grid">
          <div><span class="muted">Вариант:</span> {{ lead.property_name }} / {{ lead.unit_name }}</div>
          <div><span class="muted">Город:</span> {{ lead.city || '—' }}</div>
          <div><span class="muted">Даты:</span> {{ dateRange(lead.check_in, lead.check_out) }}</div>
          <div><span class="muted">Сумма:</span> {{ lead.total_display || '—' }}</div>
          <div><span class="muted">Бронь:</span> {{ bookingStatusLabel(lead.booking_status) }}</div>
          <div>
            <RouterLink :to="`/leads/${lead.id}`" class="link">Открыть заявку →</RouterLink>
          </div>
        </div>
      </div>

      <div class="chat">
        <div v-if="!messages.length" class="empty">Сообщений нет</div>
        <template v-for="(message, index) in messages" :key="message.id ?? index">
          <div
            class="chat__bubble"
            :class="message.direction === 'inbound' ? 'chat__bubble--in' : 'chat__bubble--out'"
          >
            {{ message.body }}
          </div>
          <div class="chat__meta">
            {{ when(message.created_at) }}
            <span v-if="message.direction === 'outbound'">
              · доставка: {{ message.status }}
            </span>
            <span v-else>· клиент</span>
          </div>
        </template>
      </div>
    </template>
  </div>
</template>

<style scoped>

.lead-card {
  background: #fff;
  border: 1px solid var(--cabinet-border);
  border-radius: 12px;
  padding: 0.9rem 1rem;
  margin-bottom: 1rem;
}

.lead-card__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 0.4rem 1rem;
  margin-top: 0.6rem;
  font-size: 0.9rem;
}
</style>
