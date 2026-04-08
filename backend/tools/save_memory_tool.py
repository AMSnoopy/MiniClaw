from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Type

from langchain_core.callbacks.manager import AsyncCallbackManagerForToolRun, CallbackManagerForToolRun
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class SaveMemoryInput(BaseModel):
    title: str = Field(..., description="简短标题，如'网络请求工具的可靠性'")
    background: str = Field(..., description="什么场景下发现的")
    lesson: str = Field(..., description="具体经验或事实")
    next_hint: str = Field(..., description="Agent 未来应该怎么做")


class SaveMemoryTool(BaseTool):
    name: str = "save_memory"
    description: str = (
        "将对话中的经验教训保存到长期记忆。"
        "当你发现重要的经验、最佳实践、用户偏好或失败教训时，主动调用此工具保存。"
        "保存后下次对话仍可看到这些记忆。"
    )
    args_schema: Type[BaseModel] = SaveMemoryInput
    model_config = ConfigDict(arbitrary_types_allowed=True)
    _root_dir: Path = PrivateAttr()

    def __init__(self, root_dir: Path, **kwargs) -> None:
        super().__init__(**kwargs)
        self._root_dir = root_dir

    def _run(
        self,
        title: str,
        background: str,
        lesson: str,
        next_hint: str,
        run_manager: CallbackManagerForToolRun | None = None,
    ) -> str:
        memory_dir = self._root_dir / "memory"
        memory_dir.mkdir(parents=True, exist_ok=True)

        today = date.today().isoformat()
        daily_path = memory_dir / f"{today}.md"

        entry = (
            f"\n## {title}\n"
            f"- 背景：{background}\n"
            f"- 要点：{lesson}\n"
            f"- 下次提示：{next_hint}\n"
        )

        if daily_path.exists():
            existing = daily_path.read_text(encoding="utf-8")
            daily_path.write_text(existing + "\n" + entry, encoding="utf-8")
        else:
            daily_path.write_text(f"# {today} 记忆日志\n{entry}", encoding="utf-8")

        return f"已保存到记忆日记 memory/{today}.md，标题：{title}"

    async def _arun(
        self,
        title: str,
        background: str,
        lesson: str,
        next_hint: str,
        run_manager: AsyncCallbackManagerForToolRun | None = None,
    ) -> str:
        return await asyncio.to_thread(self._run, title, background, lesson, next_hint, None)
