ALTER TABLE app.workspace_entity_aliases
  ADD CONSTRAINT workspace_entity_aliases_workspace_key
  UNIQUE (workspace_id, alias_key);

ALTER TABLE app.workspace_entity_domains
  ADD CONSTRAINT workspace_entity_domains_workspace_key
  UNIQUE (workspace_id, domain_key);
