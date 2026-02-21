-- =============================================================================
-- Migration 004 — Finance Tables
-- =============================================================================
-- Tabelas do agente Finance: contas financeiras, categorias de orçamento,
-- transações, carteira de investimentos, metas financeiras e snapshots de
-- patrimônio líquido.
-- Depende de: 001_core_tables.sql (users)
-- =============================================================================

-- =============================================================================
-- financial_accounts
-- =============================================================================
-- Contas financeiras do usuário em qualquer instituição. current_balance é
-- desnormalizado e atualizado pela aplicação a cada transação — permite
-- consulta instantânea sem SUM de todas as transações.
-- =============================================================================
CREATE TABLE IF NOT EXISTS financial_accounts (
    id              UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID           NOT NULL,
    name            VARCHAR(128)   NOT NULL,
    account_type    VARCHAR(32)    NOT NULL,
    institution     VARCHAR(128),
    currency        VARCHAR(3)     NOT NULL DEFAULT 'BRL',
    current_balance DECIMAL(15, 2) NOT NULL DEFAULT 0,
    is_active       BOOLEAN        NOT NULL DEFAULT TRUE,
    notes           TEXT,
    created_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT financial_accounts_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT financial_accounts_account_type_check
        CHECK (account_type IN ('checking', 'savings', 'investment', 'credit_card', 'crypto', 'other')),
    CONSTRAINT financial_accounts_currency_check
        CHECK (char_length(currency) = 3)
);

CREATE INDEX IF NOT EXISTS idx_financial_accounts_user_id ON financial_accounts (user_id, is_active);

CREATE OR REPLACE TRIGGER trg_financial_accounts_updated_at
    BEFORE UPDATE ON financial_accounts
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  financial_accounts                 IS 'Contas financeiras do usuário (corrente, poupança, investimento, cartão, cripto).';
COMMENT ON COLUMN financial_accounts.account_type    IS 'Tipo: checking (corrente), savings (poupança), investment, credit_card, crypto, other.';
COMMENT ON COLUMN financial_accounts.currency        IS 'Código ISO 4217 de 3 letras: BRL, USD, EUR, BTC, ETH.';
COMMENT ON COLUMN financial_accounts.current_balance IS 'Saldo desnormalizado — atualizado a cada transação para evitar SUM full-scan.';
COMMENT ON COLUMN financial_accounts.is_active       IS 'FALSE arquiva a conta sem deletar o histórico de transações.';

-- =============================================================================
-- budget_categories
-- =============================================================================
-- Categorias de orçamento com hierarquia (parent_id). Permite estruturar
-- categorias em grupos: Moradia → Aluguel, Condomínio, Contas.
-- monthly_limit NULL = categoria sem limite definido (apenas para rastreio).
-- =============================================================================
CREATE TABLE IF NOT EXISTS budget_categories (
    id             UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        UUID           NOT NULL,
    parent_id      UUID,
    name           VARCHAR(128)   NOT NULL,
    monthly_limit  DECIMAL(12, 2),
    category_type  VARCHAR(16)    NOT NULL,
    is_active      BOOLEAN        NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT budget_categories_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT budget_categories_parent_id_fkey
        FOREIGN KEY (parent_id) REFERENCES budget_categories (id),
    CONSTRAINT budget_categories_user_name_key
        UNIQUE NULLS NOT DISTINCT (user_id, parent_id, name),
    CONSTRAINT budget_categories_category_type_check
        CHECK (category_type IN ('income', 'expense', 'investment')),
    CONSTRAINT budget_categories_monthly_limit_check
        CHECK (monthly_limit IS NULL OR monthly_limit >= 0)
);

