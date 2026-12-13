#!/usr/bin/env python3
"""Extract Criminal Code probation terms already written in years.

``від A до B`` stays a range. ``до N`` stays a high end. ``на той самий строк``
copies the nearest earlier duration on the same line. A copied year stays a
year of probation: it is not scaled into months, and it is not stored as
imprisonment, restriction of liberty, or deprivation of rights. A month, a
day, or an hour is not stored as a year. A span that mixes a month with a
year is not stored.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS = ROOT.parent / "source-of-truth"
DEFAULT_SKELETON = ROOT.parent / "skeleton"

CORPUS_COMMIT = "736055ecb1cecf8a1a739a04ae59545ebcbd44fd"
SKELETON_COMMIT = "19efb0127dc0829e390e164e9a661e62ed630a57"
SOURCE_SHA256 = "eb134ee0ddcfbbf2c7dc6dbfc50c2d7ab06377df36506bbe954c23a2fa3d8d61"
NREG = "2341-14"
EDITION_DATE = "2026-11-28"
EXPECTED_ARTICLES = 566
DOKID = 82054
FINAL_LINE = 12366
FINAL_HEADING = "## ПРИКІНЦЕВІ ТА ПЕРЕХІДНІ ПОЛОЖЕННЯ"

HEADING_RE = re.compile(r"^###### Стаття\s+(\d+(?:\s*-\s*\d+)*)\.?\s*(.*)$")
SECTION_RE = re.compile(r"^#{1,5}\s+\S")
PART_RE = re.compile(r"^(\d+)\\\.(?:\s|$)")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")

UNITS = {
    "одного": 1, "однієї": 1, "один": 1, "одна": 1, "одне": 1, "одну": 1,
    "двох": 2, "два": 2, "дві": 2,
    "трьох": 3, "три": 3,
    "чотирьох": 4, "чотири": 4,
    "п'яти": 5, "п'ять": 5,
    "шести": 6, "шість": 6,
    "семи": 7, "сім": 7,
    "восьми": 8, "вісім": 8,
    "дев'яти": 9, "дев'ять": 9,
}
TEENS = {
    "одинадцяти": 11, "одинадцять": 11,
    "дванадцяти": 12, "дванадцять": 12,
    "тринадцяти": 13, "тринадцять": 13,
    "чотирнадцяти": 14, "чотирнадцять": 14,
    "п'ятнадцяти": 15, "п'ятнадцять": 15,
    "шістнадцяти": 16, "шістнадцять": 16,
    "сімнадцяти": 17, "сімнадцять": 17,
    "вісімнадцяти": 18, "вісімнадцять": 18,
    "дев'ятнадцяти": 19, "дев'ятнадцять": 19,
}
TENS = {
    "десяти": 10, "десять": 10,
    "двадцяти": 20, "двадцять": 20,
    "тридцяти": 30, "тридцять": 30,
    "сорока": 40, "сорок": 40,
    "п'ятдесяти": 50, "п'ятидесяти": 50, "п'ятдесят": 50,
    "шістдесяти": 60, "шістдесят": 60,
    "сімдесяти": 70, "сімдесят": 70,
    "вісімдесяти": 80, "вісімдесят": 80,
    "дев'яноста": 90, "дев'яносто": 90,
}
HUNDREDS = {
    "ста": 100, "сто": 100,
    "двохсот": 200, "двісті": 200,
    "трьохсот": 300, "триста": 300,
    "чотирьохсот": 400, "чотириста": 400,
    "п'ятисот": 500, "п'ятсот": 500,
    "шестисот": 600, "шістсот": 600,
    "семисот": 700, "сімсот": 700,
    "восьмисот": 800, "вісімсот": 800,
    "дев'ятисот": 900, "дев'ятсот": 900,
}
THOUSANDS = {"тисячі", "тисяч", "тисяча", "тисячу"}
MILLIONS = {"мільйон", "мільйона", "мільйону", "мільйони", "мільйонів", "мільйоном"}
YEAR_WORDS = {"рік", "роки", "років", "року"}
MONTH_WORDS = {"місяць", "місяці", "місяців", "місяця"}
HOUR_WORDS = {"година", "години", "годин", "годину"}
DAY_WORDS = {"день", "дні", "днів", "дня"}
TIME_UNITS = YEAR_WORDS | MONTH_WORDS | HOUR_WORDS | DAY_WORDS
AGE_WORDS = {"віці", "віком", "віку", "вік"}
MAX_WORDS = 8

ANCHORS = [
    ("life", ("довічним", "позбавленням", "волі")),
    ("life", ("довічного", "позбавлення", "волі")),
    ("life", ("довічне", "позбавлення", "волі")),
    ("life", ("довічна", "позбавлення", "волі")),
    ("imprisonment", ("позбавленням", "волі")),
    ("imprisonment", ("позбавлення", "волі")),
    ("imprisonment", ("позбавленні", "волі")),
    ("imprisonment", ("позбавленню", "волі")),
    ("rights", ("позбавленням", "права")),
    ("rights", ("позбавлення", "права")),
    ("rights", ("позбавленні", "права")),
    ("restriction", ("обмеженням", "волі")),
    ("restriction", ("обмеження", "волі")),
    ("restriction", ("обмеженні", "волі")),
    ("correctional", ("виправними", "роботами")),
    ("correctional", ("виправні", "роботи")),
    ("correctional", ("виправних", "робіт")),
    ("community", ("громадськими", "роботами")),
    ("community", ("громадські", "роботи")),
    ("community", ("громадських", "робіт")),
    ("disciplinary", ("дисциплінарному", "батальйоні")),
    ("disciplinary", ("дисциплінарного", "батальйону")),
    ("disciplinary", ("дисциплінарним", "батальйоном")),
    ("service", ("службовим", "обмеженням")),
    ("service", ("службове", "обмеження")),
    ("service", ("службового", "обмеження")),
    ("probation", ("пробаційним", "наглядом")),
    ("probation", ("пробаційний", "нагляд")),
    ("probation", ("пробаційного", "нагляду")),
    ("arrest", ("арештом",)),
    ("arrest", ("арешт",)),
]
ANCHORS.sort(key=lambda item: len(item[1]), reverse=True)


class ParseError(ValueError):
    pass


def parse_key(raw: str) -> tuple[int, ...]:
    parts = tuple(int(piece) for piece in re.split(r"\s*-\s*", raw) if piece)
    if not parts or len(parts) > 3 or any(part <= 0 for part in parts):
        raise ParseError(f"article key: {raw}")
    return parts


def code_of(key: tuple[int, ...]) -> int:
    a = key[0]
    b = key[1] if len(key) > 1 else 0
    c = key[2] if len(key) > 2 else 0
    if b >= 100 or c >= 100:
        raise ParseError(f"article key does not fit the code: {key}")
    return a * 10000 + b * 100 + c


def article_label(key: tuple[int, ...]) -> str:
    return "-".join(str(part) for part in key)


def soften(line: str) -> str:
    text = (
        line.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u02bc", "'")
        .replace("`", "'")
    )
    text = LINK_RE.sub(r"\1", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\\", "")
    text = text.lower()
    text = re.sub(r"[^0-9a-zа-яіїєґ',\s]", " ", text)
    text = re.sub(r"(?<!\d),|,(?!\d)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def reduced(num: int, den: int) -> tuple[int, int]:
    if den <= 0 or num <= 0:
        return (0, 0)
    divisor = math.gcd(num, den)
    return (num // divisor, den // divisor)


def parse_small(tokens: list[str]) -> int | None:
    if not tokens:
        return 0
    total = 0
    if tokens[0] in HUNDREDS:
        total += HUNDREDS[tokens[0]]
        tokens = tokens[1:]
    if not tokens:
        return total
    if len(tokens) > 2:
        return None
    if len(tokens) == 1:
        word = tokens[0]
        for table in (TEENS, TENS, UNITS):
            if word in table:
                return total + table[word]
        return None
    if tokens[0] in TENS and tokens[1] in UNITS:
        return total + TENS[tokens[0]] + UNITS[tokens[1]]
    return None


def parse_integer(tokens: list[str]) -> int | None:
    millions = [index for index, token in enumerate(tokens) if token in MILLIONS]
    if len(millions) > 1:
        return None
    if len(millions) == 1:
        index = millions[0]
        head, tail = tokens[:index], tokens[index + 1 :]
        multiplier = parse_small(head) if head else 1
        if multiplier is None or multiplier <= 0:
            return None
        rest = parse_integer(tail) if tail else 0
        if rest is None:
            return None
        return multiplier * 1_000_000 + rest
    thousands = [index for index, token in enumerate(tokens) if token in THOUSANDS]
    if len(thousands) > 1:
        return None
    if len(thousands) == 1:
        index = thousands[0]
        head, tail = tokens[:index], tokens[index + 1 :]
        multiplier = parse_small(head) if head else 1
        if multiplier is None or multiplier <= 0:
            return None
        rest = parse_small(tail) if tail else 0
        if rest is None:
            return None
        return multiplier * 1000 + rest
    if not tokens:
        return None
    return parse_small(tokens)


def parse_number(tokens: list[str]) -> tuple[int, int] | None:
    if not tokens:
        return None
    if tokens[0] in {"півтори", "півтора"}:
        if len(tokens) == 1:
            return (3, 2)
        if len(tokens) == 2 and tokens[1] in THOUSANDS:
            return (1500, 1)
        return None
    if len(tokens) == 1 and re.fullmatch(r"\d+", tokens[0]):
        value = int(tokens[0])
        return (value, 1) if value > 0 else None
    core = tokens
    half = False
    if len(tokens) >= 3 and tokens[-2] == "з" and tokens[-1] == "половиною":
        half = True
        core = tokens[:-2]
        if not core:
            return None
    if any(re.search(r"\d", token) for token in core):
        return None
    value = parse_integer(core)
    if value is None or value <= 0:
        return None
    if half:
        return reduced(value * 2 + 1, 2)
    return (value, 1)


def is_stop(token: str) -> bool:
    return token in TIME_UNITS or token in {"до", "від", "на", "строк", "або", "і", "ніж", "як", "за", "чи", "але"}


def read_number(tokens: list[str], start: int) -> tuple[tuple[int, int], int, str] | None:
    best: tuple[tuple[int, int], int, str] | None = None
    limit = min(MAX_WORDS, len(tokens) - start)
    for length in range(1, limit + 1):
        chunk = tokens[start : start + length]
        if any(is_stop(token) for token in chunk):
            break
        frac = parse_number(chunk)
        if frac is not None:
            best = (frac, start + length, " ".join(chunk))
    return best


def unit_of(token: str) -> str | None:
    if token in YEAR_WORDS:
        return "year"
    if token in MONTH_WORDS:
        return "month"
    if token in HOUR_WORDS:
        return "hour"
    if token in DAY_WORDS:
        return "day"
    return None


def read_unit(tokens: list[str], index: int) -> tuple[str | None, int]:
    if index < len(tokens):
        unit = unit_of(tokens[index])
        if unit is not None:
            return unit, index + 1
    return None, index


def skip_fillers(tokens: list[str], index: int) -> int:
    if index < len(tokens) and tokens[index] in {"ніж", "як", "на"}:
        return index + 1
    return index


def finish_one(tokens: list[str], index: int, kind: str) -> tuple[dict, int] | None:
    found = read_number(tokens, index)
    if found is None:
        return None
    frac, cursor, phrase = found
    unit, cursor = read_unit(tokens, cursor)
    if unit is None:
        return None
    if kind == "minimum":
        record = {"kind": "minimum", "low": frac, "lowPhrase": phrase, "unit": unit}
    elif kind == "maximum":
        record = {"kind": "maximum", "high": frac, "highPhrase": phrase, "unit": unit}
    else:
        record = {
            "kind": "fixed",
            "low": frac,
            "high": frac,
            "lowPhrase": phrase,
            "highPhrase": phrase,
            "unit": unit,
        }
    return record, cursor


def finish_range(tokens: list[str], index: int) -> tuple[dict, int] | None:
    low_found = read_number(tokens, index)
    if low_found is None:
        return None
    low, cursor, low_phrase = low_found
    unit1, cursor = read_unit(tokens, cursor)
    if cursor >= len(tokens) or tokens[cursor] != "до":
        return None
    high_found = read_number(tokens, cursor + 1)
    if high_found is None:
        return None
    high, cursor, high_phrase = high_found
    unit2, cursor = read_unit(tokens, cursor)
    if unit2 is None:
        return None
    if unit1 is None:
        unit1 = unit2
    return (
        {
            "kind": "range",
            "low": low,
            "high": high,
            "lowPhrase": low_phrase,
            "highPhrase": high_phrase,
            "unit": unit2,
            "lowUnit": unit1,
            "highUnit": unit2,
        },
        cursor,
    )


def parse_tail(tokens: list[str], index: int) -> tuple[dict, int] | None:
    if index >= len(tokens):
        return None
    if tokens[index : index + 2] in (["не", "більше"], ["не", "більш"]):
        cursor = skip_fillers(tokens, index + 2)
        return finish_one(tokens, cursor, "maximum")
    if tokens[index] in {"понад", "більше", "більшим", "більший"}:
        cursor = skip_fillers(tokens, index + 1)
        return finish_one(tokens, cursor, "minimum")
    if tokens[index] == "до":
        return finish_one(tokens, index + 1, "maximum")
    if tokens[index] == "від":
        return finish_range(tokens, index + 1)
    return finish_one(tokens, index, "fixed")


def try_duration(tokens: list[str], index: int, allow_bare: bool) -> tuple[dict, int] | None:
    if index >= len(tokens):
        return None
    if index > 0 and tokens[index - 1] in AGE_WORDS:
        return None
    if tokens[index : index + 4] in (
        ["на", "той", "самий", "строк"],
        ["на", "той", "же", "строк"],
    ):
        return {"kind": "same"}, index + 4
    if tokens[index : index + 3] == ["на", "певний", "строк"]:
        return {"kind": "unspecified"}, index + 3
    if tokens[index : index + 3] in (
        ["не", "повинен", "перевищувати"],
        ["не", "може", "перевищувати"],
        ["не", "повинна", "перевищувати"],
    ):
        return finish_one(tokens, index + 3, "maximum")
    cursor = index
    prefixed = False
    if tokens[index : index + 2] == ["строком", "на"]:
        cursor = index + 2
        prefixed = True
    elif tokens[index : index + 2] == ["на", "строк"]:
        cursor = index + 2
        prefixed = True
    elif allow_bare and tokens[index] in {"від", "до", "понад", "не", "більше"}:
        prefixed = True
    if not prefixed:
        return None
    return parse_tail(tokens, cursor)


def durations_in(tokens: list[str], start: int, end: int, bare_at: int | None) -> list[tuple[int, dict]]:
    found = []
    index = start
    while index < end:
        allow_bare = bare_at is not None and index == bare_at
        parsed = try_duration(tokens, index, allow_bare)
        if parsed is None or parsed[1] <= index or parsed[1] > end:
            index += 1
            continue
        record, nxt = parsed
        found.append((index, record))
        index = nxt
    return found


def duration_ending_at(tokens: list[str], start: int, end: int) -> tuple[int, dict] | None:
    if end <= start or unit_of(tokens[end - 1]) is None:
        return None
    for index in range(start, end):
        parsed = try_duration(tokens, index, True)
        if parsed is not None and parsed[1] == end:
            return (index, parsed[0])
    return None


def negated_imprisonment(tokens: list[str], start: int) -> bool:
    window = tokens[max(0, start - 4) : start]
    if window and window[-1] == "без":
        return True
    if len(window) >= 3 and window[-3] == "не" and window[-2].startswith("пов'язан") and window[-1] == "з":
        return True
    return False


def find_anchors(tokens: list[str]) -> list[tuple[str, int, int]]:
    found = []
    index = 0
    while index < len(tokens):
        matched = None
        for name, seq in ANCHORS:
            if tuple(tokens[index : index + len(seq)]) == seq:
                matched = (name, index, index + len(seq))
                break
        if matched is None:
            index += 1
            continue
        name, start, end = matched
        if name == "imprisonment" and negated_imprisonment(tokens, start):
            index = end
            continue
        found.append(matched)
        index = end
    return found


def role_of(tokens: list[str]) -> str:
    if "карається" in tokens or "караються" in tokens:
        return "sanction"
    return "rule"


def stamp(measure: str, pos: int, duration: dict) -> dict:
    record = {"measure": measure, "pos": pos, "kind": duration["kind"], "sameTerm": False}
    for field in ("low", "high", "lowPhrase", "highPhrase", "unit", "lowUnit", "highUnit"):
        if field in duration:
            record[field] = duration[field]
    return record


def time_records(tokens: list[str]) -> list[dict]:
    anchors = find_anchors(tokens)
    records = []
    for anchor_index, (name, start, end) in enumerate(anchors):
        region_end = anchors[anchor_index + 1][1] if anchor_index + 1 < len(anchors) else len(tokens)
        region_start = anchors[anchor_index - 1][2] if anchor_index else 0
        if name == "life":
            records.append({"measure": name, "pos": start, "kind": "life", "sameTerm": False})
            continue
        chosen = durations_in(tokens, end, region_end, bare_at=end)
        if not chosen:
            before = duration_ending_at(tokens, region_start, start)
            if before is not None:
                chosen = [before]
        for pos, duration in chosen:
            records.append(stamp(name, pos, duration))
    return resolve_same_term(records)


def snapshot(record: dict) -> dict:
    shot = {"measure": record.get("measure"), "kind": record["kind"]}
    if record["kind"] == "range":
        shot["low"] = (record["low"][0], record["low"][1])
        shot["high"] = (record["high"][0], record["high"][1])
        shot["lowUnit"] = record.get("lowUnit")
        shot["highUnit"] = record.get("highUnit")
    elif record["kind"] == "minimum":
        shot["low"] = (record["low"][0], record["low"][1])
        shot["unit"] = record.get("unit")
    elif record["kind"] in {"maximum", "fixed"}:
        shot["high"] = (record["high"][0], record["high"][1])
        shot["unit"] = record.get("unit")
        if record["kind"] == "fixed":
            shot["low"] = (record["low"][0], record["low"][1])
    return shot


def resolve_same_term(records: list[dict]) -> list[dict]:
    resolved = []
    last = None
    for record in sorted(records, key=lambda item: item["pos"]):
        if record["kind"] == "same":
            if last is None or last["kind"] in {"same", "unspecified", "life"}:
                raise ParseError("той самий строк has no earlier duration on the line")
            copied = dict(record)
            for field in ("kind", "low", "high", "lowPhrase", "highPhrase", "unit", "lowUnit", "highUnit"):
                if field in last:
                    copied[field] = last[field]
            copied["sameTerm"] = True
            copied["antecedent"] = snapshot(last)
            resolved.append(copied)
            last = copied
            continue
        resolved.append(record)
        if record["kind"] != "unspecified":
            last = record
    return resolved


def probation_from_tokens(tokens: list[str], article: dict, line_no: int) -> list[dict]:
    if not any(
        index and tokens[index - 1].startswith("пробаційн") and token.startswith("нагляд")
        for index, token in enumerate(tokens)
    ):
        return []
    role = role_of(tokens)
    found = []
    try:
        parsed = time_records(tokens)
    except ParseError as exc:
        raise ParseError(f"line {line_no} article {article['article']}: {exc}") from exc
    for record in parsed:
        if record["measure"] != "probation":
            continue
        kind = record["kind"]
        if kind == "range":
            if record.get("lowUnit") != "year" or record.get("highUnit") != "year":
                raise ParseError(
                    f"line {line_no}: probation range unit {record.get('lowUnit')} {record.get('highUnit')}"
                )
        elif kind == "maximum":
            if record.get("unit") != "year":
                raise ParseError(f"line {line_no}: probation unit {record.get('unit')}")
        else:
            raise ParseError(f"line {line_no}: probation kind {kind}")
        item = {
            "article": article["article"],
            "key": list(article["key"]),
            "code": article["code"],
            "headingOrdinal": article["headingOrdinal"],
            "part": article["part"],
            "line": line_no,
            "kind": kind,
            "role": role,
            "sameTerm": bool(record["sameTerm"]),
            "excluded": article["excluded"],
            "pos": record["pos"],
            "high": record["high"],
            "highPhrase": record["highPhrase"],
        }
        if kind == "range":
            item["low"] = record["low"]
            item["lowPhrase"] = record["lowPhrase"]
        if record["sameTerm"]:
            item["antecedent"] = export_antecedent(record["antecedent"])
        found.append(item)
    return found
def walk(lines: list[str]) -> dict:
    records: list[dict] = []
    article: dict | None = None
    seen: dict[tuple[int, ...], int] = defaultdict(int)
    headings = 0
    struck = False
    saw_final = False
    for line_no, line in enumerate(lines, 1):
        if line_no == FINAL_LINE:
            if line != FINAL_HEADING:
                raise ParseError(f"final heading moved: {line!r}")
            saw_final = True
        opening = "/\\*" in line
        closing = "\\*/" in line
        if line.lstrip().startswith(">"):
            if closing:
                struck = False
            continue
        heading = HEADING_RE.match(line)
        if heading:
            key = parse_key(heading.group(1))
            headings += 1
            seen[key] += 1
            article = {
                "article": article_label(key),
                "key": key,
                "code": code_of(key),
                "headingOrdinal": seen[key],
                "part": None,
                "excluded": "виключено" in heading.group(2).lower(),
            }
            struck = (struck or opening) and not closing
            continue
        if SECTION_RE.match(line):
            article = None
            struck = (struck or opening) and not closing
            continue
        inside = struck or opening
        struck = (struck or opening) and not closing
        if inside or article is None:
            continue
        part = PART_RE.match(line)
        if part:
            article["part"] = int(part.group(1))
        soft = soften(line)
        if not soft:
            continue
        records.extend(probation_from_tokens(soft.split(), article, line_no))
    if not saw_final:
        raise ParseError("final heading missing")
    if headings != EXPECTED_ARTICLES:
        raise ParseError(f"heading count {headings} != {EXPECTED_ARTICLES}")
    grouped: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for record in records:
        grouped[(record["code"], record["headingOrdinal"])].append(record)
    for group in grouped.values():
        group.sort(key=lambda item: (item["line"], item["pos"]))
        for index, record in enumerate(group, 1):
            record["index"] = index
    return {"records": records, "headings": headings}


def git_head(path: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def skeleton_groups(skeleton: Path) -> dict[int, list[dict]]:
    data = json.loads((skeleton / "data" / "skeleton.json").read_text(encoding="utf-8"))
    act = next(item for item in data["acts"] if item["slug"] == NREG)
    if act["lean"] != "criminal":
        raise ParseError("skeleton lean name changed")
    if len(act["articles"]) != EXPECTED_ARTICLES:
        raise ParseError("skeleton article count changed")
    groups: dict[int, list[dict]] = defaultdict(list)
    for article in act["articles"]:
        groups[article["code"]].append(article)
    return groups


def check_against_skeleton(records: list[dict], groups: dict[int, list[dict]]) -> None:
    for record in records:
        group = groups.get(record["code"])
        if not group:
            raise ParseError(f"line {record['line']}: code {record['code']} is not a criminal-code article")
        ordinal = record["headingOrdinal"]
        if ordinal < 1 or ordinal > len(group):
            raise ParseError(f"line {record['line']}: heading ordinal {ordinal} for {record['code']}")
        article = group[ordinal - 1]
        if article["key"] != record["key"] or article["excluded"] != record["excluded"]:
            raise ParseError(f"line {record['line']}: article {record['article']} does not match the skeleton")


def year_dict(frac: tuple[int, int]) -> dict:
    num, den = frac
    if den <= 0 or num <= 0 or math.gcd(num, den) != 1:
        raise ParseError(f"year is not a positive reduced rational: {frac}")
    return {"num": num, "den": den, "unit": "year"}


def export_antecedent(shot: dict) -> dict:
    out = {"measure": shot["measure"], "kind": shot["kind"]}
    for field in ("low", "high"):
        if field in shot:
            num, den = shot[field]
            out[field] = {"num": num, "den": den}
    if "lowUnit" in shot:
        out["lowUnit"] = shot["lowUnit"]
        out["highUnit"] = shot["highUnit"]
    elif "unit" in shot:
        out["unit"] = shot["unit"]
    return out


def export_record(record: dict) -> dict:
    out = {
        "article": record["article"],
        "key": record["key"],
        "code": record["code"],
        "headingOrdinal": record["headingOrdinal"],
        "part": record["part"],
        "index": record["index"],
        "line": record["line"],
        "kind": record["kind"],
        "role": record["role"],
        "sameTerm": record["sameTerm"],
        "excluded": record["excluded"],
        "high": year_dict(record["high"]),
        "highPhrase": record["highPhrase"],
    }
    if record["kind"] == "range":
        out["low"] = year_dict(record["low"])
        out["lowPhrase"] = record["lowPhrase"]
    if record["sameTerm"]:
        out["antecedent"] = record["antecedent"]
    return out


def counts_of(records: list[dict]) -> dict[str, int]:
    return {
        "range": sum(1 for record in records if record["kind"] == "range"),
        "maximum": sum(1 for record in records if record["kind"] == "maximum"),
        "sameTerm": sum(1 for record in records if record["sameTerm"]),
        "sameRange": sum(1 for record in records if record["sameTerm"] and record["kind"] == "range"),
        "sameMaximum": sum(1 for record in records if record["sameTerm"] and record["kind"] == "maximum"),
        "rule": sum(1 for record in records if record["role"] == "rule"),
        "sanction": sum(1 for record in records if record["role"] == "sanction"),
    }


def signature(record: dict) -> tuple:
    low = record["low"]["num"] if record["kind"] == "range" else None
    antecedent = None
    if record["sameTerm"]:
        shot = record["antecedent"]
        if shot["kind"] in {"range", "fixed"}:
            antecedent = (shot["measure"], shot["kind"], shot["low"]["num"], shot["high"]["num"])
        else:
            antecedent = (shot["measure"], shot["kind"], shot["high"]["num"])
    return (
        record["line"],
        record["article"],
        record["part"],
        record["kind"],
        low,
        record["high"]["num"],
        record["sameTerm"],
        record["role"],
        record.get("lowPhrase"),
        record["highPhrase"],
        antecedent,
    )




EXPECTED = [(1452, '59-1', 4, 'range', 1, 5, False, 'rule', 'одного', "п'яти", None),
 (2985, '101', 2, 'range', 1, 2, False, 'rule', 'одного', 'двох', None),
 (3660, '124', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (3678, '125', 2, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (3696, '126', 2, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (3708, '126-1', None, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (3762, '129', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (3780, '130', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (3825, '132', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (3837, '133', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (3918, '136', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (3969, '139', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4068, '144', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4206, '150', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4254, '151', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4275, '151-2', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4386, '154', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4392, '154', 2, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4644, '159-1', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4650, '159-1', 2, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4656, '159-1', 3, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4758, '163', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4776, '164', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4782, '164', 2, 'range', 2, 3, False, 'sanction', 'двох', 'трьох', None),
 (4797, '165', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4803, '165', 2, 'range', 2, 3, False, 'sanction', 'двох', 'трьох', None),
 (4836, '168', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4881, '171', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4887, '171', 2, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (4893, '171', 3, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (4905, '172', 1, 'maximum', None, 2, True, 'sanction', None, 'двох', ('correctional', 'maximum', 2)),
 (4911, '172', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4923, '173', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (4929, '173', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4941, '174', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (4953, '175', 1, 'maximum', None, 2, True, 'sanction', None, 'двох', ('correctional', 'maximum', 2)),
 (5025, '178', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5037, '179', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5049, '180', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (5055, '180', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5082, '182', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5088, '182', 2, 'range', 3, 5, False, 'sanction', 'трьох', "п'яти", None),
 (5106, '183', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (5124, '184', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (5130, '184', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5148, '185', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (5154, '185', 2, 'range', 3, 5, False, 'sanction', 'трьох', "п'яти", None),
 (5196, '186', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5265, '188-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5316, '190', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5388, '192', 1, 'maximum', None, 2, True, 'sanction', None, 'двох', ('correctional', 'maximum', 2)),
 (5409, '193', 1, 'maximum', None, 2, True, 'sanction', None, 'двох', ('correctional', 'maximum', 2)),
 (5499, '197-1', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (5511, '197-1', 3, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5532, '198', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (5691, '201-2', 1, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (5853, '205-1', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (5964, '209-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6096, '213', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (6408, '232', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6603, '239-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6630, '239-2', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6783, '244', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6813, '246', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6849, '247', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (6861, '248', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6882, '249', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6900, '250', None, 'range', 2, 5, False, 'sanction', 'двох', "п'яти", None),
 (6924, '252', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6942, '253', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (6960, '254', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (7227, '258-2', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7455, '263', 2, 'range', 2, 5, False, 'sanction', 'двох', "п'яти", None),
 (7620, '268', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7725, '271', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (7743, '272', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7791, '275', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7896, '279', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7920, '280', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7944, '281', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (7992, '283', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8010, '284', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (8022, '285', None, 'maximum', None, 2, True, 'sanction', None, 'двох', ('correctional', 'maximum', 2)),
 (8151, '290', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8205, '293', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8235, '295', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8247, '296', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (8277, '297', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8307, '298', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (8343, '298-1', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (8397, '300', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8421, '301', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8454, '301-1', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (8526, '302', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (8715, '309', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (8742, '310', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8760, '311', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8787, '312', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8811, '313', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8931, '319', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (8949, '320', 1, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (8955, '320', 2, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (9051, '322', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9108, '325', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9144, '327', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9393, '338', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9399, '338', 2, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9411, '339', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9423, '340', None, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (9450, '342', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9456, '342', 2, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (9474, '343', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9480, '343', 2, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (9492, '344', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9510, '345', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9540, '345-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9597, '347', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (9615, '347-1', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (9681, '350', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9705, '351', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9711, '351', 2, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (9726, '351-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9738, '351-2', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9750, '352', 1, 'maximum', None, 4, False, 'sanction', None, 'чотирьох', None),
 (9768, '353', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9834, '355', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9858, '356', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9870, '357', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9882, '357', 3, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9894, '358', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9900, '358', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (9912, '358', 4, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9951, '360', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (9990, '361', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10101, '363', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10137, '364', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10173, '364-1', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (10347, '368', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10413, '368-3', 3, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10449, '368-4', 3, 'range', 2, 5, False, 'sanction', 'двох', "п'яти", None),
 (10611, '371', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10668, '374', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10689, '376', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10695, '376', 2, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (10734, '377', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10758, '378', 1, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (10800, '381', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10806, '381', 2, 'maximum', None, 5, False, 'sanction', None, "п'яти", None),
 (10851, '383', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10869, '384', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (10890, '385', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (10905, '386', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (10917, '387', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (10923, '387', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10929, '387', 3, 'range', 3, 5, False, 'sanction', 'трьох', "п'яти", None),
 (10959, '389', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (10965, '389', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (10983, '389-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11037, '390-1', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (11088, '394', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11112, '396', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11127, '397', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11133, '397', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11145, '398', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11169, '399', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11202, '400-1', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (11208, '400-1', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (12006, '435', 1, 'maximum', None, 2, False, 'sanction', None, 'двох', None),
 (12048, '436', None, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (12078, '436-2', 1, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (12282, '444', 2, 'maximum', None, 3, False, 'sanction', None, 'трьох', None),
 (12294, '445', None, 'maximum', None, 2, False, 'sanction', None, 'двох', None)]


def check_corpus(records: list[dict]) -> None:
    counts = counts_of(records)
    if counts != {
        "range": 10,
        "maximum": 162,
        "sameTerm": 5,
        "sameRange": 0,
        "sameMaximum": 5,
        "rule": 2,
        "sanction": 170,
    }:
        raise ParseError(f"counts {counts}")
    got = [signature(record) for record in records]
    if got != EXPECTED:
        for index, (left, right) in enumerate(zip(got, EXPECTED)):
            if left != right:
                raise ParseError(f"record {index} differs\n got {left}\n expected {right}")
        raise ParseError(f"length {len(got)} != {len(EXPECTED)}")
    seen_index: dict[str, list[int]] = defaultdict(list)
    rules = []
    copies = []
    for record in records:
        if record["line"] >= FINAL_LINE:
            raise ParseError("final provisions stayed under the last article")
        if record["line"] in {1449, 1767, 1788, 1797}:
            raise ParseError(f"line {record['line']} is outside the year kernel")
        if record["headingOrdinal"] != 1 or record["excluded"]:
            raise ParseError(f"line {record['line']}: heading {record['headingOrdinal']}")
        if record["code"] != code_of(tuple(record["key"])):
            raise ParseError(f"line {record['line']}: code")
        if record["high"]["unit"] != "year" or record["high"]["den"] != 1:
            raise ParseError(f"line {record['line']}: high {record['high']}")
        if not 2 <= record["high"]["num"] <= 5:
            raise ParseError(f"line {record['line']}: high magnitude {record['high']['num']}")
        if record["kind"] == "range":
            if record["low"]["unit"] != "year" or record["low"]["den"] != 1:
                raise ParseError(f"line {record['line']}: low {record['low']}")
            if not 1 <= record["low"]["num"] <= record["high"]["num"]:
                raise ParseError(f"line {record['line']}: unordered span")
        if record["sameTerm"]:
            shot = record["antecedent"]
            if shot["kind"] == "maximum" and shot.get("unit") != "year":
                raise ParseError(f"line {record['line']}: antecedent unit")
            if shot["kind"] in {"range", "fixed"} and (
                shot.get("lowUnit") != "year" or shot.get("highUnit") != "year"
            ):
                raise ParseError(f"line {record['line']}: antecedent unit")
            copies.append(
                (
                    record["article"],
                    record["part"],
                    record["line"],
                    shot["measure"],
                    record["high"]["num"],
                )
            )
        seen_index[record["article"]].append(record["index"])
        if record["role"] == "rule":
            rules.append(
                (
                    record["article"],
                    record["line"],
                    record["kind"],
                    record["low"]["num"],
                    record["high"]["num"],
                )
            )
    for article, indexes in seen_index.items():
        if indexes != list(range(1, len(indexes) + 1)):
            raise ParseError(f"article {article}: indexes {indexes}")
    if rules != [
        ("59-1", 1452, "range", 1, 5),
        ("101", 2985, "range", 1, 2),
    ]:
        raise ParseError(f"rules {rules}")
    if copies != [
        ("172", 1, 4905, "correctional", 2),
        ("175", 1, 4953, "correctional", 2),
        ("192", 1, 5388, "correctional", 2),
        ("193", 1, 5409, "correctional", 2),
        ("285", None, 8022, "correctional", 2),
    ]:
        raise ParseError(f"copies {copies}")


def lean_bool(value: bool) -> str:
    return "true" if value else "false"


def lean_part(value: int | None) -> str:
    return "0" if value is None else str(value)


def emit_bound(record: dict) -> str:
    fields = [
        f"code := {record['code']}",
        f"headingOrdinal := {record['headingOrdinal']}",
        f"part := {lean_part(record['part'])}",
        f"index := {record['index']}",
        f"line := {record['line']}",
        f"low := {{ num := {record['low']['num']}, den := {record['low']['den']} }}",
        f"high := {{ num := {record['high']['num']}, den := {record['high']['den']} }}",
        f"sameTerm := {lean_bool(record['sameTerm'])}",
        f"excluded := {lean_bool(record['excluded'])}",
    ]
    return "  { " + ", ".join(fields) + " },"


def emit_cap(record: dict) -> str:
    fields = [
        f"code := {record['code']}",
        f"headingOrdinal := {record['headingOrdinal']}",
        f"part := {lean_part(record['part'])}",
        f"index := {record['index']}",
        f"line := {record['line']}",
        f"high := {{ num := {record['high']['num']}, den := {record['high']['den']} }}",
        f"sameTerm := {lean_bool(record['sameTerm'])}",
        f"excluded := {lean_bool(record['excluded'])}",
    ]
    return "  { " + ", ".join(fields) + " },"


def emit_list(name: str, element: str, rows: list[str]) -> list[str]:
    if not rows:
        return [f"def {name} : List {element} := []", ""]
    return [f"def {name} : List {element} := [", *rows, "]", ""]


def emit_lean(data: dict) -> str:
    records = data["records"]
    ranges = [record for record in records if record["kind"] == "range"]
    caps = [record for record in records if record["kind"] == "maximum"]
    counts = data["counts"]
    lines = [
        "import CriminalProbation.Basic",
        "",
        "set_option maxHeartbeats 0",
        "set_option maxRecDepth 20000",
        "",
        "namespace CriminalProbation.Generated",
        "",
        "open CriminalProbation",
        "",
        f"/- Corpus commit `{data['corpusCommit']}`. -/",
        "",
    ]
    lines += emit_list("yearBounds", "YearBound", [emit_bound(record) for record in ranges])
    lines += emit_list("yearCaps", "YearCap", [emit_cap(record) for record in caps])
    lines += [
        "theorem bounds_ok : boundsOk yearBounds = true := by decide",
        "theorem caps_ok : capsOk yearCaps = true := by decide",
        "",
        f"theorem range_count : yearBounds.length = {counts['range']} := rfl",
        f"theorem cap_count : yearCaps.length = {counts['maximum']} := rfl",
        "",
        "theorem copied_range_count :",
        f"    (yearBounds.filter (·.sameTerm)).length = {counts['sameRange']} := by decide",
        "theorem copied_cap_count :",
        f"    (yearCaps.filter (·.sameTerm)).length = {counts['sameMaximum']} := by decide",
        "",
        "theorem general_bands_are_stored :",
        "    yearBounds.any (fun item =>",
        "      decide (item.code = 590100) && decide (item.part = 4) && decide (item.line = 1452) &&",
        "        Year.eq item.low { num := 1, den := 1 } && Year.eq item.high { num := 5, den := 1 } &&",
        "        decide (item.sameTerm = false)) = true ∧",
        "      yearBounds.any (fun item =>",
        "        decide (item.code = 1010000) && decide (item.part = 2) && decide (item.line = 2985) &&",
        "          Year.eq item.low { num := 1, den := 1 } && Year.eq item.high { num := 2, den := 1 } &&",
        "          decide (item.sameTerm = false)) = true := by decide",
        "",
        "end CriminalProbation.Generated",
        "",
    ]
    return "\n".join(lines)


def self_test() -> None:
    def parse(text: str, label: str = "59-1", part: int | None = 4) -> list[dict]:
        key = parse_key(label)
        article = {
            "article": label,
            "key": key,
            "code": code_of(key),
            "headingOrdinal": 1,
            "part": part,
            "excluded": False,
        }
        return probation_from_tokens(soften(text).split(), article, 1)

    general = parse(
        "4\\. Пробаційний нагляд призначається на строк від одного до п’яти років."
    )
    if len(general) != 1 or general[0]["kind"] != "range" or general[0]["role"] != "rule":
        raise ParseError(f"article 59-1 {general}")
    if general[0]["low"] != (1, 1) or general[0]["high"] != (5, 1) or general[0]["sameTerm"]:
        raise ParseError(f"general band {general[0]}")
    if general[0]["lowPhrase"] != "одного" or general[0]["highPhrase"] != "п'яти":
        raise ParseError(f"general phrases {general[0]}")
    minor = parse(
        "2\\. Пробаційний нагляд стосовно неповнолітніх призначається на строк від одного до двох років.",
        "101",
        2,
    )
    if len(minor) != 1 or minor[0]["low"] != (1, 1) or minor[0]["high"] != (2, 1) or minor[0]["role"] != "rule":
        raise ParseError(f"article 101 {minor}")
    if minor[0]["lowPhrase"] != "одного" or minor[0]["highPhrase"] != "двох":
        raise ParseError(f"minor phrases {minor[0]}")
    copied = parse(
        "караються штрафом від двох тисяч до трьох тисяч неоподатковуваних мінімумів доходів громадян "
        "або позбавленням права обіймати певні посади чи займатися певною діяльністю на строк до трьох років, "
        "або виправними роботами на строк до двох років, або пробаційним наглядом на той самий строк.",
        "172",
        1,
    )
    if len(copied) != 1 or not copied[0]["sameTerm"] or copied[0]["high"] != (2, 1):
        raise ParseError(f"correctional copy {copied}")
    if copied[0]["antecedent"]["measure"] != "correctional" or copied[0]["highPhrase"] != "двох":
        raise ParseError(f"copy antecedent {copied[0].get('antecedent')}")
    explicit = parse(
        "карається громадськими роботами на строк від ста п'ятдесяти до двохсот сорока годин "
        "або виправними роботами на строк до одного року, або пробаційним наглядом на строк до двох років, "
        "або обмеженням волі на той самий строк.",
        "125",
        2,
    )
    if len(explicit) != 1 or explicit[0]["sameTerm"] or explicit[0]["kind"] != "maximum" or explicit[0]["high"] != (2, 1):
        raise ParseError(f"explicit maximum {explicit}")
    for phrase in (
        "1\\. Пробаційний нагляд застосовується до неповнолітніх відповідно до статті 59-1 цього Кодексу.",
        "1\\. Покарання у виді пробаційного нагляду полягає в обмеженні прав і свобод засудженого.",
        "7-1) пробаційний нагляд;",
        "Обов'язок використовувати електронний засіб контролю і нагляду встановлюється судом "
        "на строк від одного місяця до одного року.",
        "а-1) два дні пробаційного нагляду;",
        "5) одному дню обмеження волі відповідає один день пробаційного нагляду.",
        "пробаційного нагляду або арешту, якщо вони протягом року з дня відбуття покарання не вчинять нового правопорушення;",
        "пробаційним наглядом віком до п'яти років.",
    ):
        if parse(phrase):
            raise ParseError(f"unexpected term in {phrase}")
    for phrase in (
        "пробаційним наглядом на строк від одного місяця до одного року.",
        "пробаційним наглядом на строк до шести місяців.",
    ):
        try:
            parse(phrase)
        except ParseError:
            continue
        raise ParseError(f"non-year probation term was stored: {phrase}")
    try:
        parse("карається пробаційним наглядом на той самий строк.")
    except ParseError:
        pass
    else:
        raise ParseError("same term without an antecedent was accepted")
    if code_of((59, 1)) != 590100 or code_of((101,)) != 1010000:
        raise ParseError("code_of")


def build(corpus: Path, skeleton: Path) -> dict:
    self_test()
    if git_head(corpus) != CORPUS_COMMIT:
        raise SystemExit("source-of-truth HEAD is not the pinned commit")
    if git_head(skeleton) != SKELETON_COMMIT:
        raise SystemExit("skeleton HEAD is not the pinned commit")
    act = corpus / "acts" / NREG
    source_hash = sha256(act / "source.htm")
    meta = json.loads((act / "meta.json").read_text(encoding="utf-8"))
    if source_hash != SOURCE_SHA256 or meta["sha256"] != SOURCE_SHA256:
        raise SystemExit("Criminal Code source.htm hash does not match the pin")
    if meta["nreg"] != NREG or meta["edition_date"] != EDITION_DATE:
        raise SystemExit("Criminal Code meta.json does not match the pin")
    if meta["dokid"] != DOKID or meta["registration_number"] != "2341-III":
        raise SystemExit("Criminal Code registration does not match the pin")
    if meta["source_filename"] != "d82054.htm":
        raise SystemExit("Criminal Code source filename does not match the pin")
    text_path = act / "text.md"
    parsed = walk(text_path.read_text(encoding="utf-8").splitlines())
    records = [export_record(record) for record in parsed["records"]]
    check_against_skeleton(records, skeleton_groups(skeleton))
    check_corpus(records)
    return {
        "corpusCommit": CORPUS_COMMIT,
        "skeletonCommit": SKELETON_COMMIT,
        "nreg": NREG,
        "editionDate": EDITION_DATE,
        "sourceSha256": SOURCE_SHA256,
        "textSha256": sha256(text_path),
        "articleCount": parsed["headings"],
        "records": records,
        "counts": counts_of(records),
    }


def write_outputs(data: dict) -> None:
    data_path = ROOT / "data" / "probation.json"
    lean_path = ROOT / "CriminalProbation" / "Generated.lean"
    data_path.parent.mkdir(parents=True, exist_ok=True)
    lean_path.parent.mkdir(parents=True, exist_ok=True)
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lean_path.write_text(emit_lean(data), encoding="utf-8")


def main() -> None:
    corpus = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CORPUS
    skeleton = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_SKELETON
    data = build(corpus, skeleton)
    write_outputs(data)
    print(data["counts"])


if __name__ == "__main__":
    main()
