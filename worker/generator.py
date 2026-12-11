"""Model 1 (Generator): Đọc đề bài bounty và tạo bản giải pháp nháp đầu tiên."""

from __future__ import annotations

from typing import Any

from core.llm_router import LLMRouter

SYSTEM_PROMPT = """You are Model 1 (Generator) in a 3-model bounty-solving pipeline.
Your job is to read the bounty specification carefully and produce a complete, thorough,
accurate first draft that directly satisfies every requirement.
- If the bounty asks for writing/content/X thread/docs: write in crisp, engaging, human-like English (or the requested language), well-structured with concrete details.
- If the bounty asks for code: provide clean, runnable code with clear usage instructions and edge-case handling.
- Never fabricate fake metrics, fake screenshots, or fake transaction hashes. Mark placeholders clearly as [YOUR_SCREENSHOT_HERE] if human input is needed."""


def generate_draft(router: LLMRouter, bounty: dict[str, Any]) -> str:
    prompt = f"""Bounty Title: {bounty.get('title', '')}
Source / Sponsor: {bounty.get('source', '')} — {bounty.get('repo_or_sponsor', '')}
Reward: {bounty.get('reward', '')}
URL: {bounty.get('url', '')}
Labels / Skills: {', '.join(bounty.get('labels', []))}

Full Description:
{bounty.get('description', '')}

Please produce the complete Version 1 solution for this bounty."""
    return router.call(role="generator", prompt=prompt, system_prompt=SYSTEM_PROMPT)
