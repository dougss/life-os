#!/usr/bin/env bash
# Quick setup: run labels script and verify templates
# Usage: bash .github/scripts/setup-project.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "🚀 Setting up project management..."

# 1. Labels
echo ""
echo "=== Step 1: Labels ==="
bash "$SCRIPT_DIR/setup-labels.sh"

# 2. Verify templates
echo ""
echo "=== Step 2: Verify Templates ==="
for template in feature.yml bug.yml idea.yml config.yml; do
  if [[ -f "$SCRIPT_DIR/../ISSUE_TEMPLATE/$template" ]]; then
    echo "  ✅ $template"
  else
    echo "  ❌ $template MISSING"
  fi
done

# 3. Verify task-creator agent
echo ""
echo "=== Step 3: Verify Claude Code Agent ==="
if [[ -f "$(git rev-parse --show-toplevel)/.claude/agents/task-creator.md" ]]; then
  echo "  ✅ task-creator.md"
else
  echo "  ❌ task-creator.md MISSING"
fi

echo ""
echo "✅ Project management setup complete!"
echo ""
echo "Next steps:"
echo "  1. Push to GitHub: git add .github .claude && git push"
echo "  2. Create GitHub Project board: gh project create --owner @me --title '$(basename $(git rev-parse --show-toplevel))'"
echo "  3. Test: Use the task-creator agent to create a task for: [your first feature]"
