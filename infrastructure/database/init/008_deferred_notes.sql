-- What the user said about a later step, kept until that step asks about it. Safe to run again.
-- JSON shape: [{"id": 1, "step": 4, "content": "...", "asked": false}] (see DeferredNote).
ALTER TABLE session
    ADD COLUMN IF NOT EXISTS deferred_notes JSONB NOT NULL DEFAULT '[]';
