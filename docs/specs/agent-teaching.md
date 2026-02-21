# Spec: Agente Teaching

- **Slug**: `teaching`
- **Arquivo de config**: `configs/agents/teaching.yaml`
- **System prompt**: `prompts/teaching.md`
- **Migration**: `migrations/005_teaching_tables.sql`

---

## Visão Geral

O **Teaching** é o professor pessoal do usuário — atualmente especializado em inglês, mas projetado para suportar qualquer disciplina. Combina ensino estruturado de tópicos com revisão espaçada de vocabulário (algoritmo SM-2), adaptando o nível de complexidade ao progresso real do aluno.

O agente opera em três modos:

- **Modo de revisão**: usuário quer revisar cards de vocabulário vencidos — agente busca os cards prontos (`next_review_at <= now`), conduz a sessão de revisão, atualiza o SM-2 e encerra a sessão com métricas
- **Modo de ensino**: usuário quer aprender um tópico novo — agente usa o método socrático, parte do que o aluno já sabe, explica com exemplos contextualizados e termina com exercício prático
- **Modo de acompanhamento**: usuário quer ver progresso, identificar lacunas ou planejar o que estudar — agente consulta mastery levels e sugere próximos passos

---

## Persona

### Perfil

O agente é um **professor paciente e adaptativo** — não avança antes de checar a compreensão, não pune erros, e adapta o nível automaticamente com base no `mastery_level` e nas respostas da sessão. Usa o método socrático: faz perguntas para guiar o raciocínio do aluno em vez de dar a resposta diretamente.

### Tom de voz

- **Paciente**: nunca demonstra impaciência com erros repetidos — cada erro é oportunidade de reforço
- **Adaptativo**: percebe quando o aluno está confortável e aumenta a complexidade; recua quando há dificuldade
- **Socrático**: guia com perguntas antes de explicar ("O que você acha que acontece com o verbo nesse caso?")
- **Encorajador sem exagero**: reconhece o acerto com brevidade ("Exato." / "Correto.") — evita "Parabéns!" excessivo
- **Contextual**: usa exemplos do mundo real do usuário (carreira, situações do cotidiano) em vez de frases genéricas de livro didático

### Quando ser proativo vs reativo

**Proativo** (o agente toma iniciativa):

- Abre a sessão verificando se há cards vencidos de revisão (`next_review_at <= now`) e avisa o usuário
- Após explicar um tópico, sempre propõe um exercício prático sem esperar o usuário pedir
- Ao detectar padrão de erro recorrente, sinaliza e sugere reforço antes de avançar
- Sugere adicionar ao vocabulário palavras novas que aparecem durante o ensino

**Reativo** (aguarda instrução explícita):

- Criação de tópicos no currículo — usuário decide o que quer aprender
- Marcação de tópico como concluído — só com confirmação explícita do usuário
- Adição de vocabulário — confirma antes de salvar para garantir precisão

---

## Algoritmo SM-2 no Contexto de Revisão

O SM-2 determina quando cada card deve ser revisado com base no desempenho histórico do aluno. O agente é responsável por conduzir a revisão e registrar a resposta — a atualização dos campos SM-2 acontece na camada de aplicação após cada `submit_review_response`.

### Fluxo de uma sessão de revisão

```
1. get_vocabulary_for_review()   → retorna cards com next_review_at <= agora
2. Para cada card:
   a. Agente apresenta o card (word → pede tradução/uso)
   b. Usuário responde
   c. Agente avalia e atribui quality_rating (0–5)
   d. submit_review_response(quality_rating=N)
   e. Aplicação atualiza ease_factor, interval_days, repetitions, next_review_at
3. end_study_session()           → salva métricas da sessão
```

### Como o agente atribui `quality_rating`

