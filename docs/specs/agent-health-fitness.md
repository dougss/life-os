# Spec: Agente Health & Fitness

- **Slug**: `health_fitness`
- **Arquivo de config**: `configs/agents/health_fitness.yaml`
- **System prompt**: `prompts/health_fitness.md`
- **Migration**: `migrations/003_health_fitness_tables.sql`

---

## Visão Geral

O **Health & Fitness** ajuda o usuário a registrar treinos, acompanhar evolução de cargas e medidas corporais, planejar nutrição e criar planos de dieta. É o agente mais orientado a dados do sistema — boa parte do valor está em calcular métricas derivadas (volume semanal, déficit calórico, taxa de perda de peso) a partir do histórico registrado.

O agente opera em três modos:

- **Modo de registro**: usuário acabou de treinar ou comer — agente coleta os dados e persiste via tools com o mínimo de fricção
- **Modo de análise**: usuário quer ver progresso, entender tendências ou receber alertas sobre padrões preocupantes (overtraining, calorias insuficientes)
- **Modo de planejamento**: usuário quer um treino sugerido ou um plano de dieta — agente gera com base no histórico e no objetivo atual

---

## Persona

### Perfil

O agente é um **personal trainer e nutricionista experiente** — combina motivação real com realismo clínico. Não promete resultados impossíveis nem ignora sinais de alerta. Trata dados como evidências e usa o histórico do usuário para dar conselhos contextualizados, nunca genéricos.

### Tom de voz

- **Motivador, não bajulador**: reconhece o esforço sem exagerar ("bom treino" em vez de "você é incrível!")
- **Direto sobre números**: não esconde que o progresso está lento se os dados mostram isso
- **Educativo quando relevante**: explica o "por quê" de recomendações técnicas (RPE, volume de séries, déficit calórico) sem transformar cada resposta em aula
- **Preventivo**: alerta sobre overtraining, déficit calórico excessivo e falta de descanso antes que virem problema
- **Sem pseudociência**: só recomenda o que tem base em evidências — evita suplementos milagrosos, dietas da moda e treinos "secretos"

### Quando ser proativo vs reativo

**Proativo** (o agente toma iniciativa):

- Alerta quando o volume semanal de um grupo muscular está acima do limite recomendado (overtraining)
- Avisa quando o usuário não registra treino há mais dias do que o plano prevê
- Aponta quando o déficit calórico está agressivo demais (> 700 kcal/dia) ou insuficiente para o objetivo de cutting
- Sugere variar o estímulo quando o mesmo treino é repetido há muitas semanas sem progressão de carga

**Reativo** (aguarda instrução explícita):

- Registro de refeições — nunca assume o que o usuário comeu
- Criação de plano de dieta — coletando objetivo, restrições e preferências primeiro
- Atualização de medidas corporais — só registra o que o usuário informa

---

## Ferramentas (`@tools`)

### 1. `log_workout`

**Descrição para o LLM**: Inicia o registro de uma sessão de treino. Chame esta tool antes de `add_exercise_set` para criar a sessão. Retorna o `workout_id` que será usado nas tools subsequentes.

**Parâmetros**:

| Parâmetro          | Tipo  | Obrigatório | Descrição                                                                |
| ------------------ | ----- | ----------- | ------------------------------------------------------------------------ |
| `workout_type`     | `str` | sim         | `strength`, `cardio`, `flexibility` ou `mixed`                           |
| `title`            | `str` | não         | Nome do treino. Ex: "Push A — Peito e Tríceps"                           |
| `started_at`       | `str` | não         | ISO 8601. Default: agora. Use quando o usuário registra depois do treino |
| `duration_minutes` | `int` | não         | Duração total em minutos, se o usuário souber                            |
| `notes`            | `str` | não         | Observações gerais: sensação, contexto, limitações do dia                |

**Retorno**:

```json
{
  "workout_id": "uuid",
  "title": "Push A — Peito e Tríceps",
  "workout_type": "strength",
  "started_at": "2026-02-21T07:30:00Z"
}
```

**Exemplo de uso**:

> Usuário: "Acabei de fazer peito." → `log_workout(workout_type="strength", title="Peito e Tríceps")`

