"""AI 猜文件名的提示词 v2：规格第 5 节全文的唯一落点。

提示词版本号住在数据层 `ai_filename_guess.PROMPT_VERSION`（`filename-guess-v2`），
每次调用把它随留痕一起写入；这里只负责正文与消息组装。请求里只放文件名本身
（basename，含扩展名），调用方不得附加目录、文件内容、封面或时长。
"""
from __future__ import annotations

from .ai_filename_guess import PROMPT_VERSION as PROMPT_VERSION
from .project_root import PROJECT_ROOT

#: 输出契约的五个字段；也是返回校验唯一接受的字段集合，多余字段一律忽略。
OUTPUT_FIELDS = ("code", "title", "performers", "confidence", "basis")

#: 提示词 v2 正文的唯一来源。随包分发，换正文时必须同时改 `PROMPT_VERSION`，
#: 否则旧留痕会被当成同一版。
PROMPT_FILE = PROJECT_ROOT / "resources" / "ai_filename_guess" / "prompt-v2.txt"
PROMPT_V2 = PROMPT_FILE.read_text(encoding="utf-8").strip() + "\n"

#: 首次返回不合格时补发一次，重申只输出 JSON。
FORMAT_REMINDER = (
    "上一次回复不是合格的 JSON 对象。请重新回答：只输出一个 JSON 对象，包含 "
    "code、title、performers、confidence、basis 五个字段，不要代码块或任何解释。"
)


def basename(filename: object) -> str:
    """只取文件名本身，兼容 Windows 反斜杠路径。"""
    text = str(filename or "").replace("\\", "/").strip()
    return text.rsplit("/", 1)[-1]


def user_message(filename: object, *, format_retry: bool = False) -> str:
    """一次调用的用户消息：只给文件名，必要时附上格式重试提醒。"""
    name = basename(filename)
    message = f"文件名：{name}"
    if format_retry:
        message = f"{message}\n\n{FORMAT_REMINDER}"
    return message


def guess_messages(filename: object, *, format_retry: bool = False) -> list[dict[str, str]]:
    """OpenAI 兼容 Chat Completions 的 messages。"""
    return [
        {"role": "system", "content": PROMPT_V2},
        {"role": "user", "content": user_message(filename, format_retry=format_retry)},
    ]