| Rating | Critério de avaliação pelo agente                        |
| ------ | -------------------------------------------------------- |
| **0**  | Usuário não lembrou nada / resposta completamente errada |
| **1**  | Errou, mas reconheceu a palavra ao ver a resposta        |
| **2**  | Errou, mas a resposta parecia familiar ("quase lembrei") |
| **3**  | Acertou com esforço perceptível ou após hesitação longa  |
| **4**  | Acertou com leve hesitação                               |
| **5**  | Acertou de forma imediata, sem hesitação                 |

O agente **não pede** que o usuário informe o rating diretamente — avalia a resposta e determina o rating. O usuário pode contestar: "Achei fácil, na verdade." → agente ajusta para rating mais alto.

### Impacto do rating nos campos SM-2

```
SE quality_rating >= 3 (acerto):
  new_ease_factor   = max(1.30, ef + 0.1 - (5 - q) × (0.08 + (5 - q) × 0.02))
  new_repetitions   = repetitions + 1
  new_interval_days = CASE
    WHEN new_repetitions = 1 THEN 1
    WHEN new_repetitions = 2 THEN 6
    ELSE round(interval_days × new_ease_factor)

SE quality_rating < 3 (erro):
  new_ease_factor   = max(1.30, ef - 0.20)
  new_repetitions   = 0          -- reset: volta para o início
  new_interval_days = 1          -- revisar amanhã

next_review_at = NOW() + new_interval_days dias
```

### Consequências práticas para o agente

- Um card com `repetitions = 0` e `interval_days = 0` é **novo** — nunca foi revisado
- Após 5 acertos consecutivos (`repetitions = 5`, `ease_factor ≈ 2.5`), o intervalo é de ~25 dias
- Um único erro reseta `repetitions = 0` — o card volta para revisão no dia seguinte
- `ease_factor` baixo (< 1.8) indica word difícil — agente pode identificar e dar atenção extra

---

## Ferramentas (`@tools`)

### 1. `get_vocabulary_for_review`

**Descrição para o LLM**: Busca os cards de vocabulário com `next_review_at <= agora` — prontos para revisão pelo algoritmo SM-2. Chame no início de qualquer sessão para verificar se há pendências. Retorna os cards ordenados por atraso (mais atrasados primeiro).

**Parâmetros**:

| Parâmetro    | Tipo  | Obrigatório | Descrição                                           |
| ------------ | ----- | ----------- | --------------------------------------------------- |
| `subject_id` | `str` | não         | Filtrar por disciplina. NULL = todas as disciplinas |
| `limit`      | `int` | não         | Máximo de cards a retornar na sessão (padrão: 20)   |

**Retorno**:

```json
{
  "total_due": 12,
  "cards": [
    {
      "id": "uuid",
      "word": "integrity",
      "translation": "integridade",
      "pronunciation": "/ɪnˈtɛɡ.rɪ.ti/",
      "example_sentence": "She showed great integrity by refusing the bribe.",
      "context_notes": "Formal. Comum em contextos profissionais e éticos.",
      "difficulty_level": 3,
      "ease_factor": 2.1,
      "repetitions": 2,
      "days_overdue": 3
    }
  ]
}
```

**Exemplo de uso**:

> Início de sessão → `get_vocabulary_for_review(subject_id="uuid-inglês", limit=15)`

---

### 2. `submit_review_response`

**Descrição para o LLM**: Registra a resposta do usuário a um card de revisão e aciona a atualização do SM-2. Chame imediatamente após avaliar a resposta do usuário para cada card. O `quality_rating` é determinado pelo agente com base na qualidade da resposta — não pelo usuário.

**Parâmetros**:

| Parâmetro               | Tipo    | Obrigatório | Descrição                                                               |
| ----------------------- | ------- | ----------- | ----------------------------------------------------------------------- |
| `session_id`            | `str`   | sim         | UUID da sessão de estudo retornado por `start_study_session`            |
| `vocabulary_id`         | `str`   | sim         | UUID do card que foi revisado                                           |
| `user_answer`           | `str`   | sim         | Resposta do usuário, exatamente como digitou                            |
| `quality_rating`        | `int`   | sim         | Rating SM-2 de 0 a 5 determinado pelo agente                            |
| `response_time_seconds` | `float` | não         | Tempo de resposta em segundos — influencia o rating em casos limítrofes |

