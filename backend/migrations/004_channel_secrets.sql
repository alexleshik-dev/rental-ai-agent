-- 004_channel_secrets.sql
-- Токены каналов в отдельной таблице: они никогда не должны попадать
-- в публичные выборки кабинета (public_config отдаётся наружу).

BEGIN;

CREATE TABLE IF NOT EXISTS channel_secrets (
    organization_id  uuid NOT NULL,
    channel_account_id uuid NOT NULL,
    bot_token        text,
    api_base         text,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, channel_account_id),
    CONSTRAINT channel_secrets_channel_fkey
        FOREIGN KEY (organization_id, channel_account_id)
        REFERENCES channel_accounts (organization_id, id) ON DELETE CASCADE
);

COMMENT ON TABLE channel_secrets IS
    'Приватные настройки канала. Не отдаётся в API кабинета.';

COMMIT;
