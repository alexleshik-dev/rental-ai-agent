<script setup lang="ts">
/** Одна заявка: параметры запроса, бронь и переписка, из которой она появилась. */
import { onMounted, ref } from 'vue'
import { bookingStatusLabel, leadStatusLabel } from '@/utils/labels'
import { useRoute } from 'vue-router'
import { api } from '@/api/client'
import type { LeadSummary } from '@/api/types'
import { phone } from '@/utils/format'

interface LeadDetail extends LeadSummary {
  messages?: { direction: 'inbound' | 'outbound'; body: string; created_at: string }[]
}

const route = useRoute()
const leadId = route.params.id as string

const lead = ref<LeadDetail | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)

function when(value?: string): string {
  if (!value) return ''
  return new Date(value).toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

onMounted(async () => {
  try {
    const data = await api.get<{ lead: LeadDetail }>(`/api/leads/${leadId}`)
    lead.value = data.lead
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось загрузить заявку'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="page">
    <RouterLink to="/leads" class="link">← Все заявки</RouterLink>

    <div v-if="error" class="error-box" style="margin-top: 1rem">{{ error }}</div>
    <div v-else-if="loading" class="empty">Загрузка…</div>

    <template v-else-if="lead">
      <div class="row row--between" style="margin-top: 0.75rem">
        <h2 class="page__title">Заявка от {{ lead.guest_name }}</h2>
        <span class="badge">{{ leadStatusLabel(lead.status) }}</span>
      </div>
      <p class="page__hint">Создана {{ when(lead.created_at) }}</p>

      <div class="grid grid--split">
        <section class="card">
          <h3 class="card__title">Параметры заявки</h3>
          <dl class="facts">
            <dt>Гость</dt><dd>{{ lead.guest_name }}</dd>
            <dt>Телефон</dt><dd>{{ phone(lead.guest_phone) || 'не указан' }}</dd>
            <dt>Объект</dt><dd>{{ lead.property_name || '—' }}</dd>
            <dt>Вариант</dt><dd>{{ lead.unit_name || '—' }}</dd>
            <dt>Город</dt><dd>{{ lead.city || '—' }}</dd>
            <dt>Даты</dt><dd>{{ lead.check_in || '—' }} → {{ lead.check_out || '—' }}</dd>
            <dt>Итоговая сумма</dt><dd>{{ lead.total_display || '—' }}</dd>
            <dt>Залог</dt><dd>{{ lead.deposit_minor ? `${lead.deposit_minor / 100} ₽` : '—' }}</dd>
            <dt>Бронь</dt><dd>{{ bookingStatusLabel(lead.booking_status) }}</dd>
          </dl>
        </section>

        <section class="card">
          <h3 class="card__title">Что бот понял из диалога</h3>
          <pre class="mono code">{{ JSON.stringify(lead.request, null, 2) }}</pre>
          <p class="muted" style="font-size: 0.82rem; margin-top: 0.5rem">
            Это поле rental_leads.request: параметры, собранные инструментом save_request.
          </p>
        </section>
      </div>

      <section class="card" style="margin-top: 1rem">
        <h3 class="card__title">Переписка, из которой появилась заявка</h3>
        <div class="chat">
          <div v-if="!lead.messages?.length" class="empty">Сообщений нет</div>
          <template v-for="(message, index) in lead.messages ?? []" :key="index">
            <div
              class="chat__bubble"
              :class="message.direction === 'inbound' ? 'chat__bubble--in' : 'chat__bubble--out'"
            >
              {{ message.body }}
            </div>
            <div class="chat__meta">{{ when(message.created_at) }}</div>
          </template>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>

.facts {
  display: grid;
  grid-template-columns: 150px 1fr;
  gap: 0.3rem 0.75rem;
  margin: 0;
  font-size: 0.9rem;
}

.facts dt {
  color: var(--cabinet-muted);
}

.facts dd {
  margin: 0;
}

.code {
  background: #f7f9fb;
  border: 1px solid var(--cabinet-border);
  border-radius: 8px;
  padding: 0.7rem;
  margin: 0;
  overflow-x: auto;
  font-size: 0.82rem;
}
</style>