CREATE INDEX IF NOT EXISTS idx_budget_categories_user_id   ON budget_categories (user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_budget_categories_parent_id ON budget_categories (parent_id) WHERE parent_id IS NOT NULL;

CREATE OR REPLACE TRIGGER trg_budget_categories_updated_at
    BEFORE UPDATE ON budget_categories
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  budget_categories                IS 'Categorias de orçamento com hierarquia via parent_id.';
COMMENT ON COLUMN budget_categories.parent_id      IS 'NULL = categoria raiz. Preenchido = subcategoria (ex: Moradia → Aluguel).';
COMMENT ON COLUMN budget_categories.monthly_limit  IS 'Limite mensal em reais. NULL = sem limite (apenas rastreio de gasto).';
COMMENT ON COLUMN budget_categories.category_type  IS 'income: receita; expense: despesa; investment: aporte em investimento.';

-- =============================================================================
-- transactions
-- =============================================================================
-- Movimentações financeiras do usuário. amount é sempre positivo — o sinal
-- é determinado por transaction_type (expense reduz saldo, income aumenta).
-- is_recurring + recurrence_rule suportam despesas fixas (aluguel, assinaturas).
--
-- ON DELETE RESTRICT em account_id: impede deleção de contas com histórico de
-- transações. Contas encerradas devem ser soft-deleted (is_active = FALSE) para
-- preservar o histórico financeiro (essencial para relatórios e imposto de renda).
-- =============================================================================
CREATE TABLE IF NOT EXISTS transactions (
    id               UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID           NOT NULL,
    account_id       UUID           NOT NULL,
    category_id      UUID,
    amount           DECIMAL(12, 2) NOT NULL,
    transaction_type VARCHAR(16)    NOT NULL,
    description      VARCHAR(256),
    date             DATE           NOT NULL,
    is_recurring     BOOLEAN        NOT NULL DEFAULT FALSE,
    recurrence_rule  VARCHAR(256),
    metadata         JSONB          NOT NULL DEFAULT '{}',
    created_at       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT transactions_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT transactions_account_id_fkey
        FOREIGN KEY (account_id) REFERENCES financial_accounts (id) ON DELETE RESTRICT,
    CONSTRAINT transactions_category_id_fkey
        FOREIGN KEY (category_id) REFERENCES budget_categories (id),
    CONSTRAINT transactions_transaction_type_check
        CHECK (transaction_type IN ('income', 'expense', 'transfer', 'investment')),
    CONSTRAINT transactions_amount_check
        CHECK (amount > 0),
    CONSTRAINT transactions_recurrence_check
        CHECK (
            (is_recurring = FALSE AND recurrence_rule IS NULL) OR
            (is_recurring = TRUE  AND recurrence_rule IS NOT NULL)
        )
);

CREATE INDEX IF NOT EXISTS idx_transactions_user_date   ON transactions (user_id, date DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_account_id  ON transactions (account_id, date DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_category_id ON transactions (category_id) WHERE category_id IS NOT NULL;

COMMENT ON TABLE  transactions                   IS 'Movimentações financeiras. amount sempre positivo — sinal implícito no transaction_type.';
COMMENT ON COLUMN transactions.amount            IS 'Valor absoluto da transação em reais. Sempre > 0.';
COMMENT ON COLUMN transactions.transaction_type  IS 'income: receita; expense: despesa; transfer: transferência entre contas; investment: aporte.';
COMMENT ON COLUMN transactions.is_recurring      IS 'TRUE para transações fixas (aluguel, assinatura). Requer recurrence_rule preenchido.';
COMMENT ON COLUMN transactions.recurrence_rule   IS 'Regra de recorrência em formato RRULE (RFC 5545): ex: FREQ=MONTHLY;BYMONTHDAY=5.';
COMMENT ON COLUMN transactions.metadata          IS 'Dados extras: transfer_to_account_id, installment_number, installment_total, external_id.';

-- =============================================================================
-- investment_holdings
-- =============================================================================
-- Posições de investimento do usuário por ativo. quantity usa DECIMAL(18,8)
-- para suportar frações de cripto (Bitcoin, ETH). current_price é atualizado
-- periodicamente pela aplicação para calcular rentabilidade e patrimônio.
-- =============================================================================
CREATE TABLE IF NOT EXISTS investment_holdings (
    id              UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID            NOT NULL,
    account_id      UUID            NOT NULL,
    asset_type      VARCHAR(32)     NOT NULL,
    ticker          VARCHAR(20),
    name            VARCHAR(128)    NOT NULL,
    quantity        DECIMAL(18, 8)  NOT NULL DEFAULT 0,
    average_cost    DECIMAL(15, 2)  NOT NULL DEFAULT 0,
    current_price   DECIMAL(15, 2),
    currency        VARCHAR(3)      NOT NULL DEFAULT 'BRL',
    notes           TEXT,
    last_updated_at TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    CONSTRAINT investment_holdings_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT investment_holdings_account_id_fkey
        FOREIGN KEY (account_id) REFERENCES financial_accounts (id),
    CONSTRAINT investment_holdings_asset_type_check
        CHECK (asset_type IN ('stock', 'etf', 'fii', 'crypto', 'fixed_income', 'other')),
    CONSTRAINT investment_holdings_currency_check
        CHECK (char_length(currency) = 3),
    CONSTRAINT investment_holdings_quantity_check
        CHECK (quantity >= 0),
    CONSTRAINT investment_holdings_average_cost_check
        CHECK (average_cost >= 0)
);

CREATE INDEX IF NOT EXISTS idx_investment_holdings_user_id    ON investment_holdings (user_id);
CREATE INDEX IF NOT EXISTS idx_investment_holdings_account_id ON investment_holdings (account_id);
CREATE INDEX IF NOT EXISTS idx_investment_holdings_ticker     ON investment_holdings (ticker) WHERE ticker IS NOT NULL;

CREATE OR REPLACE TRIGGER trg_investment_holdings_updated_at
    BEFORE UPDATE ON investment_holdings
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  investment_holdings                 IS 'Posições de investimento do usuário por ativo.';
COMMENT ON COLUMN investment_holdings.asset_type      IS 'Classe: stock (ação), etf, fii (fundo imobiliário), crypto, fixed_income (renda fixa), other.';
COMMENT ON COLUMN investment_holdings.ticker          IS 'Código do ativo: PETR4, IVVB11, BTC, MXRF11. NULL para renda fixa sem ticker.';
COMMENT ON COLUMN investment_holdings.quantity        IS 'Quantidade de cotas/unidades. DECIMAL(18,8) suporta frações de cripto.';
COMMENT ON COLUMN investment_holdings.average_cost    IS 'Preço médio de compra em moeda local. Base para cálculo de rentabilidade.';
COMMENT ON COLUMN investment_holdings.current_price   IS 'Preço atual — atualizado periodicamente pela aplicação via API de cotações.';
COMMENT ON COLUMN investment_holdings.last_updated_at IS 'Momento da última atualização de current_price via cotação externa.';

-- =============================================================================
-- financial_goals
-- =============================================================================
-- Metas financeiras específicas com valor-alvo e data. Exemplos: reserva de
-- emergência, entrada de imóvel, aposentadoria. current_amount é atualizado
-- pelo agente com base no saldo das contas vinculadas ou manualmente.
-- =============================================================================
CREATE TABLE IF NOT EXISTS financial_goals (
    id              UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID           NOT NULL,
    title           VARCHAR(256)   NOT NULL,
    target_amount   DECIMAL(15, 2) NOT NULL,
    current_amount  DECIMAL(15, 2) NOT NULL DEFAULT 0,
    target_date     DATE,
    priority        INTEGER        NOT NULL DEFAULT 1,
    status          VARCHAR(16)    NOT NULL DEFAULT 'active',
    strategy        TEXT,
    created_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT financial_goals_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT financial_goals_status_check
        CHECK (status IN ('active', 'completed', 'paused', 'cancelled')),
    CONSTRAINT financial_goals_priority_check
        CHECK (priority BETWEEN 1 AND 5),
    CONSTRAINT financial_goals_target_amount_check
        CHECK (target_amount > 0),
    CONSTRAINT financial_goals_current_amount_check
        CHECK (current_amount >= 0)
);

CREATE INDEX IF NOT EXISTS idx_financial_goals_user_id ON financial_goals (user_id, status);

CREATE OR REPLACE TRIGGER trg_financial_goals_updated_at
    BEFORE UPDATE ON financial_goals
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  financial_goals                IS 'Metas financeiras com valor-alvo e prazo. Ex: reserva de emergência, entrada de imóvel.';
COMMENT ON COLUMN financial_goals.target_amount  IS 'Valor-alvo da meta em reais.';
COMMENT ON COLUMN financial_goals.current_amount IS 'Progresso atual em reais — atualizado pelo agente ou manualmente pelo usuário.';
COMMENT ON COLUMN financial_goals.priority       IS 'Prioridade de 1 (baixa) a 5 (crítica) para alocação de recursos entre metas simultâneas.';
COMMENT ON COLUMN financial_goals.strategy       IS 'Texto livre com a estratégia de execução: aportes mensais, redução de custos, etc.';

-- =============================================================================
-- net_worth_snapshots
-- =============================================================================
-- Foto do patrimônio líquido do usuário em uma data. Um snapshot por dia —
-- UNIQUE (user_id, snapshot_date) enforça isso. breakdown detalha o patrimônio
-- por categoria para análise de diversificação e evolução ao longo do tempo.
-- =============================================================================
CREATE TABLE IF NOT EXISTS net_worth_snapshots (
    id                UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID           NOT NULL,
    total_assets      DECIMAL(15, 2) NOT NULL,
    total_liabilities DECIMAL(15, 2) NOT NULL DEFAULT 0,
    net_worth         DECIMAL(15, 2) NOT NULL,
    breakdown         JSONB          NOT NULL DEFAULT '{}',
    snapshot_date     DATE           NOT NULL DEFAULT CURRENT_DATE,
    created_at        TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT net_worth_snapshots_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT net_worth_snapshots_user_date_key
        UNIQUE (user_id, snapshot_date),
    CONSTRAINT net_worth_snapshots_assets_check
        CHECK (total_assets >= 0),
    CONSTRAINT net_worth_snapshots_liabilities_check
        CHECK (total_liabilities >= 0),
    CONSTRAINT net_worth_snapshots_net_worth_check
        CHECK (net_worth = total_assets - total_liabilities)
);

CREATE INDEX IF NOT EXISTS idx_net_worth_snapshots_user_date ON net_worth_snapshots (user_id, snapshot_date DESC);

COMMENT ON TABLE  net_worth_snapshots                   IS 'Snapshots diários do patrimônio líquido. Um por dia por usuário.';
COMMENT ON COLUMN net_worth_snapshots.total_assets      IS 'Soma de todos os ativos: saldo em contas + valor de mercado dos investimentos.';
COMMENT ON COLUMN net_worth_snapshots.total_liabilities IS 'Soma dos passivos: dívidas, financiamentos, saldo devedor de cartões.';
COMMENT ON COLUMN net_worth_snapshots.net_worth         IS 'Patrimônio líquido = total_assets - total_liabilities. Enforçado por CHECK.';
COMMENT ON COLUMN net_worth_snapshots.breakdown         IS 'Detalhamento por categoria: {"checking": 5000, "investment": 80000, "crypto": 3000, "credit_card_debt": -2000}.';
COMMENT ON COLUMN net_worth_snapshots.snapshot_date     IS 'Data do snapshot. UNIQUE com user_id — apenas um snapshot por dia.';
