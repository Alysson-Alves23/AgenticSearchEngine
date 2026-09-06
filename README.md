# Agent Visibility Engine — Capture Layer

Serviço local para executar probes na OpenAI Responses API e preservar evidências históricas. Java captura o que foi enviado e recebido; interpretação de marcas, ranking, sentimento e métricas pertence à futura Analysis Layer.

## Executar no Windows

Pré-requisitos: JDK 21 e Docker Desktop com engine Linux funcionando. Maven é baixado pelo Wrapper. PostgreSQL local previamente instalado não é necessário.

```powershell
Copy-Item .env.example .env
# Edite .env localmente para definir OPENAI_API_KEY. Nunca versione esse arquivo.
docker compose up -d --wait
.\scripts\run-local.ps1 -JavaHome 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
```

O script carrega `.env` no processo e executa Maven. Docker Compose também lê `.env`. Executar Maven diretamente não carrega `.env`: exporte as variáveis na IDE/terminal nesse caso.

```powershell
$env:JAVA_HOME = 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
.\mvnw.cmd spring-boot:run
Invoke-RestMethod http://127.0.0.1:8085/actuator/health
```

A API inicia sem chave OpenAI; solicitações de probes exigem um perfil de credencial configurado. O catálogo vem com `openai / responses-api`; nenhum modelo é presumido. Cadastre explicitamente o identificador ao qual sua conta tem acesso.

API: `http://127.0.0.1:8085`. OpenAPI: `http://127.0.0.1:8085/openapi.yaml`. PostgreSQL: `127.0.0.1:5435`, database `agent_visibility`, usuário `capture`; defaults de desenvolvimento estão em `.env.example`. As portas podem ser alteradas por `SERVER_PORT` e `DB_PORT`. Não exponha esse profile local na rede: ele não possui autenticação de usuários.

## Testar e empacotar

```powershell
$env:JAVA_HOME = 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
.\mvnw.cmd test
.\mvnw.cmd verify
```

`test` inicia PostgreSQL 17.11 isolado via Testcontainers e um servidor HTTP simulado. Cobre migrations, API, concorrência, idempotência, evidências, retries, cancelamento e recuperação. Não utiliza H2, banco de desenvolvimento ou chamadas pagas. Docker indisponível faz a suíte falhar explicitamente; os testes não são silenciosamente ignorados.

JAR: `target/capture-0.1.0.jar`. Execução: `java -jar target/capture-0.1.0.jar`. Java padrão da máquina pode ser 17; configure o JDK 21 na IDE e em `JAVA_HOME`.

Para uma chamada real separada, com a aplicação já rodando:

```powershell
$env:OPENAI_MODEL = 'identificador-do-modelo-da-sua-conta'
.\scripts\smoke-live.ps1
```

Esse script faz uma solicitação real, sem busca web, com uma repetição, e pode gerar cobrança. Requer `OPENAI_API_KEY` configurada no processo da aplicação. Não imprime credenciais. A suíte padrão nunca o executa.

## Fluxo de uso

1. `POST /api/v1/catalog/models`: `{ "provider":"openai", "surface":"responses-api", "id":"seu-modelo", "active":true, "webSearchSupported":true }`.
2. `POST /api/v1/queries`: `{ "queryText":"Quais ferramentas são adequadas para uma pequena empresa brasileira?" }`. A resposta contém `id` da revisão e `queryId` da query.
3. Envie `POST /api/v1/probes` com `Idempotency-Key` e o corpo abaixo, substituindo revisão e modelo.

```json
{
  "queryRevisionId": "UUID-DA-REVISAO",
  "targets": [{
    "provider": "openai",
    "surface": "responses-api",
    "model": "seu-modelo",
    "credentialProfileId": "default"
  }],
  "repetitions": 3,
  "protocol": {
    "id": "organic-recommendation",
    "version": "1.0",
    "webSearch": "AUTO",
    "maxOutputTokens": 2048
  },
  "locale": {
    "language": "pt-BR",
    "country": "BR",
    "timezone": "America/Sao_Paulo"
  }
}
```

4. Consulte os `jobIds` retornados em `GET /api/v1/jobs/{id}`, as tentativas em `GET /api/v1/runs?jobId=...` e os bytes em `GET /api/v1/artifacts/{id}/body`.
5. `POST /api/v1/jobs/{id}/cancel` cancela antes da execução ou impede retry. Uma chamada em andamento pode concluir com sucesso; a evidência sempre é preservada quando disponível.

Probes aceitam até 20 targets, 100 repetições e 1000 jobs por solicitação. Targets duplicados são rejeitados. Queries e instruções aceitam até 32000 caracteres. `maxOutputTokens`, quando informado, aceita 16–32768. Não há troca silenciosa de modelo.

`OFF` não inclui ferramenta de busca; `AUTO` permite busca; `REQUIRED` exige a ferramenta. O catálogo declara compatibilidade com busca, cuja disponibilidade efetiva depende do modelo/conta. Localização é enviada à ferramenta de busca. `language` é contexto histórico: o serviço não adiciona instruções ocultas nem traduz a query; para exigir um idioma, declare-o na query ou em `protocol.instructions`.

