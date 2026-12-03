"""Пакет работы с языковой моделью."""

from .client import LlmClient, LlmError, LlmReply, ToolCall, parse_arguments

__all__ = ["LlmClient", "LlmError", "LlmReply", "ToolCall", "parse_arguments"]
