# Setup on a new computer

Never print, log or commit a key. Do not copy credentials or private configuration from another computer. Honor the selected platform before trying any model. A detected program may still lack a sign-in, quota or access to the particular model.

## Check locally

Use Python 3.10 or newer and Git. Run the following from the unzipped folder with the local Python launcher (`python`, `python3` or `py -3`). Replace the example profile with the user's choice.

~~~text
python install/install.py --check --profile gemini-only
~~~

Install with the OS launcher in the top folder or use `python install/install.py --profile gemini-only` to target a single client. The destination alone does not set the project profile. Pass `--profile` again at init. The installer includes Marathon and de-ai. It keeps an existing de-ai by default. Only use `--replace-de-ai` when the user wants the packaged version. For an older or missing companion, assess the writing manually if its checks are unavailable. Restart the host if needed.

| Profile | What to check |
|---|---|
| codex-only | Codex CLI, ChatGPT sign-in (`codex login status`) or the Responses API variables below. Both reviewers need Astra. |
| claude-only | Claude Code, its own sign-in and access to the configured workers and Fable reviewers. |
| gemini-only | Antigravity CLI (`agy`), its local Google sign-in and access to Neon. Use `agy login --status`. |
| codex | Both Codex and Claude Code. Gemini workers are optional. |

If the user has only one supported client, select its explicit `-only` profile before initializing the project. If the user chose a platform, check only that platform and the tools needed by the project. Ask the user to complete sign-ins in the appropriate client when required. Keep any authorization for paid use or changes to a machine separate from detection.

## Optional Codex API

The API replaces the ChatGPT sign-in for Codex workers. It still needs the Codex CLI and an endpoint supporting the requested models through the Responses API. Provide both in the local environment before launching the host.

- `MARATHON_API_BASE_URL` is a base URL such as `https://api.openai.com/v1`, without credentials, query or fragment.
- `MARATHON_API_KEY` is the corresponding key. The user enters it privately on this computer.

With both set the default Codex route is API then subscription. Check `marathon.py backends` for the order. If no API is configured, use the local subscription. The tool includes model defaults. A separate roles file is optional. For a custom ID, see `marathon.py config --models --name astra` and use a local `models/roles.json` in the Claude or Codex home with a structure like `{"roles":{"astra":{"model":"<id>"}}}`.

## Before the first run

From the installed Marathon scripts folder, use `python marathon.py preflight --type site --profile gemini-only` with the appropriate type and profile. Site or game work may call for Node, a browser, Playwright or Pillow. A local delivery needs no hosting account. Confirm whether a project-specific tool is actually needed before installing it.

After authorization, check the selected worker and review models with short independent requests. Distinguish a blocked check from a failed launch. Report what worked, what remains unchecked and which missing items prevent this project from proceeding. Never claim the installer established model access.
