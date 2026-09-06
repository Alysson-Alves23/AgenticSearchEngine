INSERT INTO providers (id, active) VALUES ('gemini', true) ON CONFLICT DO NOTHING;
INSERT INTO surfaces (provider_id, id, active) VALUES ('gemini', 'generate-content', true) ON CONFLICT DO NOTHING;
