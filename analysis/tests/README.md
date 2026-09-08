Os testes cobrem normalização, análises, métricas e persistência. Os testes
PostgreSQL usam a role restrita indicada por `ANALYSIS_TEST_DATABASE_URL`.

Para recriar um banco de teste no Compose, aplicar Capture + Alembic, instalar
as permissões/fixtures e executar toda a integração PostgreSQL:

```powershell
& .\infra\scripts\validate-analysis-postgres.ps1
```

O script recria apenas o banco nomeado por `ANALYSIS_TEST_DB_NAME`; mantenha o
sufixo `_analysis_test` para deixar explícito que o alvo é descartável.
