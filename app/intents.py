from __future__ import annotations

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator


class MemoryIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    action: Literal["none", "remember", "drop_topic", "delete_memory", "clarify"]
    target: str | None

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        if self.action in {"remember", "delete_memory"}:
            if self.target is None or not self.target.strip():
                raise ValueError("This memory action requires a target.")
        elif self.target is not None:
            raise ValueError("This memory action does not take a target.")
        return self


# Only direct requests at the start of a message qualify. A phrase inside a
# quotation, example, or discussion about memory must go through normal chat.
_DIRECT_REQUEST = re.compile(
    r"(?:"
    r"(?:(?:please|can you|could you|would you|i want you to|i'd like you to)[ ,]+){0,2}"
    r"(?:remember(?!\s+(?:when|what|how|where|why|who)\b)|forget|"
    r"never mind|(?:drop|skip) (?:this|the) topic|change the subject|let's move on|"
    r"(?:delete|remove|erase)\s+(?:from (?:your )?memory|(?:my|the|that) saved|"
    r"(?:my|the) memory|(?:the|that) fact|[^.!?\n]{1,120}\bfrom (?:your )?memory)|"
    r"(?:save|store)\s+(?:to (?:your )?memory|in (?:your )?memory|"
    r"[^.!?\n]{1,120}\b(?:to|in) (?:your )?memory))"
    r"|"
    r"(?:(?:будь ласка|будь-ласка|можеш|та|прошу)[ ,]+){0,2}"
    r"(?:запам'ятай|запам'ятати|забудь|забути|не згадуй|більше не згадуй|"
    r"закрий (?:цю )?тему|(?:давай )?змінимо тему|залиш цю тему|досить про це|"
    r"(?:видали|прибери|стерти|зітри)\s+(?:з пам'яті|збережен\w*|(?:цей |той )?факт|"
    r"[^.!?\n]{1,120}\bз пам'яті))"
    r"|"
    r"(?:(?:por favor|puedes|podrías)[ ,]+)?"
    r"(?:recuerda|recordar|olvida|olvidar|olvídalo|cambiemos de tema|"
    r"(?:borra|elimina)\s+(?:de (?:tu )?memoria|(?:el|ese) dato))"
    r"|"
    r"(?:(?:proszę|prosze|możesz|mozesz)[ ,]+)?"
    r"(?:zapamiętaj|zapamietaj|zapomnij|(?:usuń|usun|skasuj)\s+(?:z pamięci|z pamieci|(?:ten|tę) fakt))"
    r")(?!\w)"
)


def is_memory_request(message: str) -> bool:
    normalized = message.lstrip().lstrip("¿¡").casefold().replace("’", "'").replace("ʼ", "'")
    return _DIRECT_REQUEST.match(normalized) is not None


def is_vague_forget(message: str) -> bool:
    normalized = message.strip().casefold().strip(" .,!?¿¡")
    return re.fullmatch(
        r"(?:(?:please|будь ласка|por favor|proszę)[ ,]+)?"
        r"(?:forget (?:it|this|that)|забудь це|olvídalo|olvida (?:eso|esto)|zapomnij o tym)"
        r"(?:[ ,]+(?:please|будь ласка|por favor|proszę))?",
        normalized,
    ) is not None


def mentions_memory(message: str) -> bool:
    return re.search(
        r"\b(?:saved|stored|remember(?:ed)?|memory|пам['’]?ят\w*|збереж\w*|memoria|guardad\w*|pamię\w*)\b",
        message,
        re.IGNORECASE,
    ) is not None
