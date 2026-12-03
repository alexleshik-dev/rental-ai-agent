<script setup lang="ts">
/** Инструкция боту: то, что уходит в системный промпт перед каждым ответом. */
import { onMounted, ref } from 'vue'
import { api } from '@/api/client'
import type { AssistantSettings } from '@/api/types'

const instructions = ref('')
const greeting = ref('')
const isActive = ref(true)
const meta = ref<{ modelConfigured: boolean; updated_at: string | null } | null>(null)
const loading = ref(true)
const saving = ref(false)
const saved = ref(false)
const error = ref<string | null>(null)

const defaultInstruction = `Ты помощник сервиса посуточной аренды квартир.
Твоя задача: выяснить даты, число гостей и пожелания, подобрать подходящие варианты,
рассказать про цену, залог и правила, и оформить заявку, когда клиент выбрал вариант.
Тон: дружелюбный, короткий, без канцелярита. Отвечай на русском.
Скидки и особые условия не придумывай: если клиент просит скидку, скажи,
что передашь менеджеру.`

async function load(): Promise<void> {
  loading.value = true
  try {
    const data = await api.get<AssistantSettings>('/api/settings')
    instructions.value = data.instructions
    greeting.value = data.greeting
    isActive.value = data.is_active
    meta.value = { modelConfigured: data.model_configured, updated_at: data.updated_at }
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось загрузить настройки'
  } finally {
    loading.value = false
  }
}

async function save(): Promise<void> {
  saving.value = true
  saved.value = false
  error.value = null
  try {
    const data = await api.patch<AssistantSettings>('/api/settings', {
      instructions: instructions.value,
      greeting: greeting.value,
      is_active: isActive.value,
    })
    meta.value = { modelConfigured: data.model_configured, updated_at: data.updated_at }
    saved.value = true
    window.setTimeout(() => (saved.value = false), 2500)
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось сохранить'
  } finally {
    saving.value = false
  }
}

function useDefault(): void {
  instructions.value = defaultInstruction
}

onMounted(load)
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Инструкция подставляется боту перед каждым ответом. Правила про цены и данные
      добавляются автоматически, их переписывать не нужно.
    </p>

    <div v-if="error" class="error-box">{{ error }}</div>
    <div v-else-if="loading" class="empty">Загрузка…</div>

    <template v-else>
      <section class="card">
        <div class="row row--between">
          <h2 class="card__title" style="margin: 0">Инструкция</h2>
          <button class="btn" type="button" @click="useDefault">Подставить пример</button>
        </div>
        <textarea v-model="instructions" class="area" rows="14" />
      </section>

      <section class="card" style="margin-top: 1rem">
        <h2 class="card__title">Приветствие</h2>
        <input v-model="greeting" class="input input--wide" />
        <p class="muted" style="font-size: 0.82rem">
          Бот здоровается так, если диалог только начинается.
        </p>
      </section>

      <section class="card" style="margin-top: 1rem">
        <label class="check">
          <input v-model="isActive" type="checkbox" />
          <span>Бот принимает сообщения</span>
        </label>
        <p class="muted" style="font-size: 0.82rem">
          Если выключить, на новые сообщения бот отвечает, что приём приостановлен.
        </p>
      </section>

      <div class="footer">
        <button class="btn btn--primary" type="button" :disabled="saving" @click="save">
          {{ saving ? 'Сохраняю…' : 'Сохранить' }}
        </button>
        <span v-if="saved" class="ok">сохранено</span>
        <span v-if="meta" class="muted">
          языковая модель: {{ meta.modelConfigured ? 'подключена' : 'не настроена' }}
          · обновлено: {{ meta.updated_at || '—' }}
        </span>
      </div>
    </template>
  </div>
</template>

<style scoped>

.area,
.input {
  width: 100%;
  padding: 0.6rem 0.75rem;
  border: 1px solid var(--cabinet-border);
  border-radius: 8px;
  font-family: inherit;
  font-size: 0.92rem;
  line-height: 1.5;
  resize: vertical;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.94rem;
}

.footer {
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-top: 1rem;
}

.ok {
  color: #1d6b31;
  font-size: 0.9rem;
}
</style>
