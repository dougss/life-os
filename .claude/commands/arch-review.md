# /arch-review — Architecture Review

Delegate to the `architect` agent (from everything-claude-code) with Life OS context.

## Instructions

1. Read CLAUDE.md for full project context
2. Read all ADRs in docs/adr/
3. Review the target code/config against the architectural decisions
4. Check for violations of the anti-patterns listed in CLAUDE.md
5. Validate consistency between:
   - Agent YAML configs ↔ Agent specs ↔ System prompts ↔ Tool implementations
   - langgraph.json entry points ↔ actual graph modules
   - Docker compose ↔ .env.example ↔ code references

## Checklist

### LangGraph Patterns
- [ ] Using create_react_agent (NOT langgraph-supervisor package)?
- [ ] Agents wrapped as @tool of supervisor (agents-as-tools pattern)?
- [ ] init_chat_model used everywhere (NO direct ChatAnthropic/ChatOpenAI imports)?
- [ ] PostgresSaver for checkpoints (NOT MemorySaver in production)?
- [ ] interrupt() NOT wrapped in try/except?

### Project Structure
- [ ] New agent follows registry pattern? (dir + YAML + prompt, no code changes to existing)
- [ ] System prompts in prompts/*.md (NOT hardcoded in Python)?
- [ ] Config in configs/agents/*.yaml (NOT hardcoded)?

### Consistency
- [ ] Tools in YAML match tools in specs match tools in code?
- [ ] Table names in migrations match references in tools?
- [ ] API endpoints in OpenAPI match FastAPI routes?

## Output Format

Same as database-reviewer: 🔴 BLOCKER / 🟡 WARNING / 🟢 NICE-TO-HAVE with specific fixes.

## Usage

```
/arch-review                          # Review full architecture
/arch-review src/supervisor/          # Review supervisor specifically
/arch-review src/agents/life_purpose/ # Review one agent
```
