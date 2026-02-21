# Revisão crítica — Migrations SQL (001–005) — 2ª passada

Revisão das 5 migrations do Life OS. **Estado atual:** blockers e a maioria dos warnings da 1ª passada já foram corrigidos nas migrations. Abaixo: o que foi resolvido, o que ainda falta e achados da 2ª passada.

---

## ✅ Já corrigido nas migrations (desde a 1ª revisão)

| Item                                     | Migration | Correção aplicada                                                        |
| ---------------------------------------- | --------- | ------------------------------------------------------------------------ |
| budget_categories UNIQUE + NULL          | 004       | `UNIQUE NULLS NOT DISTINCT (user_id, parent_id, name)`                   |
| review_responses.vocabulary_id ON DELETE | 005       | `ON DELETE RESTRICT`                                                     |
| memories.importance CHECK                | 001       | `CHECK (importance >= 0 AND importance <= 2.0)`                          |
| life_areas updated_at                    | 002       | Coluna `updated_at` + trigger `set_updated_at()`                         |
| exercises seed idempotente               | 003       | `ON CONFLICT (name) DO NOTHING`                                          |
| diet_plans um ativo por usuário          | 003       | `CREATE UNIQUE INDEX ... ON diet_plans (user_id) WHERE is_active = TRUE` |
| budget_categories updated_at             | 004       | Coluna `updated_at` + trigger                                            |
| transactions.recurrence_rule             | 004       | `VARCHAR(256)`                                                           |
| vocabulary updated_at                    | 005       | Coluna `updated_at` + trigger `set_updated_at()`                         |

---

## 🔴 BLOCKER — Nenhum pendente

Os 2 blockers da 1ª revisão foram corrigidos. Nenhum blocker novo encontrado na 2ª passada.

---

## 🟡 WARNING — Ainda pendente ou novo

### 1. `001_core_tables.sql` — `conversations.message_count` sem trigger

**Problema:** Coluna desnormalizada; comentário diz “incrementado via trigger ou aplicação”, mas **não há trigger**. Se a aplicação não atualizar, o valor dessinca (ex.: UI com “0 mensagens” e dezenas de mensagens).

**Sugestão:** Criar trigger em `messages` (AFTER INSERT / DELETE) que atualize `conversations.message_count`, **ou** remover a coluna e usar `COUNT(*)` (ou view) quando o volume for aceitável.

---

### 2. `003_health_fitness_tables.sql` — `exercises`: `muscle_group` e `equipment` sem CHECK

**Problema:** Comentários descrevem valores esperados (chest, back, barbell, etc.), mas não há constraint. Typos ou valores inconsistentes prejudicam relatórios e filtros.

**Sugestão:** CHECK com lista fixa para `muscle_group` (e opcionalmente `equipment`) ou documentar que a aplicação é a fonte de verdade e validar em código.

---

### 3. `005_teaching_tables.sql` — `review_responses.topic_id` ON DELETE SET NULL + CHECK

**Problema (2ª passada):**

- `review_responses` tem `CHECK (vocabulary_id IS NOT NULL OR topic_id IS NOT NULL)`.
- `topic_id` tem `ON DELETE SET NULL`.
- Ao deletar um `learning_topic` que possui `review_responses` **apenas por topic_id** (vocabulary_id NULL), o SET NULL deixa a linha com (vocabulary_id=NULL, topic_id=NULL), o que **viola o CHECK**. O DELETE em `learning_topics` falha por constraint.

**Efeito:** Na prática é “RESTRICT” para tópicos que têm respostas de revisão só desse tópico — não dá para apagar o tópico sem antes remover ou reassociar essas respostas.

**Sugestão:** Deixar como está e **documentar** esse comportamento, ou trocar para `ON DELETE RESTRICT` em `topic_id` para deixar explícito que não se pode apagar tópico com respostas. Se o produto quiser “apagar tópico e manter respostas órfãs”, aí seria preciso relaxar o CHECK (ex.: permitir ambos NULL em casos de órfão) ou usar outra estratégia.

