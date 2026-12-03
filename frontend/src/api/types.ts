/** Типы данных, которые приходят из API кабинета. */

export interface Channel {
  id: string
  provider: string
  display_name: string | null
  status: string
  external_account_id: string | null
  public_config: Record<string, unknown> | null
  has_token?: boolean
  api_base?: string | null
  created_at: string
  updated_at: string
  configured?: boolean
}

export interface ChannelsResponse {
  channels: Channel[]
  supported: string[]
  webhook_base: string
}

export interface AssistantSettings {
  instructions: string
  greeting: string
  is_active: boolean
  updated_at: string | null
  /** Название модели наружу не отдаём: кабинету важно только, что она есть. */
  model_configured: boolean
}

export interface ConversationSummary {
  id: string
  provider: string
  status: string
  external_conversation_id: string
  guest_name: string
  channel_name: string | null
  last_message: string | null
  message_count: number
  lead_id: string | null
  lead_status: string | null
  created_at: string
  updated_at: string
}

export interface ChatMessage {
  id?: string
  direction: 'inbound' | 'outbound'
  body: string
  status?: string
  created_at?: string
}

export interface LeadSummary {
  id: string
  status: string
  guest_name: string
  guest_phone: string | null
  property_name: string | null
  unit_name: string | null
  city: string | null
  check_in: string | null
  check_out: string | null
  total_minor: number | null
  total_display: string | null
  deposit_minor: number | null
  booking_status: string | null
  conversation_id: string | null
  booking_id: string | null
  request: Record<string, unknown> | null
  created_at: string
}

export interface LeadsResponse {
  leads: LeadSummary[]
  counters: Record<string, number>
}

export interface KnowledgeEntry {
  id: string
  question: string
  answer: string
  published: boolean
}

export interface Property {
  id: string
  name: string
  city: string | null
  address: string | null
  metro: string | null
  description: string | null
  max_guests: number | null
  minimum_stay_nights: number | null
  deposit_minor: number | null
  check_in_time_start: string | null
  check_out_time_end: string | null
  status: string
  units_count: number
}

export interface Unit {
  id: string
  name: string
  property_name: string
  city: string | null
  capacity: number | null
  base_price_minor: number
  weekend_price_minor: number | null
  base_price_display?: string
  status: string
}

export interface DashboardData {
  counters: Record<string, number>
  conversations: number
  messages_in: number
  messages_out: number
  unanswered: number
  channels: Channel[]
  recent_leads: LeadSummary[]
  recent_conversations: ConversationSummary[]
}

export interface HealthResponse {
  status: string
  llm_configured: boolean
  organization_id: string
  today: string
}

export interface WebChatReply {
  reply: string
  conversation_id: string
  tool_calls: { name: string; arguments: Record<string, unknown> }[]
  used_fallback: boolean
  error: string | null
}
