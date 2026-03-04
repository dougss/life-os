-- =============================================================================
-- Seed: Exercícios específicos do Douglas (PPL)
-- Executar APÓS migration 003. Idempotente via ON CONFLICT DO NOTHING.
-- =============================================================================

INSERT INTO exercises (name, muscle_group, equipment, is_compound) VALUES
    -- PUSH extras
    ('Supino Reto Halteres',        'chest',     'dumbbell',   TRUE),
    ('Supino Inclinado Halteres',   'chest',     'dumbbell',   TRUE),
    ('Supino Inclinado Máquina',    'chest',     'machine',    TRUE),
    ('Crucifixo Inclinado',         'chest',     'dumbbell',   FALSE),
    ('Desenvolvimento Halteres',    'shoulders', 'dumbbell',   TRUE),
    ('Tríceps Testa Barra W',      'arms',      'barbell',    FALSE),
    ('Tríceps Testa Cross',        'arms',      'cable',      FALSE),
    ('Tríceps Corda',              'arms',      'cable',      FALSE),
    -- PULL extras
    ('Graviton',                    'back',      'machine',    TRUE),
    ('Remada Curvada Máquina',     'back',      'machine',    TRUE),
    ('Remada Cavalinho',           'back',      'machine',    TRUE),
    ('Pulldown Triângulo',         'back',      'cable',      FALSE),
    ('Face Pull',                  'shoulders', 'cable',      FALSE),
    ('Rosca Direta EZ',           'arms',      'barbell',    FALSE),
    ('Rosca Martelo',             'arms',      'dumbbell',   FALSE),
    ('Rosca Inversa',             'arms',      'barbell',    FALSE),
    ('Rosca Corda Cross',         'arms',      'cable',      FALSE),
    -- LEGS extras
    ('Hip Thrust',                 'legs',      'barbell',    TRUE),
    ('Leg Press 45°',             'legs',      'machine',    TRUE),
    ('Cadeira Flexora',           'legs',      'machine',    FALSE),
    ('Panturrilha Sentado',       'legs',      'machine',    FALSE),
    -- Cross Over (do arquivo antigo)
    ('Cross Over Cabos',          'chest',     'cable',      FALSE),
    ('Elevação Frontal Barra W',  'shoulders', 'barbell',    FALSE)
ON CONFLICT (name) DO NOTHING;