---

### 4. `001_core_tables.sql` — Extensão `uuid-ossp` redundante (PG 13+)

**Problema (2ª passada):** Comentário diz “gen_random_uuid() como fallback”. A partir do PostgreSQL 13, `gen_random_uuid()` é built-in (não exige extensão). Com PG 16, a extensão `uuid-ossp` é desnecessária se só `gen_random_uuid()` for usada.

**Sugestão:** NICE-TO-HAVE: remover `CREATE EXTENSION IF NOT EXISTS "uuid-ossp"` se não houver uso de funções como `uuid_generate_v4()`. Ou manter por compatibilidade com scripts que ainda usem uuid-ossp.

---

## 🟢 NICE-TO-HAVE — Melhorias para depois

- **001 — ai_interactions:** CHECK em `input_tokens`, `output_tokens` ≥ 0; `cost_usd` ≥ 0 (ou NULL); `latency_ms` ≥ 0 (ou NULL).
- **001 — embeddings.source_table:** CHECK ou enum com tabelas permitidas para evitar typos.
- **002/004/005 — Hierarquias:** Ciclos em `goals.parent_goal_id`, `budget_categories.parent_id`, `learning_topics.parent_id` não são impedidos no banco; aceitável deixar para a aplicação e documentar.
- **003 — workout_sets:** CHECK `duration_seconds` e `distance_meters` ≥ 0 (ou NULL).
- **004 — investment_holdings.current_price:** CHECK `current_price IS NULL OR current_price > 0`.
- **005 — vocabulary:** UNIQUE (subject_id, word) só se quiser impedir duplicata exata de palavra por disciplina.
- **005 — study_sessions.topic_id:** Sem ON DELETE; default RESTRICT. Deletar `learning_topic` que é referenciado por `study_sessions` falha. Consistente com o desenho; documentar se desejado.

---

## Checklist resumido (estado atual)

| Área                    | Status    | Observação                                                                                   |
| ----------------------- | --------- | -------------------------------------------------------------------------------------------- |
| FKs e constraints       | OK        | Blockers (budget_categories, review_responses) corrigidos                                    |
| Normalização            | OK        | Sem problemas relevantes                                                                     |
| Tipos (VARCHAR/DECIMAL) | OK        | recurrence_rule 256; demais adequados                                                        |
| JSONB vs colunas        | OK        | Uso coerente                                                                                 |
| Índices                 | OK        | user_id, datas, FKs, HNSW adequados                                                          |
| HNSW (pgvector)         | OK        | m=16, ef_construction=64, vector_cosine_ops                                                  |
| Soft delete (is_active) | OK        | Uso consistente                                                                              |
| updated_at              | OK        | life_areas, budget_categories, vocabulary com coluna + trigger                               |
| Cascades / ON DELETE    | 1 warning | topic_id SET NULL pode falhar DELETE por causa do CHECK (comportamento = RESTRICT implícito) |
| LangGraph               | OK        | langgraph_thread_id suficiente; dual-write OK                                                |
| Pendente                | 1 warning | message_count sem trigger                                                                    |

---

## Compatibilidade com LangGraph

- Tabelas de aplicação independentes dos checkpoints: OK.
- Dual-write: único ponto frágil é `message_count` (trigger ou disciplina na aplicação).
- `langgraph_thread_id` em `conversations`: suficiente para ligar ao LangGraph; UNIQUE garante 1:1 por thread.

---

## Próximos passos sugeridos

1. **Decidir política para `message_count`:** trigger em `messages` ou remover coluna e usar COUNT/view.
2. **Documentar** o comportamento de DELETE em `learning_topics` quando existem `review_responses` só por `topic_id` (DELETE falha; equivalente a RESTRICT).
3. Opcional: CHECK em `exercises.muscle_group` (e/ou `equipment`) ou validação na aplicação.
4. Deixar NICE-TO-HAVE para iteração posterior.
