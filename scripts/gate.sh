#!/usr/bin/env bash
# Everything that has to pass before a commit. Needs Python and git, and fetches uv when it is missing; no test touches the network.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "gate: $*" >&2; exit 1; }

command -v uv >/dev/null || { pip install -q uv --break-system-packages 2>/dev/null || pip install -q uv; }
export PATH="$HOME/.local/bin:$PATH"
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
# One red test makes the gate red, so it stops there and names the test: a caller with a time limit would otherwise see only a dot F.
uv run --frozen --quiet pytest -x -n "${GATE_WORKERS:-4}" || { wait "$lint" || true; fail "tests failed"; }
wait "$lint" || fail "lint failed"
echo "gate: passed"
