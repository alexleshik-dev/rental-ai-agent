<script setup lang="ts">
import { onMounted, ref } from 'vue'
import DataTable from 'primevue/datatable'
import Column from 'primevue/column'
import InputText from 'primevue/inputtext'
import Message from 'primevue/message'
import Select from 'primevue/select'
import Tag from 'primevue/tag'
import { api } from '@/api/client'
import type { ConversationSummary } from '@/api/types'
import { useAsync } from '@/composables/useAsync'
import { dateTime } from '@/utils/format'

const { data, loading, error, run } = useAsync<{
  conversations: ConversationSummary[]
  total: number
}>(() => api.get('/api/conversations?limit=100'))

const search = ref('')
const providerFilter = ref<string | null>(null)

const providerLabels: Record<string, string> = {
  telegram: 'Telegram',
  webchat: 'Веб-чат',
}

const providerOptions = [
  { label: 'Все каналы', value: null },
  { label: 'Веб-чат', value: 'webchat' },
  { label: 'Telegram', value: 'telegram' },
]

const visible = (): ConversationSummary[] => {
  const list = data.value?.conversations ?? []
  const needle = search.value.trim().toLowerCase()
  return list.filter((conv) => {
    if (providerFilter.value && conv.provider !== providerFilter.value) return false
    if (!needle) return true
    return (
      (conv.guest_name ?? '').toLowerCase().includes(needle) ||
      (conv.last_message ?? '').toLowerCase().includes(needle)
    )
  })
}

const when = (value: string): string => dateTime(value)

onMounted(run)
</script>

<template>
  <div class="page">
    <p class="page__hint">Все обращения клиентов по всем каналам.</p>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <div class="toolbar">
      <div class="row">
        <InputText v-model="search" placeholder="Поиск по гостю или тексту" style="min-width: 260px" />
        <Select
          v-model="providerFilter"
          :options="providerOptions"
          option-label="label"
          option-value="value"
          placeholder="Все каналы"
          style="min-width: 180px"
        />
      </div>
      <span class="muted">Всего: {{ data?.total ?? 0 }}</span>
    </div>

    <div class="table-scroll table-scroll--fixed">
    <DataTable
      :value="visible()"
      :loading="loading"
      data-key="id"
      striped-rows
      paginator
      :rows="15"
      :rows-per-page-options="[15, 30, 50]"
      responsive-layout="scroll"
      empty-message="Переписок нет"
    >
      <Column header="Гость" style="width: 12%">
        <template #body="{ data: conv }">
          <RouterLink :to="`/conversations/${conv.id}`" class="link">
            {{ conv.guest_name }}
          </RouterLink>
        </template>
      </Column>
      <Column header="Канал" style="width: 11%">
        <template #body="{ data: conv }">
          <Tag :value="providerLabels[conv.provider] ?? conv.provider" severity="secondary" />
        </template>
      </Column>
      <Column header="Последнее сообщение" style="width: 42%">
        <template #body="{ data: conv }">
          <span class="snippet">{{ conv.last_message }}</span>
        </template>
      </Column>
      <Column field="message_count" header="Сообщений" style="width: 12%" />
      <Column header="Заявка" style="width: 11%">
        <template #body="{ data: conv }">
          <Tag v-if="conv.lead_id" value="создана" severity="success" />
          <span v-else class="muted">нет</span>
        </template>
      </Column>
      <Column header="Обновлено" style="width: 12%; white-space: nowrap">
        <template #body="{ data: conv }">{{ when(conv.updated_at) }}</template>
      </Column>
    </DataTable>
    </div>

    <div class="cards">
      <div v-for="conv in visible()" :key="conv.id" class="cards__item">
        <div class="cards__title">
          <RouterLink :to="`/conversations/${conv.id}`" class="link">
            {{ conv.guest_name }}
          </RouterLink>
        </div>
        <div class="cards__row">
          <span class="cards__label">Канал</span>
          <span class="cards__value">
            <Tag :value="providerLabels[conv.provider] ?? conv.provider" severity="secondary" />
          </span>
        </div>
        <div class="cards__text cards__text--clamp">{{ conv.last_message }}</div>
        <div class="cards__row">
          <span class="cards__label">Сообщений</span>
          <span class="cards__value">{{ conv.message_count }}</span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Заявка</span>
          <span class="cards__value">
            <Tag v-if="conv.lead_id" value="создана" severity="success" />
            <span v-else class="muted">нет</span>
          </span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Обновлено</span>
          <span class="cards__value">{{ when(conv.updated_at) }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
</style>
