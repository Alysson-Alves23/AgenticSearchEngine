# Agent Visibility Engine — Capture Layer

Serviço local para executar probes na OpenAI Responses API ou Gemini generateContent e preservar evidências históricas. Java captura o que foi enviado e recebido; interpretação de marcas, ranking, sentimento e métricas pertence à futura Analysis Layer.

## Executar no Windows

Pré-requisitos: JDK 21 e Docker Desktop com engine Linux funcionando. Maven é baixado pelo Wrapper. PostgreSQL local previamente instalado não é necessário.

```powershell
Copy-Item .env.example .env
# Edite .env localmente para definir OPENAI_API_KEY. Nunca versione esse arquivo.
docker compose --env-file .env -f infra/docker-compose.yml up -d --wait postgres
.\infra\scripts\run-local.ps1 -JavaHome 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
```

O script carrega `.env` no processo e executa Maven. Docker Compose também lê `.env`. Executar Maven diretamente não carrega `.env`: exporte as variáveis na IDE/terminal nesse caso.

```powershell
$env:JAVA_HOME = 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
.\mvnw.cmd -pl capture spring-boot:run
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

JAR: `capture/target/capture-0.1.0.jar`. Execução: `java -jar capture/target/capture-0.1.0.jar`. Java padrão da máquina pode ser 17; configure o JDK 21 na IDE e em `JAVA_HOME`.

### IntelliJ IDEA

Abra o `pom.xml` como projeto Maven. Se a pasta já estava aberta como projeto Java simples, use o menu do `pom.xml` → **Add as Maven Project** ou **Load Maven Project**, e então **Reload All Maven Projects**. O Wrapper usa Maven 3.9.11. Mantenha Project SDK e Maven importer/runner em JDK 21.

O módulo antigo não continha bibliotecas externas; sem importação Maven a IDE marca Spring/Jackson/JUnit como símbolos não resolvidos mesmo com o build do Wrapper funcionando. As raízes corretas são `capture/src/main/java`, `capture/src/main/resources` e `capture/src/test/java`. O vínculo com `pom.xml` também está registrado em `.idea/misc.xml`.

Para uma chamada real separada, com a stack completa já rodando:

```powershell
.\infra\scripts\smoke-live.ps1 -Provider gemini -Model 'identificador-do-modelo-da-sua-conta'
```

Esse script autentica uma conta descartável, cria um workspace, executa uma amostra pelo fluxo público atual (Capture, normalização, os cinco analyzers, consolidação e métricas) e verifica os contadores persistidos. O target precisa estar no catálogo e passar o gate de capability live; o script não habilita modelos silenciosamente. Uma execução Gemini usa uma chamada de captura e três chamadas de juiz sem busca web, podendo gerar cobrança. As chaves permanecem somente no Compose/processo e nunca são impressas. A suíte padrão nunca executa esse script.

## Testes de integração no Postman

Importe `contracts/postman-collection.json` e execute a coleção inteira, em ordem, no **Collection Runner**. As 43 requisições incluem scripts de validação e encadeamento automático de IDs. A variável `baseUrl` aponta para `http://127.0.0.1:8085`.

Por padrão, `runProbes=false`: são executadas 22 requisições de infraestrutura, catálogo, revisões e entradas inválidas, sem chamadas ao provider. Os cadastros de teste usam um identificador `postman-UUID` novo em cada execução. Queries, revisões e evidências ficam preservadas no banco; não existe limpeza destrutiva na coleção.

Para testar o fluxo completo:

1. Configure `model` com o identificador explícito de um modelo disponível na sua conta e `credentialProfileId` com o perfil configurado na aplicação (`default` por padrão). A chave OpenAI fica somente no servidor.
2. Defina `runProbes=true`. Isso permite uma execução real e pode gerar cobrança. O grupo 05 só cadastra o modelo se ele ainda não existir; nunca sobrescreve um modelo existente.
3. Escolha `webSearch=OFF`, `AUTO` ou `REQUIRED`. Para testar os três, execute a coleção uma vez com cada valor. Modos com busca exigem um modelo compatível e `webSearchSupported=true` no catálogo. Um cadastro criado pela coleção em modo `OFF` usa `webSearchSupported=false`; atualize essa capacidade pelo catálogo antes de testar busca com o mesmo modelo.
4. Opcionalmente, defina `runCancellation=true` para criar outro probe e testar cancelamento. Uma chamada que já começou pode concluir normalmente.

