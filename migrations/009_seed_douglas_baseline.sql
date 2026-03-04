-- =============================================================================
-- Seed: Dados baseline do Douglas — medidas corporais + plano alimentar
-- Executar APÓS migration 008. Idempotente onde possível.
-- =============================================================================

-- =============================================================================
-- 1. Medidas corporais históricas
-- =============================================================================

-- InBody Fev/2025 (baseline confiável)
INSERT INTO body_measurements (user_id, weight_kg, body_fat_pct, muscle_mass_kg, waist_cm, notes, measured_at)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    97.5, 20.5, 44.9, 93.0,
    'InBody academia — baseline pré-TRT efetivo. Dados confiáveis.',
    '2025-02-15 08:00:00-03'
);

-- Xiaomi Ago/2025 (baseline TRT, BF impreciso)
INSERT INTO body_measurements (user_id, weight_kg, body_fat_pct, muscle_mass_kg, notes, measured_at)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    96.25, 31.1, 62.9,
    'Xiaomi bioimpedância — BF% impreciso (+7-9% erro). Usar só para tendência relativa.',
    '2025-08-12 06:00:00-03'
);

-- Xiaomi Dez/2025 (6 meses TRT)
INSERT INTO body_measurements (user_id, weight_kg, body_fat_pct, muscle_mass_kg, waist_cm, notes, measured_at)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    100.5, 33.5, 63.5, 100.0,
    'Xiaomi bioimpedância — BF% impreciso. Cintura 100cm medida com fita. 6 meses TRT.',
    '2025-12-10 06:00:00-03'
);

-- =============================================================================
-- 2. Plano alimentar ativo
-- =============================================================================

-- Desativar qualquer plano ativo anterior
UPDATE diet_plans
SET is_active = FALSE, updated_at = NOW()
WHERE user_id = '00000000-0000-0000-0000-000000000001' AND is_active = TRUE;

-- Plano atual: Recomposição Ciclo 3
INSERT INTO diet_plans (user_id, name, goal, target_calories, target_protein_g, target_carbs_g, target_fat_g, is_active, notes)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'Recomposição Ciclo 3 — MAR/2026',
    'recomp',
    3000,
    200,
    350,
    90,
    TRUE,
    'Dias treino: 3000kcal. Dias off: 2600kcal (reduz carb pra 250g). Proteína 200g constante sempre. Abordagem 80/20 — sustentabilidade sobre perfeição.'
);
