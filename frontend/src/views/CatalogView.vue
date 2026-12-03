<script setup lang="ts">
/** Объекты, варианты и цены из базы: то, на что опирается бот при подборе. */
import { onMounted, ref } from 'vue'
import { api } from '@/api/client'
import type { Property, Unit } from '@/api/types'

const properties = ref<Property[]>([])
const units = ref<Unit[]>([])
const loading = ref(true)
const error = ref<string | null>(null)

function rubles(minor: number | null): string {
  if (minor === null || minor === undefined) return '—'
  return `${(minor / 100).toLocaleString('ru-RU')} ₽`
}

/** «1 ночь», «2 ночи», «5 ночей»: иначе получается «1 ноч.». */
function nights(count: number | null): string {
  if (count === null || count === undefined) return '—'
  const mod10 = count % 10
  const mod100 = count % 100
  if (mod10 === 1 && mod100 !== 11) return `${count} ночь`
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return `${count} ночи`
  return `${count} ночей`
}

/** Пустое метро приходит прочерком: в подписи он лишний. */
function metroOf(property: Property): string {
  const value = (property.metro ?? '').trim()
  return value === '—' || value === '-' ? '' : value
}

onMounted(async () => {
  try {
    const [props, list] = await Promise.all([
      api.get<{ properties: Property[] }>('/api/properties'),
      api.get<{ units: Unit[] }>('/api/units'),
    ])
    properties.value = props.properties
    units.value = list.units
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'не удалось загрузить каталог'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="page">
    <p class="page__hint">
      Данные из PostgreSQL. Бот подбирает варианты только отсюда: цены, вместимость,
      залог и правила берутся из этих записей.
    </p>

    <div v-if="error" class="error-box">{{ error }}</div>
    <div v-else-if="loading" class="empty">Загрузка…</div>

    <template v-else>
      <section class="card">
        <h2 class="card__title">Варианты размещения ({{ units.length }})</h2>
        <div class="table-scroll">
        <table class="table">
          <thead>
            <tr>
              <th>Объект</th>
              <th>Город</th>
              <th>Вариант</th>
              <th>Мест</th>
              <th>Базовая цена</th>
              <th>Выходные</th>
              <th>Статус</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="unit in units" :key="unit.id">
              <td>{{ unit.property_name }}</td>
              <td>{{ unit.city }}</td>
              <td>{{ unit.name }}</td>
              <td>{{ unit.capacity }}</td>
              <td class="nowrap">{{ rubles(unit.base_price_minor) }}</td>
              <td class="nowrap">{{ unit.weekend_price_minor ? rubles(unit.weekend_price_minor) : '—' }}</td>
              <td>
                <span class="badge" :class="unit.status === 'active' ? 'badge--ok' : 'badge--off'">
                  {{ unit.status === 'active' ? 'активен' : 'скрыт' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
        </div>

        <div class="cards">
          <div v-for="unit in units" :key="unit.id" class="cards__item">
            <div class="cards__title">{{ unit.name }}</div>
            <div class="cards__text">{{ unit.property_name }}, {{ unit.city }}</div>
            <div class="cards__row">
              <span class="cards__label">Мест</span>
              <span class="cards__value">{{ unit.capacity }}</span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Базовая цена</span>
              <span class="cards__value">{{ rubles(unit.base_price_minor) }}</span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Выходные</span>
              <span class="cards__value">
                {{ unit.weekend_price_minor ? rubles(unit.weekend_price_minor) : '—' }}
              </span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Статус</span>
              <span class="cards__value">
                <span class="badge" :class="unit.status === 'active' ? 'badge--ok' : 'badge--off'">
                  {{ unit.status === 'active' ? 'активен' : 'скрыт' }}
                </span>
              </span>
            </div>
          </div>
        </div>
      </section>

      <section class="card" style="margin-top: 1rem">
        <h2 class="card__title">Объекты ({{ properties.length }})</h2>
        <div class="table-scroll">
        <table class="table">
          <thead>
            <tr>
              <th>Название</th>
              <th>Город</th>
              <th>Адрес</th>
              <th>Гостей</th>
              <th>Залог</th>
              <th>Мин. срок</th>
              <th>Заезд / выезд</th>
              <th>Вариантов</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="property in properties" :key="property.id">
              <td>{{ property.name }}</td>
              <td>{{ property.city }}</td>
              <td>
                {{ property.address }}
                <div v-if="metroOf(property)" class="muted">{{ metroOf(property) }}</div>
              </td>
              <td>{{ property.max_guests }}</td>
              <td class="nowrap">{{ rubles(property.deposit_minor) }}</td>
              <td class="nowrap">{{ nights(property.minimum_stay_nights) }}</td>
              <td class="nowrap">
                {{ property.check_in_time_start || '—' }} / {{ property.check_out_time_end || '—' }}
              </td>
              <td>{{ property.units_count }}</td>
            </tr>
          </tbody>
        </table>
        </div>

        <div class="cards">
          <div v-for="property in properties" :key="property.id" class="cards__item">
            <div class="cards__title">{{ property.name }}</div>
            <div class="cards__text">
              {{ property.city }}, {{ property.address }}
              <template v-if="metroOf(property)"> · {{ metroOf(property) }}</template>
            </div>
            <div class="cards__row">
              <span class="cards__label">Гостей</span>
              <span class="cards__value">{{ property.max_guests }}</span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Залог</span>
              <span class="cards__value">{{ rubles(property.deposit_minor) }}</span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Мин. срок</span>
              <span class="cards__value">{{ nights(property.minimum_stay_nights) }}</span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Заезд / выезд</span>
              <span class="cards__value">
                {{ property.check_in_time_start || '—' }} / {{ property.check_out_time_end || '—' }}
              </span>
            </div>
            <div class="cards__row">
              <span class="cards__label">Вариантов</span>
              <span class="cards__value">{{ property.units_count }}</span>
            </div>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
</style>