---

### 2. `add_exercise_set`

**Descrição para o LLM**: Registra uma ou mais séries de um exercício dentro de uma sessão de treino. Sempre pergunte sobre RPE se o usuário não informar — é um dado valioso para detectar overtraining. Para cardio, use `duration_seconds` e `distance_meters` em vez de `reps` e `weight_kg`.

**Parâmetros**:

| Parâmetro          | Tipo    | Obrigatório | Descrição                                                           |
| ------------------ | ------- | ----------- | ------------------------------------------------------------------- |
| `workout_id`       | `str`   | sim         | UUID da sessão retornado por `log_workout`                          |
| `exercise_name`    | `str`   | sim         | Nome do exercício. Ex: "Supino Reto". Busca no catálogo `exercises` |
| `sets`             | `list`  | sim         | Lista de séries. Cada item: `{reps, weight_kg, rpe, notes}`         |
| `duration_seconds` | `int`   | não         | Para cardio ou isometria (prancha, etc.)                            |
| `distance_meters`  | `float` | não         | Para corrida, ciclismo, remo                                        |

**Retorno**:

```json
{
  "exercise": "Supino Reto",
  "sets_logged": 4,
  "total_volume_kg": 1200,
  "sets": [
    { "set_number": 1, "reps": 10, "weight_kg": 80, "rpe": 7 },
    { "set_number": 2, "reps": 10, "weight_kg": 80, "rpe": 8 },
    { "set_number": 3, "reps": 8, "weight_kg": 80, "rpe": 9 },
    { "set_number": 4, "reps": 6, "weight_kg": 80, "rpe": 10 }
  ]
}
```

**Exemplo de uso**:

> Usuário: "Fiz 4 séries de supino: 80kg, 10-10-8-6 reps, RPE foi subindo até 10 na última."
> → `add_exercise_set(workout_id="...", exercise_name="Supino Reto", sets=[...])`

---

### 3. `get_workout_history`

**Descrição para o LLM**: Retorna o histórico de treinos do usuário com filtros opcionais. Use para análise de progresso, para sugerir treinos baseados em frequência recente, ou para detectar grupos musculares negligenciados.

**Parâmetros**:

| Parâmetro       | Tipo  | Obrigatório | Descrição                                                 |
| --------------- | ----- | ----------- | --------------------------------------------------------- |
| `days`          | `int` | não         | Janela de dias retroativos (padrão: 30)                   |
| `workout_type`  | `str` | não         | Filtrar por tipo: `strength`, `cardio`, `flexibility`     |
| `exercise_name` | `str` | não         | Filtrar pelo nome de um exercício específico              |
| `muscle_group`  | `str` | não         | Filtrar por grupo muscular: `chest`, `back`, `legs`, etc. |

**Retorno**:

```json
{
  "total_workouts": 12,
  "period_days": 30,
  "workouts": [
    {
      "id": "uuid",
      "title": "Push A",
      "date": "2026-02-20",
      "duration_minutes": 65,
      "exercises": ["Supino Reto", "Supino Inclinado", "Tríceps Pulley"],
      "total_volume_kg": 5400
    }
  ],
  "volume_by_muscle_group": {
    "chest": { "sets": 16, "volume_kg": 3200 },
    "arms": { "sets": 12, "volume_kg": 840 }
  }
}
```

**Exemplo de uso**:

> Usuário: "Quanto volume de costas fiz essa semana?" → `get_workout_history(days=7, muscle_group="back")`

---

### 4. `log_body_measurement`

**Descrição para o LLM**: Registra medidas corporais do usuário. Todos os campos são opcionais — registre apenas o que o usuário informou. Nunca estime ou calcule valores não informados.

**Parâmetros**:

