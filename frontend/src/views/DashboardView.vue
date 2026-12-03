<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { api } from '@/api/client'
import Tag from 'primevue/tag'
import type { DashboardData } from '@/api/types'
import { useAsync } from '@/composables/useAsync'
import { DASH, dateRange, dateTime, money } from '@/utils/format'

const { data, loading, error, run } = useAsync<DashboardData>(() =>
  api.get<DashboardData>('/api/dashboard'),
)

const statusLabels: Record<string, string> = {
  new: 'Новая',
  needs_reply: 'Ждёт ответа',
  quoted: 'Подобрали вариант',
  ready_to_pay: 'Готова к оплате',
  won: 'Подтверждена',
  lost: 'Отказ',
}

function statusLabel(status: string | null): string {
  if (!status) return 'нет заявки'
  return statusLabels[status] ?? status
}

const statusSeverity = (
  status: string | null,
): 'success' | 'warn' | 'danger' | 'info' | 'secondary' => {
  if (status === 'won') return 'success'
  if (status === 'ready_to_pay') return 'info'
  if (status === 'lost') return 'danger'
  if (status === 'needs_reply') return 'warn'
  return 'secondary'
}

const readyLabel = computed(() =>
  (data.value?.counters.ready_to_pay ?? 0) === 1 ? 'готова к оплате' : 'готовы к оплате',
)

onMounted(run)
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Что происходит в сервисе сейчас: переписки, ответы бота и созданные заявки.
    </p>

    <div v-if="error" class="error-box">{{ error }}</div>
    <div v-else-if="loading && !data" class="empty">Загрузка…</div>

    <template v-if="data">
      <div class="grid grid--cards">
        <div class="stat">
          <div class="stat__value">{{ data.conversations }}</div>
          <div class="stat__label">переписок</div>
        </div>
        <div class="stat">
          <div class="stat__value">{{ data.messages_in }} / {{ data.messages_out }}</div>
          <div class="stat__label">сообщений от клиентов / от бота</div>
        </div>
        <div class="stat" :class="{ 'stat--warn': data.unanswered > 0 }">
          <div class="stat__value">{{ data.unanswered }}</div>
          <div class="stat__label">без ответа бота</div>
        </div>
        <div class="stat">
          <div class="stat__value">{{ data.counters.total ?? 0 }}</div>
          <div class="stat__label">заявок всего</div>
        </div>
        <div class="stat stat--ok">
          <div class="stat__value">{{ data.counters.ready_to_pay ?? 0 }}</div>
          <div class="stat__label">{{ readyLabel }}</div>
        </div>
      </div>

      <div class="grid grid--split" style="margin-top: 1.25rem">
        <section class="card">
          <h2 class="card__title">Подключённые каналы</h2>
          <div v-if="!data.channels.length" class="empty">Каналов пока нет</div>
          <ul v-else class="list">
            <li v-for="c in data.channels" :key="c.id" class="list__item">
              <div class="row row--between">
                <span>{{ c.display_name || c.provider }}</span>
                <span class="badge" :class="c.status === 'connected' ? 'badge--ok' : 'badge--off'">
                  {{ c.status === 'connected' ? 'включён' : 'выключен' }}
                </span>
              </div>
              <div class="muted small">{{ c.provider }}</div>
            </li>
          </ul>
        </section>

        <section class="card">
          <h2 class="card__title">Последние заявки</h2>
          <div v-if="!data.recent_leads.length" class="empty">
            Заявок пока нет. Напишите боту во вкладке «Диалог с ботом».
          </div>
          <div class="table-scroll">
          <table v-if="data.recent_leads.length" class="table">
            <thead>
              <tr>
                <th>Гость</th>
                <th>Вариант</th>
                <th class="num">Даты</th>
                <th class="num">Сумма</th>
                <th>Статус</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="lead in data.recent_leads" :key="lead.id">
                <td>{{ lead.guest_name }}</td>
                <td>
                  <div>{{ lead.unit_name || DASH }}</div>
                  <div v-if="lead.city" class="muted small">{{ lead.city }}</div>
                </td>
                <td class="num">{{ dateRange(lead.check_in, lead.check_out) }}</td>
                <td class="num">{{ money(lead.total_display) }}</td>
                <td>
                  <Tag :value="statusLabel(lead.status)" :severity="statusSeverity(lead.status)" />
                </td>
              </tr>
            </tbody>
          </table>
          </div>

          <div class="cards">
            <div v-for="lead in data.recent_leads" :key="lead.id" class="cards__item">
              <div class="cards__title">{{ lead.guest_name }}</div>
              <div class="cards__text">
                {{ lead.unit_name || DASH }}
                <template v-if="lead.city"> · {{ lead.city }}</template>
              </div>
              <div class="cards__row">
                <span class="cards__label">Даты</span>
                <span class="cards__value">{{ dateRange(lead.check_in, lead.check_out) }}</span>
              </div>
              <div class="cards__row">
                <span class="cards__label">Сумма</span>
                <span class="cards__value">{{ money(lead.total_display) }}</span>
              </div>
              <div class="cards__row">
                <span class="cards__label">Статус</span>
                <span class="cards__value">
                  <Tag :value="statusLabel(lead.status)" :severity="statusSeverity(lead.status)" />
                </span>
              </div>
            </div>
          </div>
          <RouterLink to="/leads" class="link">Все заявки →</RouterLink>
        </section>
      </div>

      <section class="card" style="margin-top: 1.25rem">
        <h2 class="card__title">Последние переписки</h2>
        <div v-if="!data.recent_conversations.length" class="empty">Переписок пока нет</div>
        <ul v-else class="list">
          <li v-for="conv in data.recent_conversations" :key="conv.id" class="list__item">
            <div class="row row--between">
              <div class="row">
                <RouterLink :to="`/conversations/${conv.id}`" class="link">
                  {{ conv.guest_name }}
                </RouterLink>
                <span class="badge badge--info">{{ conv.provider }}</span>
                <span class="badge">{{ statusLabel(conv.lead_status) }}</span>
              </div>
              <span class="muted small nowrap">{{ dateTime(conv.updated_at) }}</span>
            </div>
            <div class="muted snippet">{{ conv.last_message }}</div>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>

.small {
  font-size: 0.8rem;
}
</style>