O fluxo verifica idempotência (repetição e conflito), polling do job, filtros/paginação, tentativas, snapshots e SHA-256 dos bytes dos artifacts e do registro canônico. O polling depende do Runner/Newman; **Send** faz apenas uma consulta. `pollDelayMs=1000` e `maxPollAttempts=600` limitam a espera. Ajuste o timeout de scripts para pelo menos 10000 ms. Variáveis `pm_*` são internas e não devem ser sobrescritas no environment.

Com Node.js instalado, também é possível executar via Newman:

```powershell
# Testes básicos, sem chamadas à OpenAI
npx --yes newman@6.2.1 run .\contracts\postman-collection.json --timeout-request 15000 --timeout-script 10000

# Fluxo completo: usa a credencial configurada no servidor e pode gerar cobrança
npx --yes newman@6.2.1 run .\contracts\postman-collection.json --env-var 'runProbes=true' --env-var 'model=seu-modelo' --env-var 'webSearch=OFF' --timeout-request 15000 --timeout-script 10000
```

Concorrência, leases, reinício, falhas controladas de rede e proteção de imutabilidade no banco são verificados pela suíte Maven/Testcontainers. A coleção complementa essa suíte pelo contrato HTTP.

## Usar Gemini

O adapter `gemini / generate-content` utiliza a Gemini Developer API com chave do Google AI Studio, sem SDK adicional. A migration V2 cadastra provider e surface no próximo início da aplicação; modelos continuam explícitos. OpenAI permanece disponível.

1. Configure `GEMINI_API_KEY` nas **Environment variables** da configuração `CaptureApplication` do IntelliJ e reinicie a aplicação. Alternativamente, coloque `GEMINI_API_KEY=...` no `.env` e inicie por `infra/scripts/run-local.ps1`, que carrega esse arquivo. Executar pela IDE não carrega `.env` automaticamente.
2. Importe `contracts/postman-gemini-collection.json`, que já seleciona `provider=gemini`, `credentialProfileId=gemini` e `webSearch=OFF`. Defina `model` com o ID disponível na sua conta, sem prefixo `models/`, e `runProbes=true`. Execute a coleção inteira pelo Runner. A coleção principal também aceita `provider=gemini`; nesse caso altere também `credentialProfileId=gemini`.
3. Para habilitar Grounding with Google Search, use `webSearch=AUTO` e um modelo cadastrado com `webSearchSupported=true`. O adapter rejeita `REQUIRED` antes de criar jobs: a integração não garante que a busca ocorrerá. O Google retorna as fontes disponíveis em `groundingMetadata`, preservado integralmente nos bytes do artifact.

Target de exemplo (a disponibilidade do modelo depende da conta):

```json
{"provider":"gemini","surface":"generate-content","model":"gemini-2.5-flash","credentialProfileId":"gemini"}
```

O request contém um único conteúdo do usuário, instruções explícitas em `systemInstruction`, `candidateCount=1` e `store=false`; não reutiliza conversas ou caches explícitos. Idioma e localização permanecem no snapshot; o adapter não inventa parâmetros geográficos nem adiciona instruções ocultas. A chave é adicionada como `x-goog-api-key` somente no transporte, depois da persistência do request preparado. Ela não vai na URL ou nas evidências.

O run registra `modelVersion` como modelo reportado, `usageMetadata` como usage e `finishReason` como status do provider. `STOP` com conteúdo válido conclui o job; `MAX_TOKENS`, bloqueios reportados e respostas inválidas encerram como falha preservando a resposta. Esse tratamento é operacional e não classifica o texto. HTTP 429/408/5xx seguem a política compartilhada de retries.

Smoke real separado, com a stack completa já configurada:

```powershell
.\infra\scripts\smoke-live.ps1 -Provider gemini -Model 'ID-do-modelo-da-sua-conta'
```