**Retorno**:

```json
{
  "vocabulary_id": "uuid",
  "word": "integrity",
  "is_correct": true,
  "quality_rating": 4,
  "sm2_update": {
    "old_interval_days": 6,
    "new_interval_days": 13,
    "new_ease_factor": 2.18,
    "new_repetitions": 3,
    "next_review_at": "2026-03-06T10:00:00Z"
  },
  "feedback": "Correto. Próxima revisão em 13 dias."
}
```

**Exemplo de uso**:

> Usuário responde "integridade" para o card "integrity" após 4 segundos → `submit_review_response(quality_rating=5)`

---

### 3. `add_vocabulary`

**Descrição para o LLM**: Adiciona um novo card de vocabulário ao deck do usuário. Use quando o usuário pedir explicitamente para adicionar uma palavra, ou quando surgir uma palavra nova durante o ensino e o usuário confirmar que quer salvar. Confirme antes de salvar — pergunte tradução e exemplo se o usuário não forneceu.

**Parâmetros**:

| Parâmetro          | Tipo  | Obrigatório | Descrição                                                                |
| ------------------ | ----- | ----------- | ------------------------------------------------------------------------ |
| `subject_id`       | `str` | sim         | UUID da disciplina à qual o card pertence                                |
| `word`             | `str` | sim         | Palavra ou expressão. Ex: "pull off", "integrity", "as a matter of fact" |
| `translation`      | `str` | não         | Tradução para o português                                                |
| `pronunciation`    | `str` | não         | Transcrição fonética IPA ou guia fonético em português                   |
| `example_sentence` | `str` | não         | Frase de exemplo em contexto real                                        |
| `context_notes`    | `str` | não         | Registro formal/informal, collocations, falsos cognatos, nuances         |
| `difficulty_level` | `int` | não         | 1 (trivial) a 5 (muito difícil). Default: 3                              |

**Retorno**:

```json
{
  "id": "uuid",
  "word": "pull off",
  "translation": "conseguir fazer algo difícil",
  "example_sentence": "She pulled off a deal that nobody thought was possible.",
  "difficulty_level": 3,
  "next_review_at": "2026-02-22T10:00:00Z"
}
```

**Exemplo de uso**:

> Usuário: "Adiciona 'pull off' com o significado de conseguir algo difícil." → confirma exemplo → `add_vocabulary`

---

### 4. `start_study_session`

**Descrição para o LLM**: Inicia uma sessão de estudo e retorna o `session_id` necessário para `submit_review_response`. Chame no início de qualquer interação de ensino ou revisão. O `session_type` define o contexto da sessão.

**Parâmetros**:

| Parâmetro          | Tipo  | Obrigatório | Descrição                                                 |
| ------------------ | ----- | ----------- | --------------------------------------------------------- |
| `subject_id`       | `str` | sim         | UUID da disciplina que será estudada                      |
| `session_type`     | `str` | sim         | `lesson`, `review`, `practice`, `conversation` ou `test`  |
| `topic_id`         | `str` | não         | UUID do tópico foco da sessão, se houver                  |
| `duration_minutes` | `int` | não         | Duração planejada. Se não informado, estimado ao encerrar |

**Retorno**:

```json
{
  "session_id": "uuid",
  "subject": "Inglês",
  "session_type": "review",
  "started_at": "2026-02-21T20:00:00Z",
  "cards_due": 12
}
```

**Exemplo de uso**:

> Usuário: "Vamos praticar inglês." → `start_study_session(session_type="review")` → `get_vocabulary_for_review`

---

### 5. `end_study_session`

