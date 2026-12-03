-- 001_schema.sql
-- Базовая схема из контракта данных задания + расширения.
-- Периоды дат: начало включено, конец исключён.
-- Суммы с суффиксом _minor указаны в копейках.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE rental_properties (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    name text NOT NULL,
    city text,
    address text NOT NULL DEFAULT '',
    metro text,
    description text NOT NULL DEFAULT '',
    max_guests integer,
    amenities text[] NOT NULL DEFAULT '{}',
    house_rules text,
    surcharge_conditions text,
    minimum_stay_nights integer,
    deposit_minor bigint,
    check_in_time_start text,
    check_out_time_end text,
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('draft', 'active', 'paused', 'archived')),
    UNIQUE (organization_id, id)
);

CREATE TABLE rental_units (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    property_id uuid NOT NULL,
    name text NOT NULL,
    capacity integer,
    base_price_minor bigint NOT NULL DEFAULT 0 CHECK (base_price_minor >= 0),
    weekend_price_minor bigint CHECK (weekend_price_minor >= 0),
    currency char(3) NOT NULL DEFAULT 'RUB',
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('draft', 'active', 'paused', 'archived')),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, property_id)
        REFERENCES rental_properties (organization_id, id)
);

CREATE TABLE rental_unit_rates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    unit_id uuid NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    price_minor bigint NOT NULL CHECK (price_minor >= 0),
    currency char(3) NOT NULL DEFAULT 'RUB',
    min_stay integer NOT NULL DEFAULT 1 CHECK (min_stay BETWEEN 1 AND 365),
    CHECK (end_date > start_date),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, unit_id)
        REFERENCES rental_units (organization_id, id)
);

CREATE TABLE guests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    display_name text NOT NULL DEFAULT '',
    phone_normalized text,
    email_normalized text,
    notes text NOT NULL DEFAULT '',
    UNIQUE (organization_id, id)
);

CREATE TABLE bookings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    unit_id uuid NOT NULL,
    guest_id uuid,
    status text NOT NULL CHECK (status IN (
        'draft', 'requested', 'confirmed', 'checked_in',
        'checked_out', 'cancelled', 'no_show'
    )),
    check_in date NOT NULL,
    check_out date NOT NULL,
    total_minor bigint NOT NULL DEFAULT 0 CHECK (total_minor >= 0),
    prepaid_minor bigint NOT NULL DEFAULT 0 CHECK (prepaid_minor >= 0),
    deposit_minor bigint NOT NULL DEFAULT 0 CHECK (deposit_minor >= 0),
    currency char(3) NOT NULL DEFAULT 'RUB',
    source text NOT NULL DEFAULT 'direct',
    CHECK (check_out > check_in),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, unit_id)
        REFERENCES rental_units (organization_id, id),
    FOREIGN KEY (organization_id, guest_id)
        REFERENCES guests (organization_id, id)
);

CREATE TABLE availability_blocks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    unit_id uuid NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    reason text NOT NULL DEFAULT '',
    released_at timestamptz,
    CHECK (end_date > start_date),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, unit_id)
        REFERENCES rental_units (organization_id, id)
);

CREATE TABLE channel_accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    provider text NOT NULL,
    external_account_id text NOT NULL DEFAULT '',
    display_name text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'disconnected'
        CHECK (status IN ('disconnected', 'connected', 'error', 'disabled')),
    public_config jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, provider, external_account_id)
);

CREATE TABLE conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    guest_id uuid,
    channel_account_id uuid,
    provider text,
    transport text,
    external_conversation_id text NOT NULL,
    status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'needs_reply', 'waiting', 'closed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, channel_account_id, external_conversation_id),
    FOREIGN KEY (organization_id, guest_id)
        REFERENCES guests (organization_id, id),
    FOREIGN KEY (organization_id, channel_account_id)
        REFERENCES channel_accounts (organization_id, id)
);

CREATE TABLE messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    external_message_id text,
    direction text NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    delivery_status text NOT NULL DEFAULT 'received' CHECK (delivery_status IN (
        'received', 'pending', 'sent', 'delivered', 'failed', 'unknown'
    )),
    body text NOT NULL DEFAULT '',
    attachments jsonb NOT NULL DEFAULT '[]'::jsonb,
    sent_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, conversation_id)
        REFERENCES conversations (organization_id, id)
);

CREATE TABLE rental_leads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL,
    guest_id uuid,
    conversation_id uuid,
    booking_id uuid,
    status text NOT NULL CHECK (status IN (
        'new', 'needs_reply', 'quoted', 'ready_to_pay', 'won', 'lost'
    )),
    request jsonb NOT NULL DEFAULT '{}'::jsonb,
    lost_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, guest_id)
        REFERENCES guests (organization_id, id),
    FOREIGN KEY (organization_id, conversation_id)
        REFERENCES conversations (organization_id, id),
    FOREIGN KEY (organization_id, booking_id)
        REFERENCES bookings (organization_id, id)
);

CREATE TABLE canonical_assistant_knowledge_entries (
    organization_id uuid NOT NULL,
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    question text NOT NULL,
    answer text NOT NULL,
    published boolean NOT NULL DEFAULT false,
    PRIMARY KEY (organization_id, id)
);

COMMIT;