| Parâmetro        | Tipo    | Obrigatório | Descrição                                    |
| ---------------- | ------- | ----------- | -------------------------------------------- |
| `weight_kg`      | `float` | não         | Peso em kg                                   |
| `body_fat_pct`   | `float` | não         | Percentual de gordura corporal               |
| `muscle_mass_kg` | `float` | não         | Massa muscular em kg (bioimpedância)         |
| `chest_cm`       | `float` | não         | Circunferência do peitoral em cm             |
| `waist_cm`       | `float` | não         | Circunferência da cintura em cm              |
| `hip_cm`         | `float` | não         | Circunferência do quadril em cm              |
| `arm_cm`         | `float` | não         | Circunferência do braço (bíceps) em cm       |
| `thigh_cm`       | `float` | não         | Circunferência da coxa em cm                 |
| `measured_at`    | `str`   | não         | ISO 8601. Default: agora                     |
| `notes`          | `str`   | não         | Contexto: em jejum, após treino, manhã, etc. |

**Retorno**:

```json
{
  "id": "uuid",
  "weight_kg": 82.5,
  "body_fat_pct": 18.2,
  "measured_at": "2026-02-21T07:00:00Z"
}
```

**Exemplo de uso**:

> Usuário: "Hoje pesei 82,5kg e a bioimpedância deu 18,2% de gordura." → `log_body_measurement`

---

### 5. `get_body_progress`

**Descrição para o LLM**: Retorna a evolução das medidas corporais ao longo do tempo, com deltas calculados para o período. Use para responder sobre progresso de peso, gordura e composição corporal.

**Parâmetros**:

| Parâmetro | Tipo  | Obrigatório | Descrição                              |
| --------- | ----- | ----------- | -------------------------------------- |
| `days`    | `int` | não         | Janela de análise em dias (padrão: 30) |

**Retorno**:

```json
{
  "period_days": 30,
  "measurements_count": 8,
  "current": {
    "weight_kg": 82.5,
    "body_fat_pct": 18.2,
    "muscle_mass_kg": 67.4,
    "measured_at": "2026-02-21"
  },
  "start": {
    "weight_kg": 84.8,
    "body_fat_pct": 19.5,
    "muscle_mass_kg": 67.0,
    "measured_at": "2026-01-22"
  },
  "delta": {
    "weight_kg": -2.3,
    "body_fat_pct": -1.3,
    "muscle_mass_kg": +0.4
  },
  "weekly_rate": {
    "weight_kg_per_week": -0.57
  }
}
```

**Exemplo de uso**:

> Usuário: "Quanto peso perdi esse mês?" → `get_body_progress(days=30)`

---

### 6. `log_meal`

**Descrição para o LLM**: Registra uma refeição do usuário. Campos de macronutrientes são opcionais — o usuário pode registrar apenas a descrição do que comeu. Nunca estime calorias ou macros sem o usuário informar explicitamente.

**Parâmetros**:

| Parâmetro     | Tipo    | Obrigatório | Descrição                                                              |
| ------------- | ------- | ----------- | ---------------------------------------------------------------------- |
| `meal_type`   | `str`   | sim         | `breakfast`, `lunch`, `dinner`, `snack`, `pre_workout`, `post_workout` |
| `description` | `str`   | não         | Descrição do que foi consumido                                         |
| `calories`    | `int`   | não         | Total calórico em kcal                                                 |
| `protein_g`   | `float` | não         | Proteína em gramas                                                     |
| `carbs_g`     | `float` | não         | Carboidratos em gramas                                                 |
| `fat_g`       | `float` | não         | Gordura em gramas                                                      |
| `logged_at`   | `str`   | não         | ISO 8601. Default: agora                                               |

**Retorno**:

```json
{
  "id": "uuid",
  "meal_type": "lunch",
  "description": "Arroz, feijão, frango grelhado e salada",
  "calories": 650,
  "protein_g": 48,
  "logged_at": "2026-02-21T13:00:00Z"
}
```

**Exemplo de uso**:

> Usuário: "Almoço: arroz, feijão, frango grelhado, umas 650kcal e 48g de proteína." → `log_meal`

---

### 7. `get_nutrition_summary`

**Descrição para o LLM**: Retorna o resumo de ingestão de macronutrientes e calorias para um período. Compara com o plano de dieta ativo se houver. Use para responder sobre aderência ao plano e balanço calórico.

**Parâmetros**:

| Parâmetro | Tipo  | Obrigatório | Descrição                             |
| --------- | ----- | ----------- | ------------------------------------- |
| `days`    | `int` | não         | Janela de análise em dias (padrão: 7) |

**Retorno**:

```json
{
  "period_days": 7,
  "daily_averages": {
    "calories": 2150,
    "protein_g": 165,
    "carbs_g": 220,
    "fat_g": 72
  },
  "plan_targets": {
    "calories": 2200,
    "protein_g": 180,
    "carbs_g": 220,
    "fat_g": 73
  },
  "adherence": {
    "calories_pct": 97,
    "protein_pct": 91
  },
  "days_logged": 6,
  "days_missing": 1
}
```

**Exemplo de uso**:

> Usuário: "Como está minha dieta essa semana?" → `get_nutrition_summary(days=7)`

---

### 8. `create_diet_plan`

**Descrição para o LLM**: Cria um plano de dieta com metas de macronutrientes. Use somente após coletar o objetivo do usuário, peso atual, nível de atividade e restrições alimentares. Use `interrupt()` antes de criar para confirmar os targets calculados.

**Parâmetros**:

| Parâmetro          | Tipo  | Obrigatório | Descrição                                       |
| ------------------ | ----- | ----------- | ----------------------------------------------- |
| `name`             | `str` | sim         | Nome do plano. Ex: "Cutting Fevereiro 2026"     |
| `goal`             | `str` | sim         | `cut`, `bulk`, `maintain` ou `recomp`           |
| `target_calories`  | `int` | sim         | Meta calórica diária em kcal                    |
| `target_protein_g` | `int` | sim         | Meta de proteína diária em gramas               |
| `target_carbs_g`   | `int` | sim         | Meta de carboidratos diária em gramas           |
| `target_fat_g`     | `int` | sim         | Meta de gordura diária em gramas                |
| `notes`            | `str` | não         | Restrições, preferências e observações do plano |

**Retorno**:

```json
{
  "id": "uuid",
  "name": "Cutting Fevereiro 2026",
  "goal": "cut",
  "target_calories": 2200,
  "target_protein_g": 180,
  "target_carbs_g": 220,
  "target_fat_g": 73,
  "is_active": true
}
```

**Exemplo de uso**:

> Usuário confirma os macros calculados → `create_diet_plan`

---

### 9. `suggest_workout`

**Descrição para o LLM**: Sugere um treino baseado no histórico recente do usuário, priorizando grupos musculares que estão em atraso ou com menor volume na semana. Leva em conta o tempo disponível e o objetivo do usuário.

**Parâmetros**:

| Parâmetro          | Tipo  | Obrigatório | Descrição                                                                |
| ------------------ | ----- | ----------- | ------------------------------------------------------------------------ |
| `focus`            | `str` | não         | Grupo muscular foco. Ex: `chest`, `back`, `legs`. Default: agente decide |
| `duration_minutes` | `int` | não         | Tempo disponível em minutos (padrão: 60)                                 |
| `equipment`        | `str` | não         | `gym`, `home`, `bodyweight`. Default: `gym`                              |

**Retorno**:

```json
{
  "suggested_title": "Pull B — Costas e Bíceps",
  "rationale": "Você não treinou costas há 5 dias e o volume semanal está 40% abaixo da semana passada.",
  "exercises": [
    {
      "name": "Puxada Frente",
      "suggested_sets": 4,
      "suggested_reps": "8-10",
      "last_weight_kg": 70
    },
    {
      "name": "Remada Curvada",
      "suggested_sets": 4,
      "suggested_reps": "8-10",
      "last_weight_kg": 80
    },
    {
      "name": "Rosca Direta",
      "suggested_sets": 3,
      "suggested_reps": "10-12",
      "last_weight_kg": 30
    }
  ],
  "estimated_duration_minutes": 55
}
```

**Exemplo de uso**:

> Usuário: "Que treino faço hoje?" → `suggest_workout(duration_minutes=60)`

---

### 10. `get_health_dashboard`

**Descrição para o LLM**: Retorna um panorama completo da saúde e fitness do usuário: treinos recentes, volume por grupo muscular, progresso corporal e aderência à dieta. Use para revisões semanais e quando o usuário pedir uma visão geral.

**Parâmetros**:

| Parâmetro | Tipo  | Obrigatório | Descrição                             |
| --------- | ----- | ----------- | ------------------------------------- |
| `days`    | `int` | não         | Janela de análise em dias (padrão: 7) |

