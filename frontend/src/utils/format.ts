/** Форматирование значений для кабинета: даты, суммы, пустые значения. */

/** Прочерк для отсутствующего значения: одинаковый во всём кабинете. */
export const DASH = '—'

/** Дата из ISO без года: «20.11». */
export function shortDate(value: string | null | undefined): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })
}

/** Дата из ISO: «20.11.2026». */
export function fullDate(value: string | null | undefined): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  })
}

/**
 * Период проживания: «20.11 → 23.11.2026».
 *
 * Год показывается один раз в конце: так строка короче и читается легче,
 * чем два полных ISO-значения подряд.
 */
export function dateRange(from: string | null | undefined, to: string | null | undefined): string {
  if (!from && !to) return DASH
  if (!from) return fullDate(to)
  if (!to) return fullDate(from)
  return `${shortDate(from)} → ${fullDate(to)}`
}

/** Дата и время: «16.10, 20:55». */
export function dateTime(value: string | null | undefined): string {
  if (!value) return DASH
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return DASH
  return date.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** Сумма или прочерк, если суммы ещё нет. */
export function money(value: string | null | undefined): string {
  return value || DASH
}

/**
 * Телефон в привычном виде: «+7 916 555-44-33».
 *
 * Гость диктует номер как угодно, а в карточке он должен читаться с первого
 * взгляда. Незнакомый формат возвращаем как есть, чтобы ничего не потерять.
 */
export function phone(value: string | null | undefined): string {
  if (!value) return ''
  const digits = value.replace(/\D/g, '')
  if (digits.length === 11 && (digits.startsWith('7') || digits.startsWith('8'))) {
    const rest = digits.slice(1)
    return `+7 ${rest.slice(0, 3)} ${rest.slice(3, 6)}-${rest.slice(6, 8)}-${rest.slice(8, 10)}`
  }
  if (digits.length === 10) {
    return `+7 ${digits.slice(0, 3)} ${digits.slice(3, 6)}-${digits.slice(6, 8)}-${digits.slice(8, 10)}`
  }
  return value
}
