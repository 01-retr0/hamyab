"""Side-by-side rows and near-match hints. Hints never change the comparison."""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass
class Pair:
    status: str          # common | only_a | only_b
    value_a: str
    value_b: str
    rows_a: list[int]
    rows_b: list[int]

    @property
    def duplicate(self) -> bool:
        return len(self.rows_a) > 1 or len(self.rows_b) > 1


def _index(column):
    found = {}
    for item in column.items:
        if item.key:
            entry = found.setdefault(item.key, (str(item.value), []))
            entry[1].append(item.row)
    return found


def pair_rows(result) -> list[Pair]:
    a, b = _index(result.a), _index(result.b)
    pairs = []
    for key, (value, rows) in a.items():
        if key in b:
            pairs.append(Pair("common", value, b[key][0], rows, b[key][1]))
        else:
            pairs.append(Pair("only_a", value, "", rows, []))
    pairs += [Pair("only_b", "", value, [], rows)
              for key, (value, rows) in b.items() if key not in a]
    return pairs


_SEPARATORS = re.compile(r"[\s\-_/\\.,:]+")


def _tokens(text):
    return frozenset(t for t in _SEPARATORS.split(text.casefold()) if t)


def _wordy(text):
    """Word-based hints are for names and text, not for codes with digits."""
    return not any(c.isdigit() for c in text)


def _reasons(text):
    """Looser forms of a value, strictest first."""
    lower = text.casefold()
    loose = _SEPARATORS.sub("", lower)
    yield "case", lower
    yield "separators", loose
    if _wordy(text):
        yield "words", " ".join(sorted(_tokens(text)))
    yield "zeros", loose.lstrip("0")


def split_words(text):
    """The distinct words of a value, lowercase, in order of appearance."""
    seen = []
    for word in _SEPARATORS.split(text.casefold()):
        if word and word not in seen:
            seen.append(word)
    return seen


def char_diff(a, b):
    """Character-level difference: two lists of (text, changed) parts, one per side."""
    parts_a, parts_b = [], []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        changed = tag != "equal"
        if i2 > i1:
            parts_a.append((a[i1:i2], changed))
        if j2 > j1:
            parts_b.append((b[j1:j2], changed))
    return parts_a, parts_b


@dataclass
class Suggestion:
    a: Pair
    b: Pair
    reason: str  # type | case | separators | words | zeros | partial | typo


def suggest(result, pairs, fuzzy_limit=1500) -> list[Suggestion]:
    keys_a = [k for k in result.a.counts if k not in result.b.counts]
    keys_b = [k for k in result.b.counts if k not in result.a.counts]
    left = list(zip(keys_a, (p for p in pairs if p.status == "only_a")))
    right = list(zip(keys_b, (p for p in pairs if p.status == "only_b")))

    index = {}
    for key, pair in right:
        index.setdefault(("type", key[1]), (key, pair))
        for reason, form in _reasons(key[1]):
            if form:
                index.setdefault((reason, form), (key, pair))

    found, used, rest = [], set(), []
    for key, pair in left:
        for reason, form in [("type", key[1]), *_reasons(key[1])]:
            hit = index.get((reason, form))
            if hit and hit[0] not in used:
                used.add(hit[0])
                found.append(Suggestion(pair, hit[1], reason))
                break
        else:
            rest.append((key, pair))

    # One value holds all the words of the other: "Sayed Mohammad Hashemi" / "Mohammad Hashemi".
    by_word = {}
    for key, pair in right:
        if key not in used and _wordy(key[1]):
            for word in _tokens(key[1]):
                by_word.setdefault(word, []).append((key, pair))
    still = []
    for key, pair in rest:
        words, hit = _tokens(key[1]), None
        if _wordy(key[1]):
            for word in words:
                for other, candidate in by_word.get(word, ()):
                    if other in used:
                        continue
                    small, big = sorted((words, _tokens(other[1])), key=len)
                    if len(small) >= 2 and small < big:
                        hit = (other, candidate)
                        break
                if hit:
                    break
        if hit:
            used.add(hit[0])
            found.append(Suggestion(pair, hit[1], "partial"))
        else:
            still.append((key, pair))
    rest = still

    remaining = [(k, p) for k, p in right if k not in used]
    if len(rest) <= fuzzy_limit and len(remaining) <= fuzzy_limit:
        for key, pair in rest:
            # Short values and codes differ by one character far too often to be a hint.
            if len(key[1]) < 5 or not _wordy(key[1]):
                continue
            matcher = SequenceMatcher(autojunk=False)
            matcher.set_seq2(key[1])
            for other, candidate in remaining:
                if other in used or not _wordy(other[1]) or abs(len(other[1]) - len(key[1])) > 2:
                    continue
                matcher.set_seq1(other[1])
                if matcher.quick_ratio() >= 0.8 and matcher.ratio() >= 0.8:
                    used.add(other)
                    found.append(Suggestion(pair, candidate, "typo"))
                    break
    return found