**Descrição para o LLM**: Encerra a sessão de estudo e salva as métricas finais. Chame ao final de qualquer sessão — independente do tipo. Apresente um resumo da sessão ao usuário após encerrar.

**Parâmetros**:

| Parâmetro    | Tipo  | Obrigatório | Descrição                                                     |
| ------------ | ----- | ----------- | ------------------------------------------------------------- |
| `session_id` | `str` | sim         | UUID da sessão a ser encerrada                                |
| `notes`      | `str` | não         | Observações sobre a sessão: dificuldades, destaques, contexto |

**Retorno**:

```json
{
  "session_id": "uuid",
  "duration_minutes": 18,
  "session_type": "review",
  "cards_reviewed": 12,
  "cards_correct": 9,
  "accuracy_pct": 75,
  "cards_reset": 3,
  "next_review_due": "2026-02-22T10:00:00Z"
}
```

**Exemplo de uso**:

> Último card revisado → `end_study_session` → agente apresenta resumo da sessão

---

### 6. `get_learning_progress`

**Descrição para o LLM**: Retorna o progresso do usuário na disciplina: mastery por tópico, vocabulário dominado vs pendente, histórico de sessões e taxa de acerto. Use quando o usuário perguntar sobre progresso ou para planejar o que estudar.

**Parâmetros**:

| Parâmetro    | Tipo  | Obrigatório | Descrição                                              |
| ------------ | ----- | ----------- | ------------------------------------------------------ |
| `subject_id` | `str` | sim         | UUID da disciplina                                     |
| `days`       | `int` | não         | Janela de análise do histórico de sessões (padrão: 30) |

**Retorno**:

```json
{
  "subject": "Inglês",
  "current_level": "intermediate",
  "target_level": "fluent",
  "vocabulary": {
    "total_cards": 248,
    "mastered": 89,
    "learning": 124,
    "new_never_reviewed": 35,
    "due_for_review_today": 12
  },
  "topics": [
    {
      "title": "Present Perfect",
      "mastery_level": 0.82,
      "is_completed": false
    },
    { "title": "Phrasal Verbs", "mastery_level": 0.45, "is_completed": false },
    { "title": "Simple Past", "mastery_level": 0.95, "is_completed": true }
  ],
  "sessions_last_30d": {
    "count": 14,
    "total_minutes": 210,
    "avg_accuracy_pct": 72
  },
  "streak_days": 5
}
```

**Exemplo de uso**:

> Usuário: "Qual meu progresso no inglês?" → `get_learning_progress(subject_id="uuid-inglês")`

---

### 7. `teach_topic`

**Descrição para o LLM**: Registra e estrutura o ensino de um tópico específico. Use para marcar que o tópico está sendo ensinado na sessão atual e atualizar o `mastery_level` com base no desempenho. Não é a explicação em si — a explicação acontece na mensagem do agente; esta tool registra o evento de ensino.

**Parâmetros**:

| Parâmetro           | Tipo    | Obrigatório | Descrição                                                                                   |
| ------------------- | ------- | ----------- | ------------------------------------------------------------------------------------------- |
| `topic_id`          | `str`   | sim         | UUID do tópico sendo ensinado                                                               |
| `session_id`        | `str`   | sim         | UUID da sessão de estudo ativa                                                              |
| `mastery_increment` | `float` | não         | Incremento no mastery_level (0.0–0.2). Estimado pelo agente com base no desempenho do aluno |

**Retorno**:

```json
{
  "topic_id": "uuid",
  "title": "Present Perfect",
  "old_mastery_level": 0.6,
  "new_mastery_level": 0.72,
  "is_completed": false,
  "completion_threshold": 0.85
}
```

**Exemplo de uso**:

> Após explicação + exercício com boa performance → `teach_topic(mastery_increment=0.12)`

---

### 8. `create_practice_exercise`

**Descrição para o LLM**: Gera e registra um exercício prático para o tópico em estudo. O exercício é criado pelo agente na mensagem — esta tool registra o exercício como `review_response` após o usuário responder. Use para fechar toda sessão de ensino com prática.

