<script setup lang="ts">
/** Каналы: что подключено и как добавить следующий. */
import { onMounted, ref } from 'vue'
import { api } from '@/api/client'
import type { ChannelsResponse } from '@/api/types'

const data = ref<ChannelsResponse | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)

const showForm = ref(false)
const provider = ref('telegram')
const displayName = ref('Telegram-бот')
const botToken = ref('')
const creating = ref(false)

const providerLabels: Record<string, string> = {
  telegram: 'Telegram',
  webchat: 'Веб-чат (демонстрация)',
}

const webhookUrl = `${window.location.origin}/webhooks/telegram`

async function load(): Promise<void> {
  loading.value = true
  try {
    data.value = await api.get<ChannelsResponse>('/api/channels')
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось загрузить каналы'
  } finally {
    loading.value = false
  }
}

async function create(): Promise<void> {
  creating.value = true
  error.value = null
  notice.value = null
  try {
    const result = await api.post<{ check: string | null }>('/api/channels', {
      provider: provider.value,
      display_name: displayName.value,
      config: provider.value === 'telegram' ? { bot_token: botToken.value } : {},
    })
    notice.value = result.check ?? 'канал добавлен'
    botToken.value = ''
    showForm.value = false
    await load()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось добавить канал'
  } finally {
    creating.value = false
  }
}

async function toggle(channelId: string, active: boolean): Promise<void> {
  try {
    await api.patch(`/api/channels/${channelId}`, { is_active: active })
    await load()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось изменить канал'
  }
}

