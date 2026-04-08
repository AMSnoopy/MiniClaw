from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Type

from langchain_core.callbacks.manager import AsyncCallbackManagerForToolRun, CallbackManagerForToolRun
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class UpdateProfileInput(BaseModel):
    target: str = Field(
        ...,
        description="要更新的文件：'user' 对应 USER.md，'agents' 对应 AGENTS.md",
    )
    section: str = Field(
        ...,
        description="要更新的章节标题（Markdown 二级标题，如'用户偏好'、'工具使用协议'）",
    )
    content: str = Field(
        ...,
        description="该章节的新内容（会替换整个章节，保留 Markdown 格式）",
    )


_TARGET_MAP = {
    "user": "workspace/USER.md",
    "agents": "workspace/AGENTS.md",
}


class UpdateProfileTool(BaseTool):
    name: str = "update_profile"
    description: str = (
        "更新用户画像(USER.md)或行为规范(AGENTS.md)的指定章节。"
        "当用户表达了明确的偏好变化，或发现了新的工具使用最佳实践时调用。"
        "target 参数：'user' 更新 USER.md，'agents' 更新 AGENTS.md。"
    )
    args_schema: Type[BaseModel] = UpdateProfileInput
    model_config = ConfigDict(arbitrary_types_allowed=True)
    _root_dir: Path = PrivateAttr()

    def __init__(self, root_dir: Path, **kwargs) -> None:
        super().__init__(**kwargs)
        self._root_dir = root_dir

    def _replace_section(self, text: str, section: str, new_content: str) -> str:
        """替换 Markdown 文件中指定 ## 章节的内容"""
        pattern = re.compile(
            rf"(^##\s+{re.escape(section)}\s*\n)"
            rf"(.*?)(?=^##\s|\Z)",
            re.MULTILINE | re.DOTALL,
        )
        match = pattern.search(text)
        if match:
            return text[: match.start()] + match.group(1) + new_content + "\n" + text[match.end():]
        # 章节不存在，追加到文件末尾
        return text.rstrip() + f"\n\n## {section}\n{new_content}\n"

    def _run(
        self,
        target: str,
        section: str,
        content: str,
        run_manager: CallbackManagerForToolRun | None = None,
    ) -> str:
        rel_path = _TARGET_MAP.get(target.lower())
        if rel_path is None:
            return f"更新失败：未知目标 '{target}'，请使用 'user' 或 'agents'"

        file_path = self._root_dir / rel_path
        if not file_path.exists():
            return f"更新失败：文件 {rel_path} 不存在"

        existing = file_path.read_text(encoding="utf-8")
        updated = self._replace_section(existing, section, content)
        file_path.write_text(updated, encoding="utf-8")

        return f"已更新 {rel_path} 的 '{section}' 章节"

    async def _arun(
        self,
        target: str,
        section: str,
        content: str,
        run_manager: AsyncCallbackManagerForToolRun | None = None,
    ) -> str:
        return await asyncio.to_thread(self._run, target, section, content, None)
