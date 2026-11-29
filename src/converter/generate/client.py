"""LLM backends for the generate stage. fill.py only depends on LlmClient."""

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# Backend used when --llm is not given: "cli" (claude), "codex" or "api".
DEFAULT_BACKEND = "codex"
DEFAULT_MODEL = "sonnet"
CLI_TIMEOUT_SECONDS = 300
API_MAX_TOKENS = 4096
API_DEFAULT_MODEL = "claude-sonnet-5-5"


class LlmError(RuntimeError):
    pass


@dataclass
class TokenUsage:
    """Token counts split the way providers price them: uncached input, cache writes, cache reads, output."""

    calls: int = 0
    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.calls += other.calls
        self.input_tokens += other.input_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.output_tokens += other.output_tokens

    def summary(self) -> str:
        return (f"LLM usage: {self.calls} calls, {self.input_tokens:,} input, "
                f"{self.cache_write_tokens:,} cache-write, {self.cache_read_tokens:,} cache-read, "
                f"{self.output_tokens:,} output tokens")


class LlmClient(Protocol):
    name: str
    model: str

    def complete(self, prompt: str) -> str: ...


class ClaudeCliClient:
    """Runs the local `claude` CLI in print mode with every tool disabled."""

    name = "claude"

    def __init__(self, model: str = DEFAULT_MODEL, timeout: int = CLI_TIMEOUT_SECONDS) -> None:
        self.model = model
        self.timeout = timeout
        self.usage = TokenUsage()

    def complete(self, prompt: str) -> str:
        command = [
            "claude", "-p",
            "--model", self.model,
            "--output-format", "json",
            "--tools", "",
            "--no-session-persistence",
            "--setting-sources", "",
        ]
        try:
            # Explicit UTF-8: on Windows the default cp1252 cannot encode protocol text such as "≥",
            # the stdin write fails silently and the CLI exits with "Input must be provided"
            result = subprocess.run(
                command, input=prompt, capture_output=True, text=True, encoding="utf-8",
                timeout=self.timeout,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError) as error:
            raise LlmError(f"claude CLI failed: {error}") from error
        if result.returncode != 0:
            raise LlmError(f"claude CLI exited {result.returncode}: {result.stderr.strip()[:300]}")
        text, usage = parse_cli_output(result.stdout)
        self.usage.add(usage)
        return text


def parse_cli_output(stdout: str) -> tuple[str, TokenUsage]:
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError as error:
        raise LlmError(f"claude CLI returned non-JSON output: {stdout[:200]!r}") from error
    if envelope.get("is_error"):
        raise LlmError(f"claude CLI reported an error: {str(envelope.get('result'))[:300]}")
    text = envelope.get("result")
    if not isinstance(text, str):
        raise LlmError("claude CLI JSON has no string 'result'")
    counts = envelope.get("usage") or {}
    usage = TokenUsage(
        calls=1,
        input_tokens=counts.get("input_tokens", 0),
        cache_write_tokens=counts.get("cache_creation_input_tokens", 0),
        cache_read_tokens=counts.get("cache_read_input_tokens", 0),
        output_tokens=counts.get("output_tokens", 0),
    )
    return text, usage


class AnthropicApiClient:
    """Same interface as ClaudeCliClient, backed by the Anthropic SDK (optional dependency)."""

    name = "claude"

    def __init__(self, model: str = API_DEFAULT_MODEL, max_tokens: int = API_MAX_TOKENS) -> None:
        try:
            import anthropic
        except ImportError as error:
            raise LlmError("the 'anthropic' package is not installed") from error
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise LlmError("ANTHROPIC_API_KEY is not set")
        self.model = model
        self.max_tokens = max_tokens
        self.usage = TokenUsage()
        self._client = anthropic.Anthropic()

    def complete(self, prompt: str) -> str:
        message = self._client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        self.usage.add(TokenUsage(
            calls=1,
            input_tokens=message.usage.input_tokens,
            cache_write_tokens=message.usage.cache_creation_input_tokens or 0,
            cache_read_tokens=message.usage.cache_read_input_tokens or 0,
            output_tokens=message.usage.output_tokens,
        ))
        return "".join(block.text for block in message.content if block.type == "text")


class CodexCliClient:
    """Runs the local `codex exec` in a read-only sandbox and reads back the final message.

    With no model given, codex uses the model from the user's own config.
    """

    name = "codex"

    def __init__(self, model: str | None = None, timeout: int = CLI_TIMEOUT_SECONDS) -> None:
        self.model = model or "codex-default"
        self._model_flag = ["--model", model] if model else []
        self.timeout = timeout
        self.usage = TokenUsage()

    def complete(self, prompt: str) -> str:
        with tempfile.TemporaryDirectory() as work_dir:
            reply_path = Path(work_dir) / "reply.txt"
            command = [
                "codex", "exec", *self._model_flag,
                "--json",
                "--sandbox", "read-only",
                "--ephemeral",
                "--skip-git-repo-check",
                "--cd", work_dir,
                "--output-last-message", str(reply_path),
                "-",
            ]
            try:
                result = subprocess.run(
                    command, input=prompt, capture_output=True, text=True, timeout=self.timeout,
                )
            except (subprocess.TimeoutExpired, FileNotFoundError) as error:
                raise LlmError(f"codex CLI failed: {error}") from error
            if result.returncode != 0:
                raise LlmError(f"codex CLI exited {result.returncode}: {result.stderr.strip()[:300]}")
            if not reply_path.exists():
                raise LlmError("codex CLI wrote no final message")
            self.usage.add(parse_codex_usage(result.stdout))
            return reply_path.read_text()


def parse_codex_usage(stdout: str) -> TokenUsage:
    """Sum the usage of each turn.completed event in `codex exec --json` output.

    Codex's input_tokens includes cached and cache-written tokens, so they are subtracted to get uncached input.
    """
    usage = TokenUsage(calls=1)
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        counts = event.get("usage") or {}
        cache_read = counts.get("cached_input_tokens", 0)
        cache_write = counts.get("cache_write_input_tokens", 0)
        usage.add(TokenUsage(
            input_tokens=counts.get("input_tokens", 0) - cache_read - cache_write,
            cache_write_tokens=cache_write,
            cache_read_tokens=cache_read,
            output_tokens=counts.get("output_tokens", 0),
        ))
    return usage


UsageTrackingClient = ClaudeCliClient | AnthropicApiClient | CodexCliClient


def make_client(backend: str, model: str | None = None) -> UsageTrackingClient:
    if backend == "cli":
        return ClaudeCliClient(model) if model else ClaudeCliClient()
    if backend == "api":
        return AnthropicApiClient(model) if model else AnthropicApiClient()
    if backend == "codex":
        return CodexCliClient(model)
    raise ValueError(f"unknown LLM backend: {backend!r} (use 'cli', 'codex' or 'api')")
