"""Conservative draft-local style checks; no automatic rewriting of author text."""
import re
from hashlib import sha256

NARRATION = 'дословный повтор соседней фразы рассказчика'
VOCATIVE = 'дословный повтор обращения подряд в одной реплике'
RULES = {
    NARRATION: 'Убирай случайные дословные повторы соседних предложений рассказчика. '
               'Сохраняй намеренные повторы, факты, эмоции и реплики.',
    VOCATIVE: 'Не повторяй одно обращение подряд в одной реплике без драматической причины. '
              'Сохраняй титул, тон и намеренное усиление.',
}
_VOCATIVE = re.compile(r'^([—–] )((?:[\w-]+ ){0,2}[\w-]+), \2, (\S.*)$')
_SENTENCES = re.compile(r'([^.!?\n]+[.!?]) (.+)')
_SAMPLES = {
    NARRATION: ('Мирай закрыла дверь. Мирай закрыла дверь. Антон испугался.',
                'Мирай закрыла дверь. Антон испугался.',
                ['— Не уходи! Не уходи!', 'Мирай закрыла дверь. Мирай испугалась.']),
    VOCATIVE: ('— Ваше Величество, Ваше Величество, дверь закрыта.',
               '— Ваше Величество, дверь закрыта.',
               ['— Ваше Величество, дверь закрыта.', '— Антон! Антон! Не уходи!',
                'Ваше Величество, Ваше Величество, дверь закрыта.']),
}


def correction(line, kind):
    """Return one exact candidate correction, or None when uncertain."""
    if kind == VOCATIVE:
        match = _VOCATIVE.fullmatch(line)
        if match:
            start, address, rest = match.groups()
            # Require a recognized honorific, not a random repeated word.
            if address.casefold() in ('ваше величество', 'ваше высочество', 'мой господин', 'моя госпожа'):
                return f'{start}{address}, {rest}'
    elif kind == NARRATION and line and line[0].isupper() and not any(x in line for x in '—–«»"'):
        match = _SENTENCES.fullmatch(line)
        if match:
            sentence, following = match.groups()
            if (sentence.endswith('.') and len(sentence.split()) >= 3
                    and (following == sentence or following.startswith(sentence + ' '))):
                return following
    return None


def fingerprint(line):
    return sha256(line.encode('utf-8')).hexdigest()


def candidates(text):
    for line in text.splitlines():
        for kind in RULES:
            if correction(line, kind) is not None:
                yield kind, fingerprint(line)


def edited_pattern(before, after):
    """Require one precisely corrected line and all other lines unchanged."""
    old, new = before.splitlines(), after.splitlines()
    if len(old) != len(new):
        return None
    changed = [(x,y) for x,y in zip(old,new) if x != y]
    if len(changed) != 1:
        return None
    x,y = changed[0]
    return next(((kind, fingerprint(x)) for kind in RULES if correction(x,kind) == y), None)


def control(kind):
    before, after, counterexamples = _SAMPLES[kind]
    passed = correction(before,kind) == after and all(correction(x,kind) is None for x in counterexamples)
    return dict(baseline=before, with_lesson=after, baseline_hits=1, with_lesson_hits=0,
                passed=passed, counterexamples=counterexamples,
                check='Детерминированная проверка повтора и контрольных примеров. Не оценка качества прозы.')
