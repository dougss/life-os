#!/usr/bin/env bash
set -e

echo "[entrypoint] Aguardando PostgreSQL..."
python -c "
import asyncio, asyncpg, os, sys, time

async def wait():
    uri = os.environ['DATABASE_URI']
    for i in range(30):
        try:
            conn = await asyncpg.connect(uri)
            await conn.close()
            print(f'  ✓ PostgreSQL disponível após {i+1}s')
            return
        except Exception:
            time.sleep(1)
    print('  ✗ PostgreSQL indisponível após 30s')
    sys.exit(1)

asyncio.run(wait())
"

echo "[entrypoint] Executando migrations..."
python -c "
import asyncio, asyncpg, os
from pathlib import Path

MIGRATIONS = sorted(Path('migrations').glob('*.sql'))

async def migrate():
    conn = await asyncpg.connect(os.environ['DATABASE_URI'])
    await conn.execute('''
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version VARCHAR(16) PRIMARY KEY,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    ''')
    applied = {r['version'] for r in await conn.fetch('SELECT version FROM schema_migrations')}
    for f in MIGRATIONS:
        version = f.stem.split('_')[0]
        if version in applied:
            continue
        print(f'  Aplicando {f.name}...')
        sql = f.read_text()
        await conn.execute(sql)
        await conn.execute('INSERT INTO schema_migrations (version) VALUES (\$1)', version)
        print(f'  ✓ {f.name}')
    await conn.close()
    print('[entrypoint] Migrations completas.')

asyncio.run(migrate())
"

echo "[entrypoint] Iniciando uvicorn..."
exec "$@"
