"""Find possible downstream dependencies of a proposed scene edit, locally."""

import re
from itertools import chain


_MAX_CHECKED = 200
_MAX_ITEMS = 12
_MAX_QUOTE = 180
_WORD = re.compile(r"[а-яёa-z0-9]+", re.I)
_LINE = re.compile(r"[^\n.!?]+(?:[.!?]+|(?=\n|$))")
_STOP = frozenset("""
    будет были было быть была будет будут такой такая такое после перед
    потом тогда теперь вдруг здесь очень снова только чтобы когда где
    какой какая какие нужно сделать убрать поменять заменить перенести
    сцена сцену сцены глава главы главу часть части текст вместо почему
    который которая которые этого этому этом сказал сказала говорит
    ответил ответила видеть знает знают знал знала still after before
    change scene chapter would should replace remove rewrite move
""".split())
_ENDING = re.compile(r"(иями|ями|ами|ого|ему|ому|ыми|ими|ая|яя|ое|ее|ые|ие|ую|юю|ов|ей|ом|ям|ах|ях|[ауыеяиюео])$")


def _terms(value):
    for match in _WORD.finditer(value.casefold().replace("ё", "е")):
        word = match[0]
        if len(word) < 4 or word in _STOP or word.isdecimal():
            continue
        stem = _ENDING.sub("", word) if len(word) >= 5 else word
        yield stem if len(stem) >= 4 else word


def _facts(part):
    facts = part.get("changes")
    return facts if isinstance(facts, dict) else {}


def _key(label):
    return " ".join(_WORD.findall(label.casefold().replace("ё", "е")))


def _identity(part):
    return {"partId": part["id"], "chapter": part["chapter"], "title": part["title"]}


def _quote(line, anchors):
    line = " ".join(line.split())
    if len(line) <= _MAX_QUOTE:
        return line
    at = next((match.start() for match in _WORD.finditer(line)
               if anchors.intersection(_terms(match[0]))), 0)
    start = min(max(0, at - 35), len(line) - (_MAX_QUOTE - 2))
    stop = start + _MAX_QUOTE - 2
    return ("…" if start else "") + line[start:stop] + ("…" if stop < len(line) else "")


def inspect(current, part_id, change):
    """Review accepted parts after part_id in insertion order; return possible links.

    A blank edit has no hypotheses to test. Exact fact-label matches and lexical
    references are evidence to review, not proof of a narrative inconsistency.
    """
    parts = current["parts"]
    if type(part_id) is not int:
        raise ValueError("Укажите принятую часть.")
    index = next((i for i, part in enumerate(parts) if part["id"] == part_id), None)
    if index is None:
        raise ValueError("Принятая часть не найдена в этом романе.")
    if not isinstance(change, str):
        raise ValueError("Опишите изменение текстом.")
    target = parts[index]
    result = {"target": _identity(target), "items": [], "checked": 0, "truncated": False}
    if not change.strip():
        return result

    proposed = set(_terms(change))
    previous = set(_terms(target["title"] + "\n" + target["text"]))
    for label, fact in current.get("canon", {}).items():
        if isinstance(fact, dict) and fact.get("part_id") == part_id:
            previous.update(_terms(label))
            previous.update(_terms(str(fact.get("value", ""))))
    selected_facts = {
        _key(label): label for label, value in _facts(target).items()
        if proposed.intersection(_terms(f"{label} {value}"))
    }
    known_phrases = set(_key(change).split())
    later = parts[index + 1:index + 1 + _MAX_CHECKED]
    result["checked"] = len(later)
    matches = []

    for offset, part in enumerate(later):
        fact_match = None
        for label, value in _facts(part).items():
            key = _key(label)
            terms = set(_terms(label))
            if key and (key in selected_facts or (terms and terms <= proposed
                                                  and set(key.split()) <= known_phrases)):
                fact_match = f"{label}: {value}"
                break

        best = None
        for line in chain((part["title"],), (m[0] for m in _LINE.finditer(part["text"]))):
            shared = proposed.intersection(_terms(line))
            linked = shared & previous
            if len(shared) < 2 and not any(len(word) >= 5 for word in linked):
                continue
            score = 2 * len(shared) + len(linked)
            if best is None or score > best[0]:
                best = (score, line, shared)

        if fact_match:
            score = 100
            item = {"quote": _quote(fact_match, proposed), "kind": "canon",
                    "reason": "В этой части есть связанный факт. Проверьте, останется ли он верным после правки."}
        elif best:
            score, line, shared = best
            item = {"quote": _quote(line, shared), "kind": "reference",
                    "reason": "Здесь есть слова из описания правки. Проверьте, не опирается ли сцена на прежнюю версию."}
        else:
            continue
        matches.append((score, offset, {**_identity(part), **item}))

    matches.sort(key=lambda hit: (-hit[0], hit[1]))
    result["items"] = [item for _, _, item in matches[:_MAX_ITEMS]]
    result["truncated"] = len(parts) - index - 1 > len(later) or len(matches) > _MAX_ITEMS
    return result
