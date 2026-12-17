"""Read plan and option out of a scheme's name.

AMFI only added separate Plan and Option columns in August 2025. For the ~29,000
schemes that closed before then, the name is the only record, e.g.

    'HDFC Large Cap Fund - Growth Option - Direct Plan'
    'ABN AMRO  Monthly Income Plan-Regular Plan-Monthly Dividend Option'
    'Franklin India Prima Fund Growth'

Method: cut the name into segments at '-', '(', ')', ',' and '/'. A segment made only of
plan/option words ("Growth Option", "Direct Plan") is a *tag*; anything else is part of the
fund's own name. Trailing tag words on a name segment ("... Fund Growth") are peeled off
too, but only when they include a decisive word (growth, idcw, direct...), so that
'MIP II - Savings 5 Plan' keeps its 'Plan'. The tags decide plan and option; what is left
is `fund_name`, the key that P5 uses to pair a direct plan with its regular twin.

The same `normalise_option()` reads AMFI's own Option column, so parsed names can be
scored against AMFI's answer wherever both exist (see `metadata.build`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Words that can appear in a plan/option tag. A segment made only of these is a tag.
TAG_WORDS = {
    "direct", "regular", "plan", "option", "options", "growth", "dividend", "dividends",
    "idcw", "div", "payout", "pay", "out", "reinvestment", "reinvest", "re", "investment",
    "bonus", "income", "distribution", "cum", "capital", "withdrawal", "of", "and", "the",
    "daily", "weekly", "fortnightly", "monthly", "quarterly", "half", "yearly", "halfyearly",
    "annual", "annually", "periodic", "normal", "sweep", "transfer", "facility",
    "institutional", "inst", "super", "retail", "premium", "plus", "a", "b", "c",
    "payment", "default", "flexi", "series", "sub", "unclaimed", "redemption", "nav",
    "appreciation", "auto", "a/c", "plana", "planb", "frequency", "with", "without",
    "cumulative", "gr", "dir", "reg", "wkly", "mthly", "qtly", "r", "opt", "standard",
    "others", "on", "maturity",
}  # fmt: skip
# A peeled suffix must contain one of these, or it stays part of the name.
DECISIVE = {"direct", "regular", "growth", "dividend", "idcw", "bonus", "payout", "reinvestment",
            "reinvest", "institutional", "retail", "cumulative", "withdrawal"}  # fmt: skip

FREQUENCIES = [
    ("half_yearly", r"half\s*-?\s*yearly|semi\s*-?\s*annual"),
    ("fortnightly", r"fortnightly"),
    ("quarterly", r"quarterly|\bqtly\b|\bqtr\b"),
    ("monthly", r"monthly|\bmthly\b|\bmonth\b"),
    ("weekly", r"weekly|\bwkly\b"),
    ("daily", r"daily"),
    ("annual", r"annual(ly)?|yearly"),
    ("periodic", r"periodic"),
]

_SEP = re.compile(r"\s*[-–—(),/_]+\s*|\s{2,}")
_WORD = re.compile(r"[a-z0-9/]+")
_IDCW = re.compile(
    r"\bidcw|\bdividends?\b|\bdiv\b|income\s+(cum\s+)?distribution|capital\s+withdrawal"
)
_PAYOUT = re.compile(r"pay\s*-?\s*out|\bpayment\b")
_REINVEST = re.compile(r"\bre\s*-?\s*invest(ment)?\b|\breinvest(ment)?\b")
_LEGACY = [
    ("super_institutional", r"super\s+inst(itutional)?"),
    ("institutional", r"\binst(itutional)?\b"),
    ("retail", r"\bretail\b"),
    ("premium", r"\bpremium\b"),
]


@dataclass(frozen=True)
class Parsed:
    fund_name: str
    plan: str  # direct | regular
    option: str  # growth | idcw | idcw_payout | idcw_reinvest | bonus | unknown
    idcw_frequency: str | None  # daily ... annual | periodic | None
    legacy_class: str | None  # institutional | super_institutional | retail | premium | None
    tags: str  # the tag words found, for auditing


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _is_tag(words: list[str]) -> bool:
    return bool(words) and all(w in TAG_WORDS for w in words)


def normalise_plan(text: str | None) -> str | None:
    if not text:
        return None
    t = text.lower()
    if "direct" in t:
        return "direct"
    if "regular" in t or t.strip() in {"plan", ""}:
        return "regular"
    return None


def option_group(option: str) -> str:
    """growth | idcw | bonus | unknown: the level that matters for returns (payout and
    reinvestment share one NAV)."""
    return "idcw" if option.startswith("idcw") else option


def normalise_option(text: str | None) -> tuple[str, str | None]:
    """'Monthly IDCW Payout Option' -> ('idcw_payout', 'monthly').

    Works on a scheme name's tags or on AMFI's own Option column."""
    if not text:
        return "unknown", None
    t = text.lower()
    has_idcw = bool(_IDCW.search(t))
    freq = None
    if has_idcw:
        freq = next((name for name, pat in FREQUENCIES if re.search(pat, t)), None)
    if has_idcw:
        payout, reinvest = bool(_PAYOUT.search(t)), bool(_REINVEST.search(t))
        if reinvest and not payout:
            return "idcw_reinvest", freq
        if payout and not reinvest:
            return "idcw_payout", freq
        return "idcw", freq
    if re.search(r"\bbonus\b", t):
        return "bonus", None
    if re.search(r"\bgrowth\b|\bcumulative\b|\bgr\b", t):
        return "growth", None
    return "unknown", None


def parse_name(name: str) -> Parsed:
    """Split a scheme name into the fund's own name and its plan/option tags."""
    name = re.sub(r"\s+", " ", name.replace("\xa0", " ")).strip()
    name = re.sub(r"(?i)\b(idcw)(?=[a-z])", r"\1 ", name)  # 'IDCWOption' -> 'IDCW Option'
    # segment spans between separators
    spans, start = [], 0
    for m in _SEP.finditer(name):
        if m.start() > start:
            spans.append((start, m.start()))
        start = m.end()
    if start < len(name):
        spans.append((start, len(name)))

    keep: list[tuple[int, int]] = []
    tags: list[str] = []
    for a, b in spans:
        seg = name[a:b]
        words = _words(seg)
        if _is_tag(words):
            tags.append(seg)
            continue
        # peel trailing tag words: 'Franklin India Prima Fund Growth' -> name + 'Growth'
        tokens = seg.split(" ")
        cut = len(tokens)
        while cut > 1 and _is_tag(_words(tokens[cut - 1])):
            cut -= 1
        suffix = " ".join(tokens[cut:])
        if suffix and DECISIVE & set(_words(suffix)):
            tags.append(suffix)
            b = a + len(" ".join(tokens[:cut]))
        keep.append((a, b))

    if keep:
        # rebuild from the original text so internal punctuation ('Multi-Cap') survives
        fund_name = name[keep[0][0] : keep[-1][1]]
        # drop tag segments that sat *between* kept ones
        for a, b in spans:
            seg = name[a:b]
            if keep[0][0] < a and b <= keep[-1][1] and seg in tags:
                fund_name = fund_name.replace(seg, "")
        fund_name = re.sub(r"(\s*[-–—(),/]\s*){2,}", " - ", fund_name)
        fund_name = re.sub(r"[\s\-–—(,/]+$", "", fund_name).strip()
        fund_name += ")" * (fund_name.count("(") - fund_name.count(")"))  # '(728 Days' -> ')'
    else:
        fund_name = name

    tag_text = " ".join(tags)
    t = tag_text.lower()
    plan = "direct" if re.search(r"\bdirect\b|\bdir\b", t) else "regular"
    option, freq = normalise_option(tag_text)
    legacy = next((cls for cls, pat in _LEGACY if re.search(pat, t)), None)
    return Parsed(fund_name, plan, option, freq, legacy, tag_text)


__all__ = ["Parsed", "normalise_option", "normalise_plan", "option_group", "parse_name"]