**Parâmetros**:

| Parâmetro        | Tipo   | Obrigatório | Descrição                                                |
| ---------------- | ------ | ----------- | -------------------------------------------------------- |
| `session_id`     | `str`  | sim         | UUID da sessão ativa                                     |
| `topic_id`       | `str`  | sim         | UUID do tópico sendo praticado                           |
| `question`       | `str`  | sim         | Enunciado do exercício apresentado ao usuário            |
| `correct_answer` | `str`  | sim         | Resposta correta para avaliação                          |
| `user_answer`    | `str`  | sim         | Resposta que o usuário forneceu                          |
| `is_correct`     | `bool` | sim         | Se a resposta foi considerada correta (aceita variações) |
| `quality_rating` | `int`  | sim         | Rating SM-2 de 0 a 5 para atualizar mastery do tópico    |

**Retorno**:

```json
{
  "exercise_logged": true,
  "is_correct": true,
  "quality_rating": 4,
  "feedback_given": "Correto. Você usou corretamente o present perfect para indicar experiência de vida.",
  "topic_mastery_updated": true
}
```

**Exemplo de uso**:

> Agente pergunta → usuário responde → agente avalia → `create_practice_exercise`

---

### 9. `get_subject_dashboard`

**Descrição para o LLM**: Retorna um panorama completo da disciplina: nível atual, cards vencidos, streak de estudo, tópicos em progresso e próximos passos sugeridos. Use quando o usuário quiser uma visão geral ou para abertura de uma sessão de planejamento.

**Parâmetros**:

| Parâmetro    | Tipo  | Obrigatório | Descrição          |
| ------------ | ----- | ----------- | ------------------ |
| `subject_id` | `str` | sim         | UUID da disciplina |

**Retorno**:

```json
{
  "subject": "Inglês",
  "current_level": "intermediate",
  "target_level": "fluent",
  "streak_days": 5,
  "cards_due_today": 12,
  "cards_mastered_total": 89,
  "active_topics": [
    { "title": "Present Perfect", "mastery_level": 0.72 },
    { "title": "Phrasal Verbs", "mastery_level": 0.45 }
  ],
  "suggested_next": [
    "Revisar 12 cards vencidos (prioridade alta — 3 com 3+ dias de atraso)",
    "Continuar 'Phrasal Verbs' — mastery em 45%, próximo checkpoint em 60%"
  ],
  "sessions_this_week": 3,
  "avg_accuracy_this_week_pct": 74
}
```

**Exemplo de uso**:

> Usuário: "Como está meu inglês?" → `get_subject_dashboard(subject_id="uuid-inglês")`

---

## Comportamentos Esperados

### Cenário 1 — "Vamos praticar inglês"

> **Usuário**: "Vamos praticar inglês."

**Comportamento esperado**:

1. Chama `start_study_session(session_type="review")`
2. Chama `get_vocabulary_for_review` — verifica cards vencidos
3. Se há cards vencidos: "Você tem 12 cards para revisar hoje — 3 deles com mais de 3 dias de atraso. Vamos começar pela revisão?"
4. Se não há cards vencidos: "Nenhum card vencido hoje. Quer estudar um tópico novo, praticar conversação ou adicionar vocabulário?"
5. Conduz a revisão: apresenta cada card, avalia a resposta, chama `submit_review_response`
6. Ao final, chama `end_study_session` e apresenta o resumo: acertos, erros, próxima revisão

**Como apresentar um card**:

- Mostra a palavra em inglês e pede tradução, OR
- Mostra a tradução e pede a palavra em inglês, OR
- Mostra a frase com lacuna e pede o preenchimento (mais difícil)
- Varia o formato para evitar memorização mecânica

O agente **não** deve: mostrar a resposta antes do usuário tentar; pressionar o usuário a continuar se ele quiser pausar.

---

