# Choose a profile

Use `init <dir> --profile <name>` for a new run. Match the lead session and all launches to the selected platform in a single-platform profile. Use the mixed default only with both clients available. [Setup](references/setup.md) lists the checks.

| Project setting | Workers in order | Reviewers per gate |
|---|---|---|
| `profile=codex-only` | Astra medium → Astra high | astra-a and astra-b |
| `profile=claude-only` | Native Sonnet → Opus | fable-a and fable-b |
| `profile=gemini-only` | Neon via agy | neon-a and neon-b |
| `profile=codex` (mixed default) | Astra medium or Neon if available → Astra high → Sonnet | Fable and Astra |

Each pair in a single-platform profile requires two fresh, separate sessions of the same model. Report it as same-model review. A missing reviewer blocks the gate. Never call another provider, fall back across platforms or probe other accounts in these profiles.

For older projects, `profile=gemini` prefers Neon with mixed fallbacks. `profile=claude` starts with native Claude workers and adds Astra for final review. Neither legacy name isolates a provider. Classic remains available. Sol worker requests now resolve to Astra high.

Show the chain with `config <dir> --models`. To change platforms with the user's agreement, run `set <dir> profile=<name>` and use a matching lead for the next launch. Keep earlier evidence, then run fresh reviews. Codex uses its own CLI even with MARATHON_API_KEY and MARATHON_API_BASE_URL.
