---
name: easy-imagegen-in-codex
description: Configure and use an OpenAI-compatible third-party image-generation API in Codex. Use when a Codex user has OPENAI_BASE_URL and OPENAI_API_KEY, needs to discover image models, verify /images/generations with a real smoke test, install a reusable image workflow, or disable the host image_generation feature and bundled imagegen Skill only after the third-party path succeeds.
---

# Easy ImageGen in Codex

Use `scripts/easy_imagegen.py` for every API check and image request. Do not use the host-managed `image_generation` tool.

## Beginner workflow

When the user asks for setup help and does not request manual control, run the interactive wizard:

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py" onboard
```

Explain that pressing Enter at either confirmation is safe: it skips the paid verification request and leaves host settings unchanged. Inspect a successful verification image with `view_image` after the wizard returns.

## Required sequence

1. Check whether `OPENAI_BASE_URL` and `OPENAI_API_KEY` are visible:

   ```bash
   python3 "${CODEX_HOME:-$HOME/.codex}/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py" doctor
   ```

2. If either variable is missing, guide the user through setting it locally. Never ask the user to paste an API key into chat. On macOS, prefer the script's `macos-env` command because it uses hidden key input.
3. Query the provider for image-model candidates:

   ```bash
   python3 "${CODEX_HOME:-$HOME/.codex}/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py" models
   ```

   Treat name-based candidates as hints, not proof. If no candidate is found, ask the user for the provider's exact image model name.
4. Explain that the next command sends a real request and may consume provider credits. Then verify the selected model:

   ```bash
   python3 "${CODEX_HOME:-$HOME/.codex}/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py" verify \
     --model '<model>' \
     --out '<verification-image.png>'
   ```

5. Inspect the verification image with `view_image`. Continue only when it is valid.
6. The third-party path is now ready. Do not change the host image tools by default.
7. If the user explicitly wants Codex to stop exposing or selecting the host image tools, offer this optional command:

   ```bash
   python3 "${CODEX_HOME:-$HOME/.codex}/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py" disable-host-imagegen
   ```

   This requires a successful verification record for the current base URL, disables the host `image_generation` feature, disables the bundled system `imagegen` Skill, and backs up an existing Codex config before changing it.
8. Tell the user to restart Codex only when the optional host configuration was changed.

Never run `disable-host-imagegen` without explicit user approval. Do not run it before `verify` succeeds.

## Normal image generation

After verification, generate images with:

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py" generate \
  --prompt '<production prompt>' \
  --out '<output.png>'
```

The verified model is reused automatically. An explicit `--model` overrides it.

Inspect every result with `view_image`, then report the output path, model, size, and final prompt. Never silently fall back to the host image tool.

## Security rules

- Read routing and credentials only from environment variables.
- Never print, persist, or place `OPENAI_API_KEY` in shell history.
- Send generation requests to `${OPENAI_BASE_URL%/}/images/generations`.
- Preserve provider error bodies but never expose authorization headers.
- Do not claim success unless the output is recognized as PNG, JPEG, or WebP.