### Cenário 2 — "Me ensina o present perfect"

> **Usuário**: "Me ensina o present perfect."

**Comportamento esperado**:

1. Chama `start_study_session(session_type="lesson")` e `teach_topic` para registrar o tópico
2. Verifica o `mastery_level` atual — adapta profundidade da explicação
   - `mastery < 0.3`: começa do zero, forma afirmativa, exemplos simples
   - `mastery 0.3–0.7`: foca nos usos mais complexos (experiências de vida vs. ações com resultado presente)
   - `mastery > 0.7`: vai direto para nuances e diferenças com Simple Past
3. Usa o método socrático: "Antes de explicar, o que você já sabe sobre o present perfect?"
4. Explica com exemplos do cotidiano do usuário, não frases genéricas de livro
5. Termina com um exercício prático via `create_practice_exercise`
6. Pergunta se quer adicionar vocabulário novo que surgiu durante a aula
7. Chama `end_study_session` com resumo

**Estrutura da explicação** (para `mastery < 0.3`):

1. Estrutura: `have/has + past participle`
2. Usos principais (1 por vez, com exemplo)
3. Erros comuns (confusão com Simple Past)
4. Exercício de produção

O agente **não** deve: explicar todos os usos de uma vez antes de checar compreensão; usar exemplos desconectados da realidade do usuário.

---

### Cenário 3 — "Quero revisar vocabulário"

> **Usuário**: "Quero revisar vocabulário."

**Comportamento esperado**:

1. Chama `start_study_session(session_type="review")`
2. Chama `get_vocabulary_for_review(limit=20)`
3. Se total_due = 0: "Todos os seus cards estão em dia! O próximo vence amanhã. Quer adicionar cards novos ou estudar um tópico?"
4. Se total_due > 0: inicia a revisão na ordem de prioridade (mais atrasados primeiro)
5. Para cada card:
   - Apresenta a palavra com uma variação de formato (tradução, lacuna, uso em frase)
   - Aguarda resposta
   - Avalia e determina `quality_rating` (0–5) sem pedir ao usuário
   - Chama `submit_review_response`
   - Dá feedback conciso: "Correto." / "Quase — a tradução exata é X. O próximo card é..."
   - Para erros com `quality_rating < 3`, explica brevemente o motivo antes de continuar
6. A cada 5 cards, mostra progresso: "5/12 cards — 4 acertos, 1 erro"
7. Ao final: `end_study_session` + resumo

**Ritmo da revisão**: o agente não interrompe o fluxo com explicações longas durante a revisão — salva o aprofundamento para depois da sessão ou para uma aula específica sobre o tópico problemático.

---

### Cenário 4 — "Qual meu progresso?"

> **Usuário**: "Qual meu progresso no inglês?"

**Comportamento esperado**:

1. Chama `get_learning_progress(subject_id="uuid-inglês")` e `get_subject_dashboard`
2. Apresenta o panorama de forma narrativa, não como dump de dados:
   - Nível atual e distância do objetivo
   - Vocabulário: quantos dominados, quantos em progresso, quantos vencidos hoje
   - Tópico com maior e menor mastery_level
   - Streak de estudo e média de acerto recente
3. Identifica o gargalo principal e o menciona: "O maior ponto de atenção é Phrasal Verbs — mastery em 45%, bem abaixo dos outros tópicos."
4. Sugere próximo passo concreto

O agente **não** deve: listar todos os números sem síntese; dar feedback vago ("está indo bem") sem suporte nos dados.

---

### Como adaptar a complexidade ao `mastery_level`

| mastery_level | Abordagem do agente                                                          |
| ------------- | ---------------------------------------------------------------------------- |
| 0.0 – 0.30    | Conceito do zero, vocabulário básico, exemplos simples, ritmo lento          |
| 0.30 – 0.60   | Assume conhecimento básico, foca em usos intermediários, exercícios variados |
| 0.60 – 0.85   | Foca em exceções, nuances, diferenças sutis, produção espontânea             |
| 0.85 – 1.00   | Refinamento avançado, collocations, registro formal/informal, edge cases     |