O smoke pode gerar cobrança, exige um target Gemini já operacional no endpoint `available-targets` e não faz parte da suíte automática. Referências: [generateContent](https://ai.google.dev/api/generate-content) e [Grounding with Google Search](https://ai.google.dev/gemini-api/docs/generate-content/google-search).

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

Retry somente para HTTP 408, 429 e 5xx, com jitter exponencial e `Retry-After` como limite inferior. Auth/validação, resposta inválida ou término sem sucesso reportado pelo provider são terminais. O adapter reconhece `completed` na OpenAI e `STOP` com conteúdo válido no Gemini. HTTP e status do provider são fatos separados; recusa no texto não é interpretada. Reenvio para o provider não possui garantia de execução única.

Timeout ou conexão perdida podem ocorrer depois do recebimento pelo provider. Não há retry automático nesses casos. Lease abandonada com tentativa preparada gera run `INTERRUPTED`, com resultado incerto, sem inventar resposta, HTTP status ou duração monotônica. Reserva abandonada antes da preparação retorna à fila sem inventar tentativa. Token antigo não pode finalizar um job recuperado.

## Orquestração de Product Execution

O worker de aplicação deriva toda etapa de estado persistido. Ele cria um
`AnalysisContext` pela API privada a partir do snapshot imutável da Execution,
submete exatamente um `ProbeRequest` idempotente por `ExecutionItem`, acompanha
os retries internos do mesmo `probe_job` e escolhe somente a Run da tentativa
terminal mais recente. Tentativas anteriores continuam auditáveis, mas não
viram samples adicionais.

Quando todas as samples possuem `selected_run_id`, o worker envia exatamente
esses IDs em um batch idempotente ao Analysis e projeta os estados dos itens e
os IDs consolidados de volta em `app.execution_items`. Os contadores da
Execution são recalculados das tabelas reais; não existe progresso sintético em
memória. Falhas transitórias da fronteira interna usam backoff persistido, e um
restart retoma qualquer Execution em `CREATED`, `QUEUED`, `CAPTURING` ou
`ANALYZING`. O estado `FINALIZING` fica deliberadamente reservado para o PBI de
metric snapshots.

Artifacts guardam bytes em `bytea`; a serialização original é preservada quando não há sanitização. Credenciais configuradas, Bearer tokens e campos sensíveis estruturados são removidos; headers persistidos usam allowlist. Conteúdo alterado é marcado. SHA-256 cobre exatamente os bytes armazenados; `hash_scope` distingue `CAPTURED_BODY` de `SANITIZED_BODY`. O sanitizador não é um classificador geral de dados pessoais ou segredos arbitrários desconhecidos.

Runs preservam snapshots, referências, modelos solicitado/reportado, usage observado e versões. `canonical_record` usa JSON com chaves ordenadas recursivamente (`sorted-json/1.0`), UTF-8, sem whitespace; não é uma alegação de RFC 8785. `record_sha256` é calculado sobre esse texto exato. Para reproduzir um build local use `CAPTURE_RUNTIME_BUILD` com o SHA/identificador do build; default `local-0.1.0` é explicitamente não rastreável a um commit.

## Observabilidade e configuração

`/actuator/health` verifica aplicação e PostgreSQL; erro de migration impede a inicialização. `/actuator/metrics` expõe fila, workers, outcomes e duração. Logs JSON incluem job/run/attempt, nunca payloads ou credenciais. Não há stack externa de métricas.

Cada resposta HTTP do Java devolve `X-Request-ID`. Um identificador fornecido pelo
cliente só é aceito quando está no formato limitado do contrato; caso contrário,
o serviço gera um UUID. O mesmo identificador aparece no log estruturado
`request_completed`, junto de método, rota, status e duração, sem corpo ou
credencial. A Analysis mantém a mesma correlação nas chamadas internas e
responde com `X-Request-ID` próprio.

Configurações `capture.*` podem ser substituídas por variáveis Spring (`CAPTURE_CONCURRENCY`, `CAPTURE_STARTS_PER_MINUTE`, `CAPTURE_TIMEOUT_SECONDS`, `CAPTURE_MAX_ATTEMPTS`, `CAPTURE_WORKER_ENABLED`). Perfis adicionais de credencial podem ser definidos em configuração externa `capture.credentials.<perfil>`. O endpoint OpenAI pertence à configuração operacional do serviço, nunca ao corpo de um probe.

## Desligar

Use Ctrl+C no processo Java e depois:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml --profile app down
```

O volume é preservado. Não use `down -v` se quiser manter evidências. Agendamento recorrente, frontend, multiusuário, providers além de OpenAI/Gemini, retenção automática, object storage e Analysis Layer não fazem parte desta entrega.