async function copy(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
    notice.value = 'скопировано'
  } catch {
    notice.value = text
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Логика бота и кабинет общие для всех каналов. Канал отвечает только за приём
      сообщений и отправку ответа в исходный диалог.
    </p>

    <div v-if="error" class="error-box">{{ error }}</div>
    <div v-if="notice" class="notice">{{ notice }}</div>

    <div class="toolbar">
      <div class="row">
        <span v-if="data" class="muted">
          поддержано: {{ data.supported.join(', ') }}
        </span>
      </div>
      <button class="btn btn--primary" type="button" @click="showForm = !showForm">
        {{ showForm ? 'Отмена' : 'Добавить канал' }}
      </button>
    </div>

    <section v-if="showForm" class="card">
      <h2 class="card__title">Новый канал</h2>
      <div class="grid grid--split">
        <label class="field">
          <span>Провайдер</span>
          <select v-model="provider" class="input">
            <option value="telegram">Telegram</option>
            <option value="webchat">Веб-чат</option>
          </select>
        </label>
        <label class="field">
          <span>Название в кабинете</span>
          <input v-model="displayName" class="input" />
        </label>
      </div>
      <label v-if="provider === 'telegram'" class="field" style="margin-top: 0.75rem">
        <span>Токен бота</span>
        <input v-model="botToken" class="input input--wide" placeholder="123456:ABC-…" />
        <span class="muted" style="font-size: 0.8rem">
          Токен хранится отдельно и в API кабинета не возвращается.
        </span>
      </label>
      <div style="margin-top: 0.9rem">
        <button class="btn btn--primary" type="button" :disabled="creating" @click="create">
          {{ creating ? 'Проверяю…' : 'Добавить' }}
        </button>
      </div>
    </section>

    <div v-if="loading && !data" class="empty">Загрузка…</div>

    <div v-else-if="data?.channels.length" class="table-scroll">
    <table class="table" style="margin-top: 1rem">
      <thead>
        <tr>
          <th>Канал</th>
          <th>Провайдер</th>
          <th>Токен</th>
          <th>Статус</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="channel in data.channels" :key="channel.id">
          <td>{{ channel.display_name || channel.provider }}</td>
          <td class="mono">{{ channel.provider }}</td>
          <td>
            <span v-if="channel.has_token" class="badge badge--ok">задан</span>
            <span v-else class="muted">не требуется</span>
          </td>
          <td>
            <span class="badge" :class="channel.status === 'connected' ? 'badge--ok' : 'badge--off'">
              {{ channel.status === 'connected' ? 'включён' : 'выключен' }}
            </span>
          </td>
          <td>
            <button class="btn" type="button" @click="toggle(channel.id, channel.status !== 'connected')">
              {{ channel.status === 'connected' ? 'Выключить' : 'Включить' }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    </div>

    <div v-else-if="data" class="empty">Каналов пока нет</div>

    <div v-if="data?.channels.length" class="cards" style="margin-top: 1rem">
      <div v-for="channel in data.channels" :key="channel.id" class="cards__item">
        <div class="cards__title">{{ channel.display_name || channel.provider }}</div>
        <div class="cards__row">
          <span class="cards__label">Провайдер</span>
          <span class="cards__value mono">{{ channel.provider }}</span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Токен</span>
          <span class="cards__value">
            <span v-if="channel.has_token" class="badge badge--ok">задан</span>
            <span v-else class="muted">не требуется</span>
          </span>
        </div>
        <div class="cards__row">
          <span class="cards__label">Статус</span>
          <span class="cards__value">
            <span class="badge" :class="channel.status === 'connected' ? 'badge--ok' : 'badge--off'">
              {{ channel.status === 'connected' ? 'включён' : 'выключен' }}
            </span>
          </span>
        </div>
        <div class="cards__row">
          <span></span>
          <span class="cards__value">
            <button class="btn" type="button" @click="toggle(channel.id, channel.status !== 'connected')">
              {{ channel.status === 'connected' ? 'Выключить' : 'Включить' }}
            </button>
          </span>
        </div>
      </div>
    </div>

    <section class="card" style="margin-top: 1.25rem">
      <h2 class="card__title">Как добавить следующий канал</h2>
      <ol class="steps">
        <li>
          Создать модуль в <code class="mono">backend/app/channels/</code> с классом-наследником
          <code class="mono">Channel</code>: разобрать входящий запрос в
          <code class="mono">IncomingMessage</code> и отправить ответ в
          <code class="mono">send_reply</code>.
        </li>
        <li>
          Зарегистрировать класс в словаре <code class="mono">_FACTORIES</code> файла
          <code class="mono">backend/app/channels/registry.py</code>.
        </li>
        <li>
          Добавить канал в таблицу <code class="mono">channel_accounts</code> через этот экран
          или SQL. Токен ложится в <code class="mono">channel_secrets</code>.
        </li>
        <li>
          Настроить у провайдера вебхук на
          <code class="mono">{{ data?.webhook_base }}/{{ '<провайдер>' }}</code>.
          Для Telegram это:
          <div class="row" style="margin-top: 0.35rem">
            <code class="mono webhook">{{ webhookUrl }}</code>
            <button class="btn" type="button" @click="copy(webhookUrl)">Скопировать</button>
          </div>
        </li>
      </ol>
      <p class="muted" style="font-size: 0.85rem">
        Ядро диалога и экраны кабинета при этом не меняются: они работают через
        provider и внешний идентификатор переписки.
      </p>
    </section>

    <section class="card" style="margin-top: 1rem">
      <h2 class="card__title">Подключённые сейчас</h2>
      <ul class="list">
        <li v-for="channel in data?.channels ?? []" :key="channel.id" class="list__item">
          {{ providerLabels[channel.provider] ?? channel.provider }}
          <span class="muted">· {{ channel.id.slice(0, 8) }}</span>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>

.field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.88rem;
}

.steps {
  margin: 0;
  padding-left: 1.2rem;
  font-size: 0.9rem;
  line-height: 1.65;
}

.webhook {
  background: #f7f9fb;
  border: 1px solid var(--cabinet-border);
  border-radius: 6px;
  padding: 0.25rem 0.5rem;
  font-size: 0.8rem;
}
</style>