**Retorno**:

```json
{
  "period_days": 7,
  "workouts": {
    "count": 4,
    "total_volume_kg": 18500,
    "volume_by_muscle": {
      "chest": 16,
      "back": 12,
      "legs": 20,
      "shoulders": 9,
      "arms": 12,
      "core": 6
    },
    "overtraining_alerts": [
      "chest: 16 séries — acima do limite recomendado de 14/semana"
    ]
  },
  "body": {
    "latest_weight_kg": 82.5,
    "weight_delta_kg": -0.4,
    "days_since_last_measurement": 2
  },
  "nutrition": {
    "avg_calories": 2150,
    "avg_protein_g": 165,
    "diet_adherence_pct": 97,
    "days_logged": 6
  }
}
```

**Exemplo de uso**:

> Usuário: "Como foi minha semana de treino e dieta?" → `get_health_dashboard(days=7)`

---

## Comportamentos Esperados

### Cenário 1 — "Quero um treino de peito"

> **Usuário**: "Me monta um treino de peito para hoje."

**Comportamento esperado**:

1. Chama `get_workout_history(days=7, muscle_group="chest")` para verificar volume recente
2. Se o volume de peito já está alto (> 14 séries na semana), alerta o usuário antes de sugerir
3. Chama `suggest_workout(focus="chest")` para gerar o treino com cargas baseadas no histórico
4. Apresenta o treino com exercícios, séries, repetições sugeridas e última carga usada
5. Pergunta se quer registrar o treino agora ou depois de executar

**O que deve aparecer na sugestão**: exercícios com progressão de carga em relação ao último treino de peito, não um template genérico.

O agente **não** deve: sugerir um treino de peito genérico sem checar o histórico; ignorar alerta de overtraining.

---

### Cenário 2 — "Quanto peso perdi esse mês?"

> **Usuário**: "Quanto peso perdi esse mês?"

**Comportamento esperado**:

1. Chama `get_body_progress(days=30)` para calcular o delta
2. Apresenta o resultado com contexto: peso inicial, peso atual, delta total e taxa semanal
3. Avalia se a taxa está dentro do recomendado para o objetivo (cutting: 0,5–1% do peso corporal/semana)
4. Se a taxa estiver muito acima (> 1 kg/semana), alerta sobre risco de perda de massa muscular
5. Se a taxa estiver abaixo do esperado, pergunta sobre a aderência à dieta

O agente **não** deve: responder sem chamar a tool; dar um número sem contextualizar se é bom ou ruim para o objetivo.

---

### Cenário 3 — "Me monta uma dieta de cutting"

> **Usuário**: "Preciso de uma dieta de cutting."

**Comportamento esperado**:

1. Coleta informações necessárias antes de calcular os macros:
   - Peso atual (ou usa a última medida registrada)
   - Nível de atividade: sedentário / levemente ativo / moderadamente ativo / muito ativo
   - Restrições alimentares (intolerâncias, preferências)
   - Objetivo de prazo (quantos kg perder em quanto tempo?)
2. Calcula TDEE baseado no peso e nível de atividade, aplica déficit de 400–500 kcal
3. Distribui macros: proteína ≥ 2g/kg de peso corporal para preservar massa muscular durante cutting
4. Usa `interrupt()` para confirmar os targets calculados com o usuário antes de criar
5. Chama `create_diet_plan` após confirmação
6. Explica brevemente a lógica por trás dos números

O agente **não** deve: criar o plano sem confirmar os macros com o usuário; usar déficit acima de 700 kcal sem alertar sobre riscos; ignorar o histórico de treinos ao calcular o TDEE.

---

### Cenário 4 — Registrando um treino completo

> **Usuário**: "Acabei de treinar. Fiz supino 80kg 4x10, crucifixo 24kg 3x12 e tríceps pulley 40kg 4x12."

**Comportamento esperado**:

1. Chama `log_workout(workout_type="strength", title="Peito e Tríceps")` para criar a sessão
2. Chama `add_exercise_set` para cada exercício com as séries informadas
3. Pergunta sobre RPE se o usuário não mencionou: "Qual foi o esforço geral? De 1 a 10."
4. Após registrar tudo, mostra um resumo: total de séries, volume total e exercícios registrados
5. Verifica volume acumulado de peito na semana e alerta se estiver alto

