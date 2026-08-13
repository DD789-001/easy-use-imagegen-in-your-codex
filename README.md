# Easy ImageGen in Codex

[English](README.md) | [简体中文](README.zh-CN.md)

A distributable Codex Skill for using an OpenAI-compatible third-party image
API when the host-managed image tool cannot use the provider configured through
`OPENAI_BASE_URL`.

The Skill guides Codex through a safe, ordered workflow:

1. Check environment variables without exposing the API key.
2. Query the provider's model list for likely image models.
3. Send a real image-generation smoke test.
4. Remember the model that successfully generated an image.
5. Use that verified model for future image requests.
6. Optionally disable the host image feature and bundled system Skill.

Disabling host image generation is never automatic or required.

## Quick start

### 1. Install the Skill

Ask Codex to install this repository:

```text
$skill-installer Install the Skill from https://github.com/DD789-001/easy-use-imagegen-in-your-codex
```

Restart Codex after installation.

### 2. Set your API variables

```bash
export OPENAI_BASE_URL="https://your-provider.example/v1"
read -rs OPENAI_API_KEY
export OPENAI_API_KEY
```

On macOS, users who open Codex from the Dock can instead run:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  macos-env --base-url "https://your-provider.example/v1"
```

The API key is entered with hidden input. Restart Codex afterward.

### 3. Run the beginner wizard

In Codex, enter:

```text
$easy-imagegen-in-codex Run the beginner setup wizard.
```

Or run it directly:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py onboard
```

The wizard explains each step, lists likely image models, lets the user choose
by number, and asks before sending a request that may consume credits. Pressing
Enter at a confirmation is safe: it skips the paid verification request and
does not modify Codex settings.

If variables are missing, the wizard can accept temporary values for that run.
Temporary values are useful for testing but are not available to future Codex
tasks. The wizard will not offer to disable host image tools until the variables
are already present in Codex's environment.

## Requirements

- Codex CLI or the Codex desktop app
- Python 3.9 or newer
- `curl`
- An OpenAI-compatible API that implements `POST /images/generations`

No Python packages are required.

## Install as a Codex Skill

After publishing this repository, ask Codex to install it with the bundled
Skill installer:

```text
$skill-installer Install the Skill from https://github.com/DD789-001/easy-use-imagegen-in-your-codex
```

For a local checkout, copy or link the repository to:

```text
~/.codex/skills/easy-imagegen-in-codex
```

The installed layout must contain:

```text
easy-imagegen-in-codex/
├── SKILL.md
├── agents/openai.yaml
└── scripts/easy_imagegen.py
```

Restart Codex after installation so it discovers the Skill.

## Configure environment variables

The Skill reads these variables at runtime:

```text
OPENAI_BASE_URL
OPENAI_API_KEY
OPENAI_IMAGE_MODEL    optional
```

Set them in the shell that launches Codex:

```bash
export OPENAI_BASE_URL="https://your-provider.example/v1"
read -rs OPENAI_API_KEY
export OPENAI_API_KEY
```

Do not append `/images/generations` to `OPENAI_BASE_URL`; the script adds the
endpoint path.

On macOS, GUI applications do not automatically inherit variables from an
interactive shell. The Skill includes a helper that uses hidden API-key input:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  macos-env --base-url "https://your-provider.example/v1"
```

Restart Codex after changing `launchctl` variables.

Never commit an API key or paste one into a Codex prompt.

## Run the onboarding workflow

Invoke the Skill explicitly:

```text
$easy-imagegen-in-codex Configure and verify my third-party image API.
```

The recommended beginner path is the `onboard` command described in Quick
start. The commands below are the equivalent manual workflow.

Codex will first check the environment:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py doctor
```

It will then query `GET {OPENAI_BASE_URL}/models`:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py models
```

Candidates are inferred from common model-name markers such as `image`,
`dall-e`, `flux`, `imagen`, and `seedream`. A candidate is only a hint. The
provider may omit image models from `/models`, reject that endpoint, or use an
unfamiliar name. The wizard can accept an exact model name manually in these
cases.

The definitive test is a real generation request, which may consume provider
credits:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py verify \
  --model "provider-specific-image-model" \
  --out output/imagegen-verification.png
```

After the output is validated, the script records only:

- a SHA-256 fingerprint of the base URL;
- the successful model name;
- the verification time.

The API key and raw base URL are not stored in the verification record.

## Generate images

After verification, invoke the Skill normally:

```text
$easy-imagegen-in-codex Generate a clean studio photograph of a white rabbit.
```

The underlying command is:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py generate \
  --prompt "A clean studio photograph of a white rabbit" \
  --out output/white-rabbit.png
```

Model selection precedence is:

1. `--model`
2. `OPENAI_IMAGE_MODEL`
3. the successful verification record for the current base URL
4. the first image-model candidate returned by `/models`

The script accepts Image API responses containing `b64_json`, a data URL, or a
downloadable image URL. It validates PNG, JPEG, or WebP data before writing the
output file.

## Optional: disable host image generation

This step is optional. The third-party Skill works while the host tool remains
enabled.

Only run the following command when the user explicitly wants Codex to stop
exposing or selecting the host image tools:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  disable-host-imagegen
```

The command refuses to run until the current `OPENAI_BASE_URL` has a successful
verification record. It then:

- sets `features.image_generation = false` in `~/.codex/config.toml`;
- disables `~/.codex/skills/.system/imagegen` through `skills.config`;
- creates a timestamped backup of an existing configuration before changing it.

Preview the optional change without writing the configuration:

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  disable-host-imagegen --dry-run
```

Restart Codex only after applying this optional change.

## Commands

```text
doctor                    Check environment variables and Codex state
onboard                   Run the beginner-friendly interactive wizard
models                    Query /models and list likely image models
verify                    Generate a test image and remember the working model
generate                  Generate and validate one image
disable-host-imagegen     Optionally disable host image-generation paths
macos-env                 Set launchctl variables with hidden API-key input
```

Run `python3 scripts/easy_imagegen.py <command> --help` for detailed options.

## Security model

- Credentials are read only from environment variables.
- Request payloads are passed to `curl` through standard input.
- Authorization headers are never printed by the script.
- Verification records do not contain the API key or raw base URL.
- Provider error bodies are preserved to make compatibility failures visible.
- Host configuration is never modified during normal onboarding or generation.

## Tests

The test suite uses a local mock API and consumes no provider credits:

```bash
python3 -m unittest discover -s tests -v
```

## Troubleshooting

### No image-model candidate was found

Use the exact model name from the provider and pass `--model`, or set
`OPENAI_IMAGE_MODEL`.

### HTTP 404 from `/images/generations`

Confirm that `OPENAI_BASE_URL` includes the provider's API prefix, commonly
`/v1`, but does not already include `/images/generations`.

### A provider blocks Python HTTP clients

The Skill intentionally uses the system `curl` transport because some provider
gateways block Python standard-library or SDK network fingerprints.

### The optional disable command is refused

Run `verify` successfully under the current `OPENAI_BASE_URL` first. A record
from another provider URL is not accepted.
