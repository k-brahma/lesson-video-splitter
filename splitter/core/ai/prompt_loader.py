"""
Prompt loading utilities for AI features.
"""

from pathlib import Path


PROMPTS_DIR = Path(__file__).with_name("prompts")


def load_prompt(prompt_name: str, **kwargs) -> str:
    """Load a prompt template from disk and format it."""
    prompt_path = PROMPTS_DIR / prompt_name
    template = prompt_path.read_text(encoding="utf-8")
    return template.format(**kwargs)
