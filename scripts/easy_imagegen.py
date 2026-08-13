#!/usr/bin/env python3
"""Use an OpenAI-compatible image API from Codex without the host image tool."""

from __future__ import annotations

import argparse
import base64
import hashlib
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse


IMAGE_MODEL_MARKERS = ("image", "dall-e", "dalle", "flux", "imagen", "seedream")
SKILL_NAME = "easy-imagegen-in-codex"
SYSTEM_SKILL_SUFFIX = "/skills/.system/imagegen"
VERIFICATION_PROMPT = "A simple white circle centered on a solid black background. No text."


class EasyImageGenError(RuntimeError):
    """An expected configuration or provider error."""


def env_config() -> Tuple[str, str]:
    base_url = os.environ.get("OPENAI_BASE_URL", "").strip().rstrip("/")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not base_url:
        raise EasyImageGenError("OPENAI_BASE_URL is not set")
    if not api_key:
        raise EasyImageGenError("OPENAI_API_KEY is not set")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise EasyImageGenError("OPENAI_BASE_URL must be an absolute HTTP(S) URL")
    return base_url, api_key


def endpoint(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def redact_url(value: str) -> str:
    parsed = urlparse(value)
    if not parsed.netloc:
        return value
    return parsed._replace(netloc=parsed.hostname or "<configured-host>").geturl()


def curl_config_quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def request_bytes(
    method: str,
    url: str,
    api_key: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 180,
) -> Tuple[bytes, str]:
    arguments = [
        "curl",
        "--silent",
        "--show-error",
        "--fail-with-body",
        "--location",
        "--max-time",
        str(timeout),
        "--request",
        method,
        "--header",
        "Accept: application/json",
    ]
    stdin = None
    if payload is not None:
        arguments.extend(["--header", "Content-Type: application/json", "--data-binary", "@-"])
        stdin = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    arguments.append(url)
    config_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix="easy-imagegen-curl-", delete=False
        ) as config_file:
            config_file.write(
                'header = "Authorization: Bearer '
                f'{curl_config_quote(api_key)}"\n'
            )
            config_path = config_file.name
        os.chmod(config_path, 0o600)
        result = subprocess.run(
            [arguments[0], "--config", config_path, *arguments[1:]],
            input=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout + 5,
        )
    except FileNotFoundError as exc:
        raise EasyImageGenError("curl is required but was not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise EasyImageGenError(f"request to {redact_url(url)} timed out") from exc
    finally:
        if config_path:
            Path(config_path).unlink(missing_ok=True)
    if result.returncode != 0:
        details = (result.stdout or result.stderr).decode("utf-8", errors="replace")[:4000]
        raise EasyImageGenError(
            f"request to {redact_url(url)} failed with curl exit code "
            f"{result.returncode}: {details}"
        )
    return result.stdout, ""


def request_json(
    method: str,
    url: str,
    api_key: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 180,
) -> Dict[str, Any]:
    raw, _ = request_bytes(method, url, api_key, payload, timeout)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        preview = raw[:500].decode("utf-8", errors="replace")
        raise EasyImageGenError(f"invalid JSON from {redact_url(url)}: {preview}") from exc
    if not isinstance(value, dict):
        raise EasyImageGenError("provider response must be a JSON object")
    if value.get("error"):
        raise EasyImageGenError(f"provider error: {json.dumps(value['error'], ensure_ascii=False)}")
    return value


def model_ids(response: Dict[str, Any]) -> List[str]:
    data = response.get("data", response.get("models", []))
    if not isinstance(data, list):
        raise EasyImageGenError("model response does not contain a data/models list")
    found = []
    for item in data:
        if isinstance(item, str):
            model_id = item
        elif isinstance(item, dict):
            model_id = item.get("id") or item.get("name") or item.get("model")
        else:
            model_id = None
        if isinstance(model_id, str) and model_id and model_id not in found:
            found.append(model_id)
    return found


def image_model_candidates(models: Iterable[str]) -> List[str]:
    return [model for model in models if any(marker in model.lower() for marker in IMAGE_MODEL_MARKERS)]


def probe_models(timeout: int = 30) -> Tuple[List[str], List[str]]:
    base_url, api_key = env_config()
    response = request_json("GET", endpoint(base_url, "models"), api_key, timeout=timeout)
    all_models = model_ids(response)
    return all_models, image_model_candidates(all_models)


def decode_data_url(value: str) -> bytes:
    header, separator, encoded = value.partition(",")
    if not separator or ";base64" not in header:
        raise EasyImageGenError("unsupported image data URL")
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise EasyImageGenError("image data URL contains invalid base64") from exc


def download_image(url: str, timeout: int) -> bytes:
    if url.startswith("data:image/"):
        return decode_data_url(url)
    try:
        result = subprocess.run(
            [
                "curl",
                "--silent",
                "--show-error",
                "--fail-with-body",
                "--location",
                "--max-time",
                str(timeout),
                "--header",
                "Accept: image/*",
                url,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout + 5,
        )
    except FileNotFoundError as exc:
        raise EasyImageGenError("curl is required but was not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise EasyImageGenError("generated image download timed out") from exc
    if result.returncode != 0:
        details = (result.stdout or result.stderr).decode("utf-8", errors="replace")[:2000]
        raise EasyImageGenError(f"could not download generated image: {details}")
    return result.stdout


def first_image(response: Dict[str, Any], timeout: int) -> Tuple[bytes, Optional[str]]:
    data = response.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        raise EasyImageGenError("generation response does not contain data[0]")
    item = data[0]
    encoded = item.get("b64_json") or item.get("b64")
    if isinstance(encoded, str) and encoded:
        try:
            content = base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise EasyImageGenError("generated image contains invalid base64") from exc
    elif isinstance(item.get("url"), str) and item["url"]:
        content = download_image(item["url"], timeout)
    else:
        raise EasyImageGenError("data[0] contains neither b64_json nor url")
    revised = item.get("revised_prompt")
    return content, revised if isinstance(revised, str) else None


def image_format(content: bytes) -> Optional[str]:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "webp"
    return None


def choose_model(requested: Optional[str], timeout: int) -> str:
    if requested and requested != "auto":
        return requested
    configured = os.environ.get("OPENAI_IMAGE_MODEL", "").strip()
    if configured:
        return configured
    base_url, _ = env_config()
    verified = matching_verification(base_url)
    if verified:
        return str(verified["model"])
    _, candidates = probe_models(timeout=min(timeout, 30))
    if not candidates:
        raise EasyImageGenError(
            "no image-model candidate was found; pass --model or set OPENAI_IMAGE_MODEL"
        )
    return candidates[0]


def generate_image(
    prompt: str,
    output: Path,
    model: Optional[str],
    size: str,
    quality: Optional[str],
    timeout: int,
) -> Dict[str, Any]:
    base_url, api_key = env_config()
    selected_model = choose_model(model, timeout)
    payload: Dict[str, Any] = {
        "model": selected_model,
        "prompt": prompt,
        "size": size,
        "n": 1,
    }
    if quality:
        payload["quality"] = quality
    response = request_json(
        "POST", endpoint(base_url, "images/generations"), api_key, payload, timeout
    )
    content, revised_prompt = first_image(response, timeout)
    detected_format = image_format(content)
    if not detected_format:
        raise EasyImageGenError("provider result is not a recognized PNG, JPEG, or WebP image")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(content)
    return {
        "output": str(output.resolve()),
        "model": selected_model,
        "size": size,
        "format": detected_format,
        "bytes": len(content),
        "revised_prompt": revised_prompt,
    }


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()


def verification_path() -> Path:
    return codex_home() / "easy-imagegen-in-codex" / "verification.json"


def base_url_fingerprint(base_url: str) -> str:
    return hashlib.sha256(base_url.rstrip("/").encode("utf-8")).hexdigest()


def load_verification() -> Optional[Dict[str, Any]]:
    path = verification_path()
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def matching_verification(base_url: str) -> Optional[Dict[str, Any]]:
    value = load_verification()
    if not value or value.get("base_url_sha256") != base_url_fingerprint(base_url):
        return None
    model = value.get("model")
    if not isinstance(model, str) or not model:
        return None
    return value


def save_verification(base_url: str, model: str) -> Path:
    path = verification_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    value = {
        "base_url_sha256": base_url_fingerprint(base_url),
        "model": model,
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    return path


def backup_file(path: Path) -> Optional[Path]:
    if not path.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, backup)
    return backup


def find_table(lines: Sequence[str], header: str) -> Optional[Tuple[int, int]]:
    start = None
    for index, line in enumerate(lines):
        if line.strip() == header:
            start = index
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].lstrip().startswith("["):
            end = index
            break
    return start, end


def set_feature_disabled(text: str) -> str:
    lines = text.splitlines(keepends=True)
    table = find_table(lines, "[features]")
    setting = "image_generation = false\n"
    if table is None:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        if lines and lines[-1].strip():
            lines.append("\n")
        lines.extend(["[features]\n", setting])
        return "".join(lines)
    start, end = table
    pattern = re.compile(r"^\s*image_generation\s*=")
    for index in range(start + 1, end):
        if pattern.match(lines[index]):
            lines[index] = setting
            return "".join(lines)
    lines.insert(end, setting)
    return "".join(lines)


def skill_blocks(lines: Sequence[str]) -> Iterable[Tuple[int, int]]:
    starts = [i for i, line in enumerate(lines) if line.strip() == "[[skills.config]]"]
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        for index in range(start + 1, end):
            stripped = lines[index].lstrip()
            if stripped.startswith("[") and stripped.strip() != "[[skills.config]]":
                end = index
                break
        yield start, end


def disable_system_skill(text: str, system_skill: Path) -> str:
    lines = text.splitlines(keepends=True)
    target = str(system_skill)
    for start, end in skill_blocks(lines):
        block = "".join(lines[start:end])
        path_match = re.search(r'^\s*path\s*=\s*"([^"]+)"', block, re.MULTILINE)
        if not path_match:
            continue
        configured_path = str(Path(path_match.group(1)).expanduser())
        if configured_path != target and not configured_path.endswith(SYSTEM_SKILL_SUFFIX):
            continue
        enabled_pattern = re.compile(r"^\s*enabled\s*=.*$", re.MULTILINE)
        if enabled_pattern.search(block):
            block = enabled_pattern.sub("enabled = false", block, count=1)
        else:
            block += "enabled = false\n"
        lines[start:end] = [block]
        return "".join(lines)

    block = f'[[skills.config]]\npath = "{target}"\nenabled = false\n\n'
    features = find_table(lines, "[features]")
    insertion = features[0] if features else len(lines)
    if insertion > 0 and lines[insertion - 1].strip():
        block = "\n" + block
    lines.insert(insertion, block)
    return "".join(lines)


def configure_codex(config_path: Path, dry_run: bool = False) -> Dict[str, Any]:
    current = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
    system_skill = codex_home() / "skills" / ".system" / "imagegen"
    updated = disable_system_skill(set_feature_disabled(current), system_skill)
    changed = updated != current
    backup = None
    if changed and not dry_run:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        backup = backup_file(config_path)
        config_path.write_text(updated, encoding="utf-8")
    return {
        "config": str(config_path),
        "changed": changed,
        "backup": str(backup) if backup else None,
        "dry_run": dry_run,
    }


def codex_binary() -> Optional[str]:
    configured = os.environ.get("CODEX_CLI_PATH")
    candidates = [
        configured,
        shutil.which("codex"),
        "/Applications/ChatGPT.app/Contents/Resources/codex",
    ]
    return next((value for value in candidates if value and Path(value).exists()), None)


def verify_feature() -> Optional[str]:
    binary = codex_binary()
    if not binary:
        return None
    result = subprocess.run(
        [binary, "features", "list"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    for line in result.stdout.splitlines():
        if line.startswith("image_generation"):
            return line.strip()
    return None


def print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def prompt_yes_no(message: str, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        answer = input(f"{message} {suffix} ").strip().lower()
        if not answer:
            return default
        if answer in {"y", "yes"}:
            return True
        if answer in {"n", "no"}:
            return False
        print("Please enter y or n.")


def prompt_model(candidates: Sequence[str]) -> str:
    print("\nLikely image models:")
    for index, model in enumerate(candidates, start=1):
        print(f"  {index}. {model}")
    print("  c. Enter a model name manually")
    while True:
        answer = input("Choose a model [1]: ").strip()
        if not answer:
            return candidates[0]
        if answer.lower() == "c":
            custom = input("Model name: ").strip()
            if custom:
                return custom
            print("Model name cannot be empty.")
            continue
        if answer.isdigit() and 1 <= int(answer) <= len(candidates):
            return candidates[int(answer) - 1]
        print(f"Enter a number from 1 to {len(candidates)}, or c.")


def collect_environment_interactively() -> Tuple[str, str, bool]:
    base_url = os.environ.get("OPENAI_BASE_URL", "").strip().rstrip("/")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    persistent = bool(base_url and api_key)
    if not base_url:
        base_url = input("OPENAI_BASE_URL (usually ends with /v1): ").strip().rstrip("/")
    if not api_key:
        api_key = getpass.getpass("OPENAI_API_KEY (input hidden): ").strip()
    os.environ["OPENAI_BASE_URL"] = base_url
    os.environ["OPENAI_API_KEY"] = api_key
    validated_base_url, validated_api_key = env_config()
    return validated_base_url, validated_api_key, persistent


def beginner_error_hint(error: EasyImageGenError) -> str:
    message = str(error)
    lowered = message.lower()
    if "404" in lowered:
        return "Check whether OPENAI_BASE_URL includes the provider API prefix, usually /v1."
    if "401" in lowered or "403" in lowered:
        return "Check the API key and confirm that the provider allows image API access."
    if "timed out" in lowered or "could not resolve" in lowered:
        return "Check the base URL, internet connection, proxy, and provider status."
    if "no image-model candidate" in lowered:
        return "Use the exact image model name from your provider documentation."
    return "Review the provider error above or ask the provider for its Image API details."


def command_doctor(_: argparse.Namespace) -> int:
    try:
        base_url, _ = env_config()
        env_status = {"OPENAI_BASE_URL": redact_url(base_url), "OPENAI_API_KEY": "set"}
    except EasyImageGenError as exc:
        env_status = {"error": str(exc)}
    skill_path = codex_home() / "skills" / SKILL_NAME
    verification = None
    if "error" not in env_status:
        verification = matching_verification(base_url)
    print_json(
        {
            "environment": env_status,
            "codex_home": str(codex_home()),
            "custom_skill_installed": (skill_path / "SKILL.md").exists(),
            "verified_model": verification.get("model") if verification else None,
            "host_feature": verify_feature(),
        }
    )
    return 0 if "error" not in env_status else 1


def command_models(args: argparse.Namespace) -> int:
    all_models, candidates = probe_models(args.timeout)
    print_json(
        {
            "model_count": len(all_models),
            "image_model_candidates": candidates,
            "note": "Candidates are inferred from model names; a generation request is the definitive test.",
        }
    )
    return 0 if candidates else 2


def command_generate(args: argparse.Namespace) -> int:
    result = generate_image(
        args.prompt, args.out, args.model, args.size, args.quality, args.timeout
    )
    print_json(result)
    return 0


def command_verify(args: argparse.Namespace) -> int:
    base_url, _ = env_config()
    result = generate_image(
        args.prompt, args.out, args.model, args.size, args.quality, args.timeout
    )
    record = save_verification(base_url, result["model"])
    result["verification_record"] = str(record)
    print_json(result)
    return 0


def command_disable_host(args: argparse.Namespace) -> int:
    base_url, _ = env_config()
    verification = matching_verification(base_url)
    if not verification:
        raise EasyImageGenError(
            "no successful verification exists for the current OPENAI_BASE_URL; run verify first"
        )
    config = args.config or codex_home() / "config.toml"
    result = configure_codex(config, args.dry_run)
    if not args.dry_run:
        result["host_feature"] = verify_feature()
    print_json(result)
    return 0


def command_onboard(args: argparse.Namespace) -> int:
    print("Easy ImageGen in Codex")
    print("This wizard will check your API, find an image model, and optionally test it.")
    print("Press Ctrl-C at any time to stop.\n")

    try:
        base_url, _, persistent_environment = collect_environment_interactively()
    except EasyImageGenError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        print(beginner_error_hint(exc), file=sys.stderr)
        return 1

    print(f"Environment ready: {redact_url(base_url)}")
    if not persistent_environment:
        print("Note: values entered in this wizard are temporary and apply only to this run.")
        print("Set them in the environment used to launch Codex before normal image generation.")
    print("Checking the provider model list...")
    try:
        all_models, candidates = probe_models(args.timeout)
    except EasyImageGenError as exc:
        print(f"Model check failed: {exc}", file=sys.stderr)
        print(beginner_error_hint(exc), file=sys.stderr)
        print("Some providers support image generation without exposing it through /models.")
        if not prompt_yes_no("Enter an exact image model name manually?", default=False):
            print("No model was selected. Nothing was changed.")
            return 0
        model = input("Exact image model name: ").strip()
        if not model:
            print("No model was selected. Nothing was changed.")
            return 0
    else:
        print(f"The provider returned {len(all_models)} models.")
        if candidates:
            model = prompt_model(candidates)
        else:
            print("No likely image model was identified by name.")
            model = input("Enter the exact image model name from your provider: ").strip()
            if not model:
                print("No model was selected. Nothing was changed.")
                return 0

    print(f"\nSelected model: {model}")
    print("The next step sends one real image request and may consume provider credits.")
    if not prompt_yes_no("Run the verification image now?", default=False):
        print("Verification skipped. No image request was sent and no Codex settings were changed.")
        print(f"Run this wizard again when you are ready. Selected model: {model}")
        return 0

    try:
        result = generate_image(
            VERIFICATION_PROMPT,
            args.out,
            model,
            args.size,
            args.quality,
            args.timeout,
        )
        record = save_verification(base_url, result["model"])
    except EasyImageGenError as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        print(beginner_error_hint(exc), file=sys.stderr)
        print("The host image tools were not changed.", file=sys.stderr)
        return 1

    print("\nVerification succeeded.")
    print(f"Image: {result['output']}")
    print(f"Working model: {result['model']}")
    print(f"Verification record: {record}")
    if persistent_environment:
        print("The third-party image path is ready. Host image tools can remain enabled.")
    else:
        print("The API works, but Codex still needs persistent environment variables.")
        print("Host image tools were left unchanged.")
        return 0

    if not prompt_yes_no(
        "Optionally disable the host image feature and bundled imagegen Skill?",
        default=False,
    ):
        print("Host image tools were left unchanged.")
        return 0

    config_result = configure_codex(codex_home() / "config.toml")
    print_json({"codex_configuration": config_result, "host_feature": verify_feature()})
    print("Restart Codex to apply the optional host-tool change.")
    return 0


def command_macos_env(args: argparse.Namespace) -> int:
    if sys.platform != "darwin":
        raise EasyImageGenError("macos-env is only available on macOS")
    base_url = args.base_url.strip().rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise EasyImageGenError("--base-url must be an absolute HTTP(S) URL")
    api_key = getpass.getpass("OPENAI_API_KEY (input hidden): ").strip()
    if not api_key:
        raise EasyImageGenError("API key cannot be empty")
    subprocess.run(["launchctl", "setenv", "OPENAI_BASE_URL", base_url], check=True)
    subprocess.run(["launchctl", "setenv", "OPENAI_API_KEY", api_key], check=True)
    print("Environment variables were set for GUI apps. Restart Codex before using them.")
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="Check environment and Codex state")
    doctor.set_defaults(func=command_doctor)

    onboard = commands.add_parser("onboard", help="Run the beginner-friendly setup wizard")
    onboard.add_argument(
        "--out", type=Path, default=Path("output/imagegen-verification.png")
    )
    onboard.add_argument("--size", default="1024x1024")
    onboard.add_argument("--quality")
    onboard.add_argument("--timeout", type=int, default=180)
    onboard.set_defaults(func=command_onboard)

    models = commands.add_parser("models", help="Probe /models for image-model candidates")
    models.add_argument("--timeout", type=int, default=30)
    models.set_defaults(func=command_models)

    generate = commands.add_parser("generate", help="Generate one image through the configured API")
    generate.add_argument("--prompt", required=True)
    generate.add_argument("--out", required=True, type=Path)
    generate.add_argument("--model", default="auto")
    generate.add_argument("--size", default="1024x1024")
    generate.add_argument("--quality")
    generate.add_argument("--timeout", type=int, default=180)
    generate.set_defaults(func=command_generate)

    verify = commands.add_parser(
        "verify", help="Run a real generation test and remember the successful model"
    )
    verify.add_argument("--prompt", default=VERIFICATION_PROMPT)
    verify.add_argument("--out", required=True, type=Path)
    verify.add_argument("--model", default="auto")
    verify.add_argument("--size", default="1024x1024")
    verify.add_argument("--quality")
    verify.add_argument("--timeout", type=int, default=180)
    verify.set_defaults(func=command_verify)

    configure = commands.add_parser(
        "disable-host-imagegen",
        help="Optionally disable the host image feature and bundled imagegen skill",
    )
    configure.add_argument("--config", type=Path)
    configure.add_argument("--dry-run", action="store_true")
    configure.set_defaults(func=command_disable_host)

    macos_env = commands.add_parser("macos-env", help="Securely set launchctl variables on macOS")
    macos_env.add_argument("--base-url", required=True)
    macos_env.set_defaults(func=command_macos_env)
    return root


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parser().parse_args(argv)
    try:
        return int(args.func(args))
    except EasyImageGenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"error: command failed with exit code {exc.returncode}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCanceled. No additional changes were made.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
