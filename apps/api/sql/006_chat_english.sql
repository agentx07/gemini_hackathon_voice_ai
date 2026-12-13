-- English line shown in brackets beside a message that was spoken in another language.
ALTER TABLE conversation_message ADD COLUMN IF NOT EXISTS body_en text NOT NULL DEFAULT '';
