# BOOTH-backed MCP server written by a local model

A test run, not production use. An AI assistant wrote the agent script;
`qwen2.5-coder:7b` (Ollama) wrote `server.py`.

- BOOTH 0.6.4: `check()` with `parse_fn`, `suffix`, `validator`
- The server uses `check_with_evidence()` with a number-only comparator
- `confidence` is a fixed placeholder, so only the tests gate the code
- Two earlier runs failed all 4 attempts each; the prompt was changed after each
- This run: status ACCEPTED, 1 attempt(s)

1. passed
