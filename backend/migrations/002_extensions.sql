-- 001b_extensions.sql
-- Расширения схемы: настройки бота и индексы.
-- Имя файла подобрано так, чтобы применялось после 001_schema.sql и до 002_seed.sql.

BEGIN;

-- ---------------------------------------------------------------------------
-- Настройки бота: инструкция, приветствие, флаг активности.
-- Версионируем, чтобы в кабинете было видно историю изменений инструкции.
-- ---------------------------------------------------------------------------
CREATE TABLE assistant_settings (
    organization_id uuid PRIMARY KEY,
    greeting text NOT NULL DEFAULT '',
    instructions text NOT NULL DEFAULT '',
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE assistant_settings_history (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    instructions text NOT NULL,
    greeting text NOT NULL DEFAULT '',
    changed_at timestamptz NOT NULL DEFAULT now(),
    changed_by text NOT NULL DEFAULT 'cabinet'
);

CREATE INDEX idx_settings_history_org
    ON assistant_settings_history (organization_id, changed_at DESC);

-- ---------------------------------------------------------------------------
-- Индексы под основные запросы
-- ---------------------------------------------------------------------------

-- поиск номеров по объекту
CREATE INDEX idx_units_org_status ON rental_units (organization_id, status);
CREATE INDEX idx_units_property ON rental_units (organization_id, property_id);
CREATE INDEX idx_properties_org_status ON rental_properties (organization_id, status);

-- проверка занятости: ищем пересечения по диапазону дат
CREATE INDEX idx_bookings_unit_dates
    ON bookings (organization_id, unit_id, check_in, check_out)
    WHERE status NOT IN ('cancelled', 'no_show');

CREATE INDEX idx_blocks_unit_dates
    ON availability_blocks (organization_id, unit_id, start_date, end_date)
    WHERE released_at IS NULL;

CREATE INDEX idx_rates_unit_dates
    ON rental_unit_rates (organization_id, unit_id, start_date, end_date);

-- история диалога: выборка последних сообщений переписки
CREATE INDEX idx_messages_conversation
    ON messages (organization_id, conversation_id, sent_at DESC);

-- поиск переписки по внешнему идентификатору из канала
CREATE UNIQUE INDEX idx_conversations_external
    ON conversations (organization_id, provider, external_conversation_id)
    WHERE channel_account_id IS NULL;

-- заявки по переписке и статусу
CREATE INDEX idx_leads_conversation ON rental_leads (organization_id, conversation_id);
CREATE INDEX idx_leads_status ON rental_leads (organization_id, status, created_at DESC);

-- база знаний: используем только опубликованное
CREATE INDEX idx_knowledge_published
    ON canonical_assistant_knowledge_entries (organization_id, published)
    WHERE published;

COMMIT;
