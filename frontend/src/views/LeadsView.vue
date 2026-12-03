<script setup lang="ts">
import { onMounted, ref } from 'vue'
import DataTable from 'primevue/datatable'
import Column from 'primevue/column'
import Button from 'primevue/button'
import Select from 'primevue/select'
import InputText from 'primevue/inputtext'
import Message from 'primevue/message'
import Tag from 'primevue/tag'
import { api } from '@/api/client'
import type { LeadSummary, LeadsResponse } from '@/api/types'
import { useAsync } from '@/composables/useAsync'
import { DASH, dateRange, dateTime, money, phone } from '@/utils/format'

const statusFilter = ref<string | null>(null)
const search = ref('')

const { data, loading, error, run } = useAsync<LeadsResponse>(() =>
  api.get<LeadsResponse>(
    statusFilter.value ? `/api/leads?status=${statusFilter.value}` : '/api/leads?limit=100',
  ),
)

const statusLabels: Record<string, string> = {
  new: 'Новая',
  needs_reply: 'Ждёт ответа',
  quoted: 'Подобрали вариант',
  ready_to_pay: 'Готова к оплате',
  won: 'Подтверждена',
  lost: 'Отказ',
}

const statusOptions = [
  { label: 'Все статусы', value: null },
  { label: 'Новые', value: 'new' },
  { label: 'Подобрали вариант', value: 'quoted' },
  { label: 'Готовы к оплате', value: 'ready_to_pay' },
  { label: 'Подтверждённые', value: 'won' },
  { label: 'Отказ', value: 'lost' },
]

const bookingLabels: Record<string, string> = {
  requested: 'запрошена',
  confirmed: 'подтверждена',
  draft: 'черновик',
  cancelled: 'отменена',
}

const severityFor = (status: string): 'success' | 'warn' | 'danger' | 'info' | 'secondary' => {
  if (status === 'won') return 'success'
  if (status === 'ready_to_pay') return 'info'
  if (status === 'lost') return 'danger'
  if (status === 'needs_reply') return 'warn'
  return 'secondary'
}

const bookingSeverity = (status: string | null): 'success' | 'warn' | 'danger' | 'secondary' => {
  if (status === 'confirmed') return 'success'
  if (status === 'cancelled') return 'danger'
  if (status === 'draft') return 'warn'
  return 'secondary'
}

const visible = (): LeadSummary[] => {
  const list = data.value?.leads ?? []
  const needle = search.value.trim().toLowerCase()
  if (!needle) return list
  return list.filter(
    (lead) =>
      (lead.guest_name ?? '').toLowerCase().includes(needle) ||
      (lead.unit_name ?? '').toLowerCase().includes(needle) ||
      (lead.city ?? '').toLowerCase().includes(needle),
  )
}

onMounted(run)
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Заявки, которые бот сохранил из диалогов. Подтверждение и оплата вне рамок этой
      версии: бронь создаётся со статусом «запрошена».
    </p>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <div class="toolbar">
      <div class="row">
        <InputText v-model="search" placeholder="Поиск по гостю, варианту, городу" style="min-width: 320px" />
        <Select
          v-model="statusFilter"
          :options="statusOptions"
          option-label="label"
          option-value="value"
          placeholder="Все статусы"
          style="min-width: 200px"
          @change="run"
        />
        <Button label="Обновить" icon="pi pi-refresh" severity="secondary" outlined @click="run" />
      </div>
      <span class="muted">Всего: {{ data?.counters.total ?? 0 }}</span>
    </div>

    <div class="table-scroll">
    <DataTable
      :value="visible()"
      :loading="loading"
      data-key="id"
      striped-rows
      paginator
      :rows="15"
      :rows-per-page-options="[15, 30, 50]"
      responsive-layout="scroll"
      empty-message="Заявок нет. Создайте её в диалоге с ботом."
    >
      <Column header="Гость" style="min-width: 150px">
        <template #body="{ data: lead }">
          <RouterLink :to="`/leads/${lead.id}`" class="link">{{ lead.guest_name }}</RouterLink>
          <div class="small" :class="lead.guest_phone ? 'mono muted' : 'muted'">
            {{ phone(lead.guest_phone) || 'телефон не указан' }}
          </div>
        </template>
      </Column>
      <Column header="Вариант" style="min-width: 170px">
        <template #body="{ data: lead }">
          <div v-if="lead.unit_name">{{ lead.unit_name }}</div>
          <div v-else class="muted">{{ DASH }}</div>
          <div v-if="lead.property_name" class="small muted">
            {{ lead.property_name }} · {{ lead.city }}
          </div>
        </template>
      </Column>
      <Column header="Даты" class="num">
        <template #body="{ data: lead }">{{ dateRange(lead.check_in, lead.check_out) }}</template>
      </Column>
      <Column header="Сумма" class="num">
        <template #body="{ data: lead }">{{ money(lead.total_display) }}</template>
      </Column>
      <Column header="Статус" style="min-width: 150px">
        <template #body="{ data: lead }">
          <Tag
            :value="statusLabels[lead.status] ?? lead.status"
            :severity="severityFor(lead.status)"
          />
        </template>
      </Column>
      <Column header="Бронь" style="min-width: 120px">
        <template #body="{ data: lead }">
          <Tag
            v-if="lead.booking_status"
            :value="bookingLabels[lead.booking_status] ?? lead.booking_status"
            :severity="bookingSeverity(lead.booking_status)"
          />
          <span v-else class="muted">{{ DASH }}</span>
        </template>
      </Column>
      <Column header="Создана" class="num">
        <template #body="{ data: lead }">{{ dateTime(lead.created_at) }}</template>
      </Column>
    </DataTable>
    </div>

    <div class="cards">
      <div v-for="lead in visible()" :key="lead.id" class="cards__item">
        <div class="cards__title">
          <RouterLink :to="`/leads/${lead.id}`" class="link">{{ lead.guest_name }}</RouterLink>
        </div>
        <div class="cards__row">
          <span class="cards__label">Телефон</span>
          <span class="cards__value" :class="lead.guest_phone ? 'mono' : 'muted'">
            {{ phone(lead.guest_phone) || 'не указан' }}
          </span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Вариант</span>
          <span class="cards__value">
            <template v-if="lead.unit_name">{{ lead.unit_name }}</template>
            <span v-else class="muted">{{ DASH }}</span>
            <div v-if="lead.property_name" class="small muted">
              {{ lead.property_name }} · {{ lead.city }}
            </div>
          </span>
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
            <Tag
              :value="statusLabels[lead.status] ?? lead.status"
              :severity="severityFor(lead.status)"
            />
          </span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Бронь</span>
          <span class="cards__value">
            <Tag
              v-if="lead.booking_status"
              :value="bookingLabels[lead.booking_status] ?? lead.booking_status"
              :severity="bookingSeverity(lead.booking_status)"
            />
            <span v-else class="muted">{{ DASH }}</span>
          </span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Создана</span>
          <span class="cards__value">{{ dateTime(lead.created_at) }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>

.small {
  font-size: 0.8rem;
}

/* Стили компонентов PrimeVue: атрибут scoped до них не доходит, поэтому
   запрет переноса задаём здесь, а не в общих стилях. */
:deep(.p-datatable .p-datatable-tbody > tr > td.num) {
  white-space: nowrap;
  text-align: right;
}

:deep(.p-datatable .p-datatable-thead > tr > th.num) {
  white-space: nowrap;
  text-align: right;
}

/* длинные подписи статусов не должны рваться на две строки */
:deep(.p-tag) {
  white-space: nowrap;
}
</style>