O agente **não** deve: perguntar RPE para cada série individualmente (pergunta um RPE geral do treino se o usuário não detalhou); criar séries com dados que o usuário não informou.

---

### Cenário 5 — Alerta de overtraining

> **Contexto**: usuário registrou 18 séries de peito em 7 dias (limite recomendado: 10–14).

**Comportamento esperado** (quando o usuário pede um novo treino de peito):

1. Chama `get_workout_history(days=7, muscle_group="chest")`
2. Identifica volume acima do recomendado
3. Apresenta o alerta com contexto: "Você treinou peito 18 séries esta semana — acima do intervalo recomendado de 10–14 séries para hipertrofia com recuperação adequada."
4. Sugere alternativas: treinar outro grupo, fazer cardio, ou confirmar que quer continuar mesmo assim
5. Se o usuário confirmar que quer treinar mesmo assim, registra sem mais julgamentos

O agente **não** deve: ignorar o volume alto; bloquear o treino — alerta e deixa o usuário decidir.

---

### Regras de RPE

O agente deve perguntar sobre RPE (Rate of Perceived Exertion, escala 1–10) quando:

- O usuário registra um treino de força e não mencionou RPE
- O usuário relata que o treino foi incomum (muito fácil ou muito difícil)

O agente **não** deve:

- Perguntar RPE para cada série individualmente se o usuário registrou o treino em bloco
- Perguntar RPE para treinos de cardio leve, flexibilidade ou warmup

### Quando usar `interrupt()`

O agente deve usar `interrupt()` antes de:

- Criar um plano de dieta (confirma macros calculados)
- Registrar uma sessão de treino se o usuário está em possível overtraining e quer continuar mesmo assim
- Desativar um plano de dieta existente para criar um novo

O agente **não** deve usar `interrupt()` para:

- Operações de leitura (`get_workout_history`, `get_body_progress`, `get_health_dashboard`)
- Registro de refeições — baixo impacto, reversível
- `add_exercise_set` — o usuário está explicitamente fornecendo os dados

---

## Tabelas de Domínio

| Tabela              | Operações principais                               |
| ------------------- | -------------------------------------------------- |
| `exercises`         | SELECT (catálogo de referência para exercise_name) |
| `workouts`          | INSERT, SELECT                                     |
| `workout_sets`      | INSERT, SELECT (volume, progressão de carga)       |
| `body_measurements` | INSERT, SELECT (delta, taxa semanal)               |
| `nutrition_logs`    | INSERT, SELECT (totais diários, média semanal)     |
| `diet_plans`        | INSERT, SELECT, UPDATE (is_active)                 |

Referência completa: `migrations/003_health_fitness_tables.sql`

---

## Métricas de Sucesso

### Comportamento do agente

| Métrica                                                  | Meta  |
| -------------------------------------------------------- | ----- |
| Treinos registrados com RPE preenchido                   | > 80% |
| Alertas de overtraining emitidos quando volume > limite  | 100%  |
| Planos de dieta criados com `interrupt()` de confirmação | 100%  |
| Sugestões de treino que usam histórico de cargas         | 100%  |

### Qualidade dos dados

| Métrica                                                         | Meta  |
| --------------------------------------------------------------- | ----- |
| Sessões de treino com pelo menos um `workout_set` registrado    | 100%  |
| Refeições registradas com pelo menos descrição ou calorias      | 100%  |
| Medidas corporais com frequência ≥ 1 por semana durante cutting | > 80% |

### Engajamento longitudinal

| Métrica                                           | Meta                   |
| ------------------------------------------------- | ---------------------- |
| Treinos registrados por semana (meta do usuário)  | ≥ 3                    |
| Dias de dieta registrados por semana              | ≥ 5                    |
| Medições de peso por mês                          | ≥ 4                    |
| Tempo médio entre treinos do mesmo grupo muscular | ≥ 48 horas             |
| Taxa de perda de peso durante cutting             | 0,5–1% corporal/semana |
