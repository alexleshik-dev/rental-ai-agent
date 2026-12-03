/** Подписи статусов для кабинета: наружу ничего технического не уходит. */

export const LEAD_STATUS_LABELS: Record<string, string> = {
  new: 'Новая',
  needs_reply: 'Ждёт ответа',
  quoted: 'Подобрали вариант',
  ready_to_pay: 'Готова к оплате',
  won: 'Подтверждена',
  lost: 'Отказ',
}

/** Статусы брони приходят из базы английскими словами. */
export const BOOKING_STATUS_LABELS: Record<string, string> = {
  requested: 'запрошена',
  pending: 'запрошена',
  confirmed: 'подтверждена',
  cancelled: 'отменена',
  no_show: 'гость не приехал',
}

export function leadStatusLabel(value?: string | null): string {
  if (!value) return '—'
  return LEAD_STATUS_LABELS[value] ?? value
}

export function bookingStatusLabel(value?: string | null): string {
  if (!value) return 'не создана'
  return BOOKING_STATUS_LABELS[value] ?? value
}