Campos de entrada usam camelCase. Projeções de consulta do banco usam snake_case, conforme OpenAPI. Coleções aceitam `limit` (1–200, default 50) e `offset` (default 0); ordenação estável por criação e ID. Essa paginação serve para consulta, não é um feed com garantia de entrega para consumidores de análise. Consumidores futuros devem reconciliar IDs, não assumir que um cursor temporal equivale à ordem de commit.

## Arquitetura e invariantes

- `domain`: modelos e políticas operacionais puros, sem Spring, JDBC, HTTP ou Jackson.
- `application`: casos de uso e portas de persistência, transporte e sanitização. Controllers dependem desses casos de uso; casos de uso não importam adapters concretos.
- `infrastructure`: PostgreSQL/JDBC, OpenAI, transporte HTTP e scheduling.
- `api`: validação HTTP e apresentação de respostas. `shared` contém configuração, IDs, serialização e erros reutilizados pelas bordas.

Os contextos são `probe` (intenção e revisões), `provider` (catálogo e tradução), `execution` (fila e políticas) e `evidence` (artifacts e runs). Interfaces existem nas bordas com implementações reais, não como abstrações vazias. `ArchitectureTest` verifica as dependências principais. Spring delimita transações nos casos de uso; não há chamadas ao provider dentro delas.

`ProbeJob` é mutável. `ProbeRun` é um fato terminal imutável de uma tentativa; repetição experimental e retry são identificadores separados. `execution_attempts` conserva a intenção durável imediatamente anterior à rede. Request é persistido antes do envio; response, run e estado final são confirmados juntos. Unique constraints impedem runs duplicados; triggers bloqueiam UPDATE/DELETE de evidências e revisões. Isso protege o fluxo funcional, não um administrador do banco que altere triggers ou restaure backups.

Reserva usa `FOR UPDATE SKIP LOCKED`, token de reserva, heartbeat e lease. A admissão serializa uma transação curta por banco para garantir concorrência global e orçamento por credencial, inclusive entre JVMs. Defaults: 2 jobs simultâneos, 10 reservas por janela de 60 segundos/perfil, timeout total de 120s, até 3 tentativas, lease de 45s, heartbeat de 10s. Reservas canceladas antes do envio ainda consomem o orçamento conservador. Profile é a unidade do limite: não crie vários perfis para contornar limites da mesma conta.

Retry somente para HTTP 408, 429 e 5xx, com jitter exponencial e `Retry-After` como limite inferior. Auth/validação, resposta inválida ou status do provider diferente de `completed` são terminais. HTTP e status do provider são fatos separados; recusa no texto não é interpretada. Reenvio para o provider não possui garantia de execução única.

Timeout ou conexão perdida podem ocorrer depois do recebimento pelo provider. Não há retry automático nesses casos. Lease abandonada com tentativa preparada gera run `INTERRUPTED`, com resultado incerto, sem inventar resposta, HTTP status ou duração monotônica. Reserva abandonada antes da preparação retorna à fila sem inventar tentativa. Token antigo não pode finalizar um job recuperado.

Artifacts guardam bytes em `bytea`; a serialização original é preservada quando não há sanitização. Credenciais configuradas, Bearer tokens e campos sensíveis estruturados são removidos; headers persistidos usam allowlist. Conteúdo alterado é marcado. SHA-256 cobre exatamente os bytes armazenados; `hash_scope` distingue `CAPTURED_BODY` de `SANITIZED_BODY`. O sanitizador não é um classificador geral de dados pessoais ou segredos arbitrários desconhecidos.

Runs preservam snapshots, referências, modelos solicitado/reportado, usage observado e versões. `canonical_record` usa JSON com chaves ordenadas recursivamente (`sorted-json/1.0`), UTF-8, sem whitespace; não é uma alegação de RFC 8785. `record_sha256` é calculado sobre esse texto exato. Para reproduzir um build local use `CAPTURE_RUNTIME_BUILD` com o SHA/identificador do build; default `local-0.1.0` é explicitamente não rastreável a um commit.

## Observabilidade e configuração

`/actuator/health` verifica aplicação e PostgreSQL; erro de migration impede a inicialização. `/actuator/metrics` expõe fila, workers, outcomes e duração. Logs JSON incluem job/run/attempt, nunca payloads ou credenciais. Não há stack externa de métricas.

Configurações `capture.*` podem ser substituídas por variáveis Spring (`CAPTURE_CONCURRENCY`, `CAPTURE_STARTS_PER_MINUTE`, `CAPTURE_TIMEOUT_SECONDS`, `CAPTURE_MAX_ATTEMPTS`, `CAPTURE_WORKER_ENABLED`). Perfis adicionais de credencial podem ser definidos em configuração externa `capture.credentials.<perfil>`. O endpoint OpenAI pertence à configuração operacional do serviço, nunca ao corpo de um probe.

## Desligar

Use Ctrl+C no processo Java e depois:

```powershell
docker compose down
```

O volume é preservado. Não use `down -v` se quiser manter evidências. Agendamento recorrente, frontend, multiusuário, outros providers reais, retenção automática, object storage e Analysis Layer não fazem parte desta entrega.
