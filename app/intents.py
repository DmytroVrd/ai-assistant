from __future__ import annotations

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MemoryIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    action: Literal["none", "remember", "drop_topic", "delete_memory", "clarify"]
    target: str | None = None
    item_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_action(self) -> Self:
        if self.action == "remember":
            if self.target is None or not self.target.strip():
                raise ValueError("Remember requires a target statement.")
        elif self.target is not None:
            raise ValueError("Only remember accepts a target statement.")

        if self.action == "delete_memory":
            if not self.item_ids or any(not item or item != item.strip() for item in self.item_ids):
                raise ValueError("Delete requires nonempty saved item IDs.")
            if len(self.item_ids) != len(set(self.item_ids)):
                raise ValueError("Delete requires unique saved item IDs.")
        elif self.item_ids:
            raise ValueError("Only delete accepts saved item IDs.")
        return self


_ENGLISH_REQUEST_PREFIX = r"(?:(?:please|can you|could you|would you|i want you to|i'd like you to)[ ,]+){0,2}"
_UKRAINIAN_REQUEST_PREFIX = r"(?:(?:будь ласка|будь-ласка|можеш|та|прошу)[ ,]+){0,2}"


# Only direct requests at the start of a message qualify. A phrase inside a
# quotation, example, or discussion about memory must go through normal chat.
_DIRECT_REQUEST = re.compile(
    r"(?:"
    rf"{_ENGLISH_REQUEST_PREFIX}"
    r"(?:remember(?!\s+(?:when|what|how|where|why|who)\b)|forget|"
    r"never mind|(?:drop|skip) (?:this|the) topic|change the subject|let's move on|"
    r"(?:delete|remove|erase)\s+(?:from (?:your )?memory|(?:my|the|that) saved|"
    r"(?:my|the) memory|(?:the|that) fact|[^.!?\n]{1,120}\bfrom (?:your )?memory)|"
    r"(?:save|store)\s+(?:to (?:your )?memory|in (?:your )?memory|"
    r"[^.!?\n]{1,120}\b(?:to|in) (?:your )?memory))"
    r"|"
    rf"{_UKRAINIAN_REQUEST_PREFIX}"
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


_BULK_REQUEST = re.compile(
    rf"(?:{_ENGLISH_REQUEST_PREFIX}(?:forget|delete|remove|erase)\s+(?:everything|all)(?!\w)"
    r"(?:\s+(?:(?:my|the|your)\s+)?(?:saved\s+)?(?:memories|facts|details|information|data|entries)\b)?"
    rf"|{_UKRAINIAN_REQUEST_PREFIX}(?:забудь|забути|видали|прибери|стерти|зітри)\s+"
    r"(?:все|усе|всі|усі)(?!\w)"
    r"(?:\s+(?:збережен\w*\s+)?(?:факт\w*|спогад\w*|запис\w*|дані|інформаці\w*)\b)?)"
)
_BULK_TOPIC = re.compile(
    r"(?:[ ,]+(?:(?:that )?you (?:know|remember|saved|stored|have (?:saved|stored))|"
    r"що (?:ти )?(?:знаєш|пам'ятаєш|зберіг|зберегла)))?"
    r"[ ,]+(?:about|regarding|on|про|щодо)\s+(?P<topic>[^.!?\r\n]+)"
)
_UNSPECIFIED_TOPIC = re.compile(
    r"(?:it|this|that|these|those|them|me|myself|us|everything|anything|all|what|whatever|"
    r"my (?:personal |saved |stored )?(?:data|details|information|profile|memories)|"
    r"це|те|цей|той|цю|ту|мене|себе|нас|все|усе|будь-що|що)\b"
)


def _normalize_request(message: str) -> str:
    return message.lstrip().lstrip("¿¡").casefold().replace("’", "'").replace("ʼ", "'")


def bulk_forget_scope(message: str) -> Literal["topic", "unscoped"] | None:
    normalized = _normalize_request(message).rstrip(" .,!?:;\r\n\t")
    request = _BULK_REQUEST.match(normalized)
    if request is None:
        return None

    topic_match = _BULK_TOPIC.fullmatch(normalized[request.end():])
    if topic_match is not None:
        topic = topic_match["topic"].strip(" \t\"'«»“”")
        if any(char.isalpha() for char in topic) and not _UNSPECIFIED_TOPIC.match(topic):
            return "topic"
    return "unscoped"


def is_memory_request(message: str) -> bool:
    return _DIRECT_REQUEST.match(_normalize_request(message)) is not None or bulk_forget_scope(message) is not None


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
