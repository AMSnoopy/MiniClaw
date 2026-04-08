from __future__ import annotations

from pathlib import Path
from typing import Any

from config import get_settings

try:
    from langchain_deepseek import ChatDeepSeek
except ImportError:
    ChatDeepSeek = None

from langchain_openai import ChatOpenAI


_DISTILL_PROMPT = """你是一个记忆蒸馏助手。任务：将多天的记忆日记和现有综合记忆合并精炼。

规则：
1. 合并相同主题的条目（如多次关于"网络请求"的经验合并为一条）
2. 删除已过时或已被新经验取代的旧条目
3. 保留所有独特的、仍有价值的经验
4. 保留用户偏好部分不变（不做合并）
5. 输出控制在 10,000 字符以内
6. 保持 Markdown 格式，使用现有的结构

现有 MEMORY.md 内容：
{existing}

日记文件内容：
{daily_notes}

请直接输出精炼后的完整 MEMORY.md 内容，不要解释。"""


def _build_chat_model():
    settings = get_settings()
    if settings.llm_provider == "deepseek":
        if ChatDeepSeek is None:
            raise RuntimeError("langchain-deepseek is not installed")
        return ChatDeepSeek(
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            temperature=0,
        )
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        temperature=0,
    )


class MemoryDistiller:
    """日记文件蒸馏管理器：当日记积累超过阈值时，合并精炼到 MEMORY.md"""

    def __init__(self, base_dir: Path) -> None:
        self.memory_dir = base_dir / "memory"
        self.memory_path = self.memory_dir / "MEMORY.md"

    def _daily_files(self) -> list[Path]:
        if not self.memory_dir.exists():
            return []
        return sorted(
            f for f in self.memory_dir.glob("*.md")
            if f.name != "MEMORY.md"
        )

    def needs_distillation(self, size_threshold: int = 15000, count_threshold: int = 7) -> bool:
        daily = self._daily_files()
        if len(daily) > count_threshold:
            return True
        total_size = sum(f.stat().st_size for f in daily)
        if total_size > size_threshold:
            return True
        return False

    async def distill(self) -> dict[str, Any] | None:
        """执行蒸馏：读取所有日记 + 现有 MEMORY.md → LLM 精炼 → 写回 → 删除日记"""
        daily = self._daily_files()
        if not daily:
            return None

        existing = ""
        if self.memory_path.exists():
            existing = self.memory_path.read_text(encoding="utf-8")

        notes_parts: list[str] = []
        for f in daily:
            notes_parts.append(f"--- {f.name} ---\n{f.read_text(encoding='utf-8')}")
        daily_notes = "\n\n".join(notes_parts)

        prompt = _DISTILL_PROMPT.format(existing=existing, daily_notes=daily_notes)

        try:
            model = _build_chat_model()
            response = await model.ainvoke([{"role": "user", "content": prompt}])
            distilled = getattr(response, "content", "")
            if isinstance(distilled, list):
                distilled = "".join(
                    block.get("text", "") for block in distilled if isinstance(block, dict)
                )
            distilled = str(distilled).strip()
        except Exception as exc:
            return {"status": "error", "message": str(exc)}

        if not distilled:
            return None

        self.memory_dir.mkdir(parents=True, exist_ok=True)
        self.memory_path.write_text(distilled + "\n", encoding="utf-8")

        archived_names: list[str] = []
        for f in daily:
            archived_names.append(f.name)
            f.unlink()

        return {
            "status": "ok",
            "archived_files": archived_names,
            "memory_size": len(distilled),
        }


memory_distiller: MemoryDistiller | None = None


def init_distiller(base_dir: Path) -> MemoryDistiller:
    global memory_distiller
    memory_distiller = MemoryDistiller(base_dir)
    return memory_distiller
