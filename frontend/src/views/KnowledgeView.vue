<script setup lang="ts">
/** База типовых вопросов: бот ищет здесь ответы инструментом search_knowledge. */
import { onMounted, ref } from 'vue'
import { api } from '@/api/client'
import type { KnowledgeEntry } from '@/api/types'

const entries = ref<KnowledgeEntry[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const showInactive = ref(false)

const question = ref('')
const answer = ref('')
const editingId = ref<string | null>(null)
const saving = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    const data = await api.get<{ entries: KnowledgeEntry[] }>(
      showInactive.value ? '/api/knowledge?all=1' : '/api/knowledge',
    )
    entries.value = data.entries
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось загрузить базу знаний'
  } finally {
    loading.value = false
  }
}

function startEdit(entry: KnowledgeEntry): void {
  editingId.value = entry.id
  question.value = entry.question
  answer.value = entry.answer
}

function resetForm(): void {
  editingId.value = null
  question.value = ''
  answer.value = ''
}

async function save(): Promise<void> {
  if (!question.value.trim() || !answer.value.trim()) {
    error.value = 'нужны и вопрос, и ответ'
    return
  }
  saving.value = true
  error.value = null
  try {
    if (editingId.value) {
      await api.patch(`/api/knowledge/${editingId.value}`, {
        question: question.value,
        answer: answer.value,
      })
    } else {
      await api.post('/api/knowledge', { question: question.value, answer: answer.value })
    }
    resetForm()
    await load()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось сохранить'
  } finally {
    saving.value = false
  }
}

async function remove(entry: KnowledgeEntry): Promise<void> {
  const sure = window.confirm(`Удалить вопрос «${entry.question}»?`)
  if (!sure) return
  try {
    await api.delete(`/api/knowledge/${entry.id}`)
    await load()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось удалить'
  }
}

async function togglePublished(entry: KnowledgeEntry): Promise<void> {
  try {
    await api.patch(`/api/knowledge/${entry.id}`, { is_active: !entry.published })
    await load()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось изменить'
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Готовые ответы на частые вопросы. Бот обращается к ним инструментом
      Бот опирается на них, чтобы не выдумывать.
    </p>

    <div v-if="error" class="error-box">{{ error }}</div>

    <div class="grid grid--split">
      <section class="card">
        <h2 class="card__title">
          {{ editingId ? 'Изменить вопрос' : 'Новый вопрос' }}
        </h2>
        <label class="field">
          <span>Вопрос клиента</span>
          <input v-model="question" class="input input--wide" placeholder="Например: какой залог?" />
        </label>
        <label class="field" style="margin-top: 0.6rem">
          <span>Ответ бота</span>
          <textarea v-model="answer" class="area" rows="6" />
        </label>
        <div class="row" style="margin-top: 0.75rem">
          <button class="btn btn--primary" type="button" :disabled="saving" @click="save">
            {{ saving ? 'Сохраняю…' : editingId ? 'Сохранить' : 'Добавить' }}
          </button>
          <button v-if="editingId" class="btn" type="button" @click="resetForm">Отмена</button>
        </div>
      </section>

      <section class="card">
        <div class="row row--between">
          <h2 class="card__title" style="margin: 0">Вопросов: {{ entries.length }}</h2>
          <label class="check">
            <input v-model="showInactive" type="checkbox" @change="load" />
            <span>показать снятые с публикации</span>
          </label>
        </div>

        <div v-if="loading" class="empty">Загрузка…</div>
        <div v-else-if="!entries.length" class="empty">Записей нет</div>

        <ul v-else class="list">
          <li v-for="entry in entries" :key="entry.id" class="list__item">
            <div class="row row--between">
              <strong>{{ entry.question }}</strong>
              <span class="badge" :class="entry.published ? 'badge--ok' : 'badge--off'">
                {{ entry.published ? 'опубликован' : 'снят с публикации' }}
              </span>
            </div>
            <div class="answer">{{ entry.answer }}</div>
            <div class="row" style="margin-top: 0.35rem">
              <button class="btn btn--small" type="button" @click="startEdit(entry)">Изменить</button>
              <button class="btn btn--small" type="button" @click="togglePublished(entry)">
                {{ entry.published ? 'Снять' : 'Опубликовать' }}
              </button>
              <button class="btn btn--small btn--danger" type="button" @click="remove(entry)">
                Удалить
              </button>
            </div>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<style scoped>

.field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.88rem;
}

.input,
.area {
  padding: 0.5rem 0.7rem;
  border: 1px solid var(--cabinet-border);
  border-radius: 8px;
  font-size: 0.9rem;
  font-family: inherit;
  resize: vertical;
}

.answer {
  color: #45505f;
  margin-top: 0.3rem;
  white-space: pre-wrap;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.82rem;
  color: var(--cabinet-muted);
}
</style>
