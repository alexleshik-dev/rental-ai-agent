<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@/api/client'
import type { HealthResponse } from '@/api/types'

const route = useRoute()
const health = ref<HealthResponse | null>(null)
const menuOpen = ref(false)

const links = [
  { to: '/', label: 'Обзор', icon: 'pi pi-chart-bar' },
  { to: '/chat', label: 'Диалог с ботом', icon: 'pi pi-comments' },
  { to: '/conversations', label: 'Переписки', icon: 'pi pi-inbox' },
  { to: '/leads', label: 'Заявки', icon: 'pi pi-bookmark' },
  { to: '/settings', label: 'Инструкция боту', icon: 'pi pi-sliders-h' },
  { to: '/channels', label: 'Каналы', icon: 'pi pi-share-alt' },
  { to: '/knowledge', label: 'Типовые вопросы', icon: 'pi pi-question-circle' },
  { to: '/catalog', label: 'Объекты и цены', icon: 'pi pi-home' },
]

const currentTitle = computed(() => (route.meta.title as string | undefined) ?? '')

onMounted(async () => {
  try {
    health.value = await api.get<HealthResponse>('/api/health')
  } catch {
    health.value = null
  }
})
</script>

<template>
  <div class="shell">
    <aside class="sidebar" :class="{ 'sidebar--open': menuOpen }">
      <div class="sidebar__brand">
        <i class="pi pi-building" />
        <span>Кабинет аренды</span>
      </div>
      <nav class="sidebar__nav">
        <RouterLink
          v-for="link in links"
          :key="link.to"
          :to="link.to"
          class="sidebar__link"
          @click="menuOpen = false"
        >
          <i :class="link.icon" />
          <span>{{ link.label }}</span>
        </RouterLink>
      </nav>
      <div class="sidebar__foot">
        <div v-if="health">
          <div class="sidebar__model">
            <i :class="health.llm_configured ? 'pi pi-check-circle' : 'pi pi-exclamation-triangle'" />
            <span>{{ health.llm_configured ? 'модель подключена' : 'модель не настроена' }}</span>
          </div>
          <div class="mono muted">{{ health.today }}</div>
        </div>
        <div v-else class="mono muted">сервер недоступен</div>
      </div>
    </aside>

    <main class="content">
      <header class="topbar">
        <button
          class="topbar__burger"
          type="button"
          aria-label="Меню разделов"
          :aria-expanded="menuOpen"
          @click="menuOpen = !menuOpen"
        >
          <i :class="menuOpen ? 'pi pi-times' : 'pi pi-bars'" />
        </button>
        <h1 class="topbar__title">{{ currentTitle }}</h1>
      </header>
      <RouterView />
    </main>

    <div
      v-if="menuOpen"
      class="scrim"
      aria-hidden="true"
      @click="menuOpen = false"
    />
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: 250px 1fr;
  min-height: 100vh;
}

.sidebar {
  background: #16202c;
  color: #d5dde7;
  display: flex;
  flex-direction: column;
  padding: 1rem 0.75rem;
  position: sticky;
  top: 0;
  height: 100vh;
}

.sidebar__brand {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-weight: 600;
  padding: 0.25rem 0.5rem 1rem;
  color: #fff;
}

.sidebar__nav {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  flex: 1;
}

.sidebar__link {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.55rem 0.6rem;
  border-radius: 8px;
  color: inherit;
  text-decoration: none;
  font-size: 0.92rem;
}

.sidebar__link:hover {
  background: #1f2c3b;
}

.sidebar__link.router-link-active {
  background: #24507f;
  color: #fff;
}

.sidebar__foot {
  border-top: 1px solid #26313f;
  padding-top: 0.75rem;
  font-size: 0.78rem;
}

.sidebar__model {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  margin-bottom: 0.2rem;
}

.content {
  min-width: 0;
}

.topbar {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.9rem 1.5rem;
  background: #fff;
  border-bottom: 1px solid var(--cabinet-border);
  position: sticky;
  top: 0;
  z-index: 5;
}

.topbar__title {
  margin: 0;
  font-size: 1.15rem;
}

.topbar__burger {
  display: none;
  align-items: center;
  justify-content: center;
  width: 2.5rem;
  height: 2.5rem;
  padding: 0;
  border: 1px solid var(--cabinet-border);
  border-radius: 10px;
  background: #fff;
  color: #1f2430;
  font-size: 1.05rem;
  cursor: pointer;
  flex: 0 0 auto;
}

.topbar__burger:hover {
  background: #f2f4f7;
}

.topbar__burger:focus-visible {
  outline: 2px solid #24507f;
  outline-offset: 2px;
}

/* затемнение под открытым меню: закрывает его нажатием мимо */
.scrim {
  display: none;
}

@media (max-width: 820px) {
  .shell {
    grid-template-columns: 1fr;
  }

  .sidebar {
    position: fixed;
    z-index: 20;
    width: 250px;
    height: 100dvh;
    overflow-y: auto;
    transform: translateX(-100%);
    transition: transform 0.18s ease;
  }

  .sidebar--open {
    transform: translateX(0);
    box-shadow: 0 0 26px rgba(15, 23, 42, 0.32);
  }

  .topbar__burger {
    display: inline-flex;
  }

  .scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 15;
    background: rgba(15, 23, 42, 0.38);
  }
}
</style>
