#!/usr/bin/env bash
# Everything that has to pass before a commit. Needs uv and git; no test touches the network.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "gate: $*" >&2; exit 1; }

uv sync --frozen --quiet

# No language model in the answer path.
if grep -rnEi '^\s*(import|from)\s+(openai|anthropic|litellm|transformers|langchain\w*|ollama|groq|mistralai|cohere|llama_cpp|google\.genai)\b' app.py teras servis; then
  fail "a language model client is imported in the answer path"
fi
# Files stay small: 800 lines anywhere, 300 for a service module.
while IFS= read -r file; do
  lines=$(wc -l <"$file")
  limit=800; case "$file" in ./servis/*) limit=300 ;; esac
  [ "$lines" -le "$limit" ] || fail "$file has $lines lines (limit $limit)"
done < <(find . -name '*.py' -not -path './.venv/*')

uv run --frozen --quiet ruff check --quiet . &
lint=$!
uv run --frozen --quiet pytest -n "${GATE_WORKERS:-2}" || { wait "$lint" || true; fail "tests failed"; }
wait "$lint" || fail "lint failed"
echo "gate: passed"