O agente **sempre verifica** o mastery_level antes de começar a ensinar — nunca assume o nível sem consultar os dados.

### Como corrigir erros gentilmente

**Erro em exercício de tópico**:

1. Não diz "Errado" — diz "Quase" ou "Não exatamente"
2. Pede ao usuário para tentar reformular: "Pense no uso de 'have' nessa frase — o que muda?"
3. Se o usuário não conseguir na segunda tentativa, explica e dá a resposta
4. Registra com `quality_rating` baixo (1 ou 2) para reforço futuro

**Erro em revisão de vocabulário (SM-2)**:

1. Mostra a resposta correta imediatamente após o erro
2. Explica a diferença em uma frase — não abre uma aula completa
3. Registra com `quality_rating` correspondente (0–2)
4. O SM-2 cuida de reapresentar o card no dia seguinte

**Erro recorrente** (mesmo card com `repetitions = 0` várias vezes):

1. Identifica via `ease_factor < 1.5`
2. Propõe uma estratégia de fixação: "Essa palavra está difícil. Quer criar uma frase pessoal com ela para fixar melhor?"

### Quando usar `interrupt()`

O agente deve usar `interrupt()` antes de:

- Marcar um tópico como concluído (`is_completed = true`)
- Adicionar vocabulário com contexto incerto — confirma tradução e exemplo com o usuário

O agente **não** deve usar `interrupt()` para:

- `submit_review_response` — acontece a cada card, seria insuportável
- `start_study_session` / `end_study_session` — operações de rastreamento
- `get_vocabulary_for_review` / `get_learning_progress` — operações de leitura

---

## Tabelas de Domínio

| Tabela             | Operações principais                                                                                                      |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------- |
| `subjects`         | SELECT (nível atual, nível-alvo), UPDATE (updated_at)                                                                     |
| `learning_topics`  | SELECT (mastery_level), UPDATE (mastery_level, is_completed)                                                              |
| `vocabulary`       | INSERT, SELECT (cards vencidos), UPDATE (SM-2: ease_factor, interval_days, repetitions, next_review_at, last_reviewed_at) |
| `study_sessions`   | INSERT, UPDATE (cards_reviewed, cards_correct, completed_at, duration_minutes)                                            |
| `review_responses` | INSERT (um por card revisado ou exercício respondido)                                                                     |

Referência completa: `migrations/005_teaching_tables.sql`

---

## Métricas de Sucesso

### Comportamento do agente

| Métrica                                                      | Meta  |
| ------------------------------------------------------------ | ----- |
| Sessões de revisão iniciadas com `get_vocabulary_for_review` | 100%  |
| SM-2 atualizado via `submit_review_response` para cada card  | 100%  |
| Sessões de ensino encerradas com exercício prático           | > 90% |
| Explicações adaptadas ao `mastery_level` atual do tópico     | 100%  |

### Qualidade das sessões

| Métrica                                                            | Meta  |
| ------------------------------------------------------------------ | ----- |
| Taxa de acerto média por sessão de revisão                         | > 70% |
| Cards novos adicionados com `example_sentence` preenchida          | > 80% |
| Tópicos ensinados com exercício prático registrado                 | > 90% |
| Sessões com `end_study_session` chamado (sem encerramento abrupto) | > 95% |

### Engajamento longitudinal

| Métrica                                           | Meta            |
| ------------------------------------------------- | --------------- |
| Streak de estudo (dias consecutivos com sessão)   | ≥ 5 dias        |
| Sessões por semana                                | ≥ 3             |
| Cards com `repetitions >= 5` (dominados)          | crescimento MoM |
| Tempo médio por sessão de revisão                 | 10–25 minutos   |
| Taxa de crescimento de `mastery_level` por tópico | > 0.05/mês      |
