#!/usr/bin/env python3
"""GON pre-publish checks.

Usage:
    python3 gon_checks.py PAGE.html [PAGE2.html ...] [--only ground|voice|chars|visuals] [--base-ref GITREF]

Runs on a GON article (HTML) or a draft (Markdown / plain text) and prints:

  FAIL    must be fixed before anything publishes (non-ASCII characters,
          em or en dashes, voice guide banned phrases).
  REVIEW  a person decides (a regulation's effect stated without intent
          or hedge words; runs of short sentences; a page that never says
          what happens on the ground; a long HTML page with no working
          visual, or one per more than 2,000 words; image alt text that
          reads as a keyword list or is missing).

The on-paper / on-the-ground check comes from the GON Voice Guide v1,
section 2 point 11 and section 6 point 8 (JP, 29 Dec 2026: "this is the
point of GON. To be able to show the difference between 'on paper' and
'on the ground'"). It is a screen, not a judge: it finds candidate
sentences and Claude or JP decides whether each one states an intention
as if it were the outcome.

With --base-ref REF (a git commit), a FAIL the same page already had at REF is
reported as LEGACY and does not fail the run: a pull request is judged on what
it adds, and older problems stay listed for a separate decision.

Exit code 1 if any FAIL, else 0. Standard library only.
"""

import html
import re
import sys
from html.parser import HTMLParser

# ---------------------------------------------------------------- text

BLOCK_TAGS = {"p", "li", "h1", "h2", "h3", "h4", "summary", "figcaption",
              "td", "th", "title", "blockquote", "dd", "dt", "caption"}
SKIP_TAGS = {"script", "style", "code", "pre", "svg"}


class Blocks(HTMLParser):
    """Collects text blocks with their tag, source line, language and zone."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []          # dicts: text, tag, line, lang, zone
        self.stack = []           # open block: [tag, line, parts]
        self.skip = 0
        self.lang = ["en"]
        self.zones = []           # (tag, zone) for details/aside with a class

    def _zone(self):
        for _, z in reversed(self.zones):
            if z:
                return z
        return "body"

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in SKIP_TAGS:
            self.skip += 1
            return
        if tag == "meta" and a.get("name") == "description":
            self.blocks.append(dict(text=a.get("content", ""), tag="meta-description",
                                    line=self.getpos()[0], lang="en", zone="head"))
        lang = a.get("lang")
        self.lang.append(lang[:2] if lang else self.lang[-1])
        if tag in ("details", "aside", "section", "div", "footer", "nav"):
            cls = (a.get("class") or "") + " " + (a.get("data-section") or "")
            zone = ""
            if re.search(r"\bsources?\b", cls):
                zone = "sources"
            elif "enbref" in cls:
                zone = "en-bref"
            elif re.search(r"\bfaq\b", cls):
                zone = "faq"
            elif tag in ("footer", "nav") or re.search(r"gon-author|contact", cls):
                zone = "chrome"
            self.zones.append((tag, zone))
        if tag in BLOCK_TAGS and not self.stack:
            self.stack.append([tag, self.getpos()[0], []])
        elif tag == "br" and self.stack:
            self.stack[-1][2].append(" ")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
            return
        if len(self.lang) > 1:
            self.lang.pop()
        if self.zones and self.zones[-1][0] == tag and tag in ("details", "aside", "section", "div", "footer", "nav"):
            self.zones.pop()
        if self.stack and self.stack[-1][0] == tag:
            t, line, parts = self.stack.pop()
            text = re.sub(r"\s+", " ", "".join(parts)).strip()
            if text:
                self.blocks.append(dict(text=text, tag=t, line=line,
                                        lang=self.lang[-1], zone=self._zone()))

    def handle_data(self, data):
        if self.skip:
            return
        if self.stack:
            self.stack[-1][2].append(data)


def blocks_from_markdown(raw):
    out, buf, start = [], [], 1
    for i, line in enumerate(raw.splitlines() + [""], 1):
        if line.strip():
            if not buf:
                start = i
            buf.append(line.strip())
        elif buf:
            text = " ".join(buf)
            tag = "h" if text.startswith("#") else "p"
            out.append(dict(text=text.lstrip("# "), tag=tag, line=start, lang="en", zone="body"))
            buf = []
    return out


ABBREV = r"(?:e\.g|i\.e|etc|vs|No|Mr|Mrs|Dr|St|bn|m|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"


def sentences(text):
    protected = re.sub(r"\b(" + ABBREV + r")\.", r"\1<DOT>", text)
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[\"'(]?[A-Z\u00c0-\u00dc0-9])", protected)
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]


def words(s):
    return len(re.findall(r"[\w'\u00c0-\u00ff$%-]+", s))


# ---------------------------------------------------------------- rules

BANNED = [
    (r"\bnot just\b", "not just"),
    # "X is not A. It is B." in any tense and with it/that/this/they, also across a dash or a quoted question
    (r"\b(is|was|are|were)\s+(?:not|never)\b[^.!?]{0,80}(?:[.:;?!][\"']?|\s-)\s*(?:it|that|this|they)\s+\1\b", "is not ... it is"),
    (r"\b(?:is|was|are)n't\b[^.!?]{0,80}(?:[.:;?!][\"']?|\s-)\s*(?:it|that|this|they)(?:'s|'re)\b", "isn't ... it's"),
    (r"\bRead that\b", "Read that"),
    (r"\bHere is\b", "Here is"),
    (r"\bLet me\b", "Let me"),
    (r"\bThe lesson:", "The lesson:"),
    (r"\bThe answer:", "The answer:"),
    (r"\bSame [^,.]{1,40}, different\b", "Same ..., different ..."),
    (r"\bin my view\b", "in my view"),
    (r"\bthe mistake I see\b", "the mistake I see"),
    (r"\bIt would be easy to\b", "It would be easy to"),
    (r"\bless about\b.{0,80}\bmore about\b", "less about ... more about"),
    (r"\bplumbing\b", "plumbing"),
    (r"\bon one side\b.{0,200}\bon the other\b", "on one side ... on the other"),
    (r"\bNone of this means\b.{0,160}\bIt means\b", "None of this means ... It means"),
    (r"\band those few know it\b", "and those few know it"),
    (r"\bIn theory\b.{0,250}\bIn practice\b", "In theory ... In practice"),
    (r"\bdid something unusual\b", "did something unusual"),
    # French
    (r"\bn'est pas\b[^.]{0,80}[:.]\s*c'est\b", "ce n'est pas ... c'est"),
    (r"\bne fait pas\b[^.]{0,80}:\s*(?:elle|il)\b", "ne fait pas ... : elle"),
    (r"\bde la poche (?:\u00e0|a) un compte\b", "de la poche a un compte (calque)"),
]

# What a regulation is (subject of a sentence about an authority's decision).
REG = re.compile(
    r"\b(ban|bans|banned|banning|regulation|regulations|regulator|rule|rules|decree|directive|"
    r"law|laws|bill|policy|policies|measure|measures|requirement|mandate|cap|ceiling|"
    r"licen[cs]e|authori[sz]ation|central bank|monetary policy committee|finance law|finance bill|"
    r"BCC|BEAC|BCEAO|COBAC|CIMA|ARTP|ART|ARPCE|ARCEP|ministry|government|deadline|"
    r"interdiction|r\u00e9glementation|r\u00e8glement|d\u00e9cret|loi|mesure|instruction|plafond|"
    r"banque centrale|r\u00e9gulateur|gouvernement)\b", re.I)

# Verbs that describe an effect on people or money, not what the text says.
EFFECT = re.compile(
    r"\b(moves?|moving|pushe?s?|pushing|forc(?:es|ed|ing)|force\s+\w+(?:\s+\w+)?\s+(?:to|onto|into|out)|"
    r"brings?|drives?|shifts?|ends|ended|will end|eliminates?|removes?|stops?|cuts?|kills?|boosts?|"
    r"increases|increased|reduces|reduced|lowers|lowered|raises|protects?|transforms?|channelled|"
    r"turns?|leads? to|goes through|flows? through|takes? .{0,30}\b(?:out|off|away)|puts? an end|wipes? out|"
    r"will (?:feel|lose|gain|move|switch|shift|disappear|have to|keep|stop|start|go|come|bring|push|"
    r"change|end|make|cut|need)|"
    r"fait entrer|fera|feront|pousse|poussera|oblige|obligera|chasse|met fin|supprime|r\u00e9duit|"
    r"augmente|transforme|va (?:faire|pousser|changer|mettre))\b", re.I)

# Words that keep the intention as an intention, or hedge the outcome.
INTENT = re.compile(
    r"\b(aims?|aimed|aiming|intends?|intended|intention|designed to|meant to|supposed to|"
    r"on paper|in principle|officially|if (?:it is |the ban is |the rule is )?(?:applied|enforced)|"
    r"as planned|if .{0,40}works|expects?|expected|likely|unlikely|could|may|might|should|would|"
    r"probably|plans? to|planned|goal|objective|purpose|wants? to|seeks?|hopes?|according to|"
    r"says?|said|claims?|argues?|I think|I would|I'm guessing|as far as I can tell|"
    # purpose: what the authority wants, stated as a purpose
    r"the point of|the reason|so that|in order to|to (?:make|help|encourage|curb|limit|keep|protect|bring)|"
    # what the text says: on paper by nature
    r"requires?|required|has had to|have had to|on the ground|sur le terrain|"
    r"into force|in force|takes effect|becomes illegal|is banned|are banned|remains? allowed|"
    r"entre en vigueur|en vigueur|seront interdits?|resteront autoris\u00e9s?|afin de|pour que|"
    r"vise|visent|viser|objectif|but|entend|devrait|devraient|pourrait|pourraient|"
    r"sur le papier|en principe|si (?:l'interdiction|la mesure|la r\u00e8gle|elle) est appliqu\u00e9e|"
    r"comme pr\u00e9vu|selon|d'apr\u00e8s|cens\u00e9e?s?|pr\u00e9voit|\u00e0 mon sens)\b", re.I)

# Words that show the page looked at what happens in practice.
GROUND = re.compile(
    r"\b(on the ground|in practice|enforce(?:d|ment|s)?|applied|apply in|hardest to apply|"
    r"traders?|shopkeepers?|vendors?|agents?|street|informal|workarounds?|gap between|"
    r"what happens|compliance|field|markets? in|past attempts?|last time|"
    r"sur le terrain|dans les faits|en pratique|application|\u00e9cart|commer\u00e7ants?)\b", re.I)


# ---------------------------------------------------------------- checks

def check(path, only=None):
    raw = open(path, encoding="utf-8", errors="replace").read()
    fails, reviews = [], []
    lines = raw.splitlines()

    if only in (None, "chars"):
        for n, line in enumerate(lines, 1):
            bad = sorted({c for c in line if ord(c) > 127})
            if bad:
                fails.append((n, "non-ASCII character(s): " + " ".join("U+%04X" % ord(c) for c in bad)))
            if re.search(r"&mdash;|&ndash;|&#821[12];|&#x201[34];", line, re.I):
                fails.append((n, "em or en dash entity"))

    if path.lower().endswith((".html", ".htm")):
        p = Blocks()
        p.feed(raw)
        blocks = [b for b in p.blocks if b["zone"] not in ("chrome",)]
    else:
        blocks = blocks_from_markdown(html.unescape(raw))

    if only in (None, "voice"):
        for b in blocks:
            if b["zone"] == "sources":
                continue
            for rx, name in BANNED:
                if re.search(rx, b["text"], re.I if name[0].islower() else 0):
                    fails.append((b["line"], 'voice guide pattern "%s": %s' % (name, short(b["text"], rx))))
            sents = sentences(b["text"])
            run = 0
            for s in sents:
                run = run + 1 if words(s) < 8 else 0
                if run == 3:
                    reviews.append((b["line"], "three short sentences in a row (drumbeat?): " + short(b["text"])))
                    break

    paper_hits, ground_hits, reg_blocks = 0, 0, 0
    fr_reg, fr_ground = False, False
    if only in (None, "ground"):
        for b in blocks:
            if b["zone"] == "sources":
                continue
            has_reg = bool(REG.search(b["text"]))
            if has_reg:
                reg_blocks += 1
            if GROUND.search(b["text"]):
                ground_hits += 1
                if b["lang"] == "fr" or b["zone"] == "en-bref":
                    fr_ground = True
            if has_reg and (b["lang"] == "fr" or b["zone"] == "en-bref"):
                fr_reg = True
            for s in sentences(b["text"]):
                if REG.search(s) and EFFECT.search(s):
                    if INTENT.search(s):
                        paper_hits += 1
                    else:
                        where = {"h1": "HEADLINE", "title": "BROWSER TITLE", "meta-description": "META DESCRIPTION",
                                 "h2": "HEADING", "h3": "HEADING", "h": "HEADING", "summary": "DROP-DOWN TITLE"}.get(b["tag"], "")
                        if b["zone"] == "en-bref":
                            where = "EN BREF"
                        label = (where + ", " if where else "") + b["zone"]
                        reviews.append((b["line"], "on paper or on the ground? (%s) effect stated with no intent or hedge word: \"%s\""
                                        % (label, short(s, EFFECT.pattern))))
        if reg_blocks >= 3 and ground_hits == 0:
            reviews.append((0, "page talks about a regulation in %d places but never about what happens on the ground" % reg_blocks))
        if fr_reg and not fr_ground:
            reviews.append((0, "the French En bref covers a regulation but says nothing about its application sur le terrain"))

    if only in (None, "visuals") and path.lower().endswith((".html", ".htm")):
        reviews.extend(check_visuals(raw, blocks))

    return fails, reviews, dict(reg_blocks=reg_blocks, intent_sentences=paper_hits, ground_blocks=ground_hits)


# ---------------------------------------------------------------- visuals
# GON visuals rule (JP, 29 Dec 2026): every visual carries a number, a date or
# a structure, or it does not go in. A long article with no working visual,
# or with one per more than 2,000 words, goes to review. Header images and
# the author photo are decoration and do not count. Charts are built in HTML
# or SVG so the numbers stay readable by search engines and AI tools; an
# image's alt text says what it shows, not a list of keywords.

CONTAINERS = {"stat-row", "timeline", "saidwas", "score", "flags"}
VK = re.compile(r"^vk-(scorecard|keynums|paper|timeline|chart)$")
STOP = {"a", "an", "the", "of", "to", "in", "on", "at", "is", "are", "was", "were", "and", "or", "for",
        "from", "with", "by", "as", "vs", "versus", "into", "after", "before", "between", "shows",
        "showing", "how", "what", "where", "when", "that", "which", "its", "their", "his", "her"}
VISUAL_MIN_WORDS = 1500
WORDS_PER_VISUAL = 2000
DECOR = re.compile(r"header|author-photo|og-image|logo|favicon", re.I)


class Visuals(HTMLParser):
    """Counts working visuals once each (a figure holding an svg counts once)."""

    VOID = {"img", "br", "hr", "meta", "link", "input", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.count = 0
        self.root = None      # [tag, depth] of the visual we are inside
        self.skip = 0
        self.imgs = []        # (line, src, alt or None)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "head"):
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "img":
            src = a.get("src") or ""
            self.imgs.append((self.getpos()[0], src, a.get("alt")))
            if self.root is None and not DECOR.search(src):
                self.count += 1
            return
        if self.root is not None:
            if tag == self.root[0] and tag not in self.VOID:
                self.root[1] += 1
            return
        cls = set((a.get("class") or "").split())
        if tag in ("figure", "table", "svg") or cls & CONTAINERS or any(VK.match(c) for c in cls):
            self.count += 1
            if tag not in self.VOID:
                self.root = [tag, 1]

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
            return
        if self.root is not None and tag == self.root[0]:
            self.root[1] -= 1
            if self.root[1] == 0:
                self.root = None


def check_visuals(raw, blocks):
    out = []
    words_body = sum(words(b["text"]) for b in blocks
                     if b["zone"] in ("body", "en-bref", "faq") and b["tag"] not in ("title", "meta-description"))
    v = Visuals()
    v.feed(raw)
    for line, src, alt in v.imgs:
        if alt is None:
            out.append((line, "image with no alt text: " + src[:60]))
            continue
        toks = re.findall(r"[A-Za-z0-9'%$-]+", html.unescape(alt))
        if len(toks) >= 7 and sum(t.lower() in STOP for t in toks) <= 1 and ":" not in alt:
            out.append((line, 'alt text reads as a keyword list, say what the image shows: "%s"' % short(alt, None, 110)))
    if words_body >= VISUAL_MIN_WORDS and v.count == 0:
        out.append((0, "%d words and no chart, table, figure or working diagram (visuals rule)" % words_body))
    elif v.count and words_body >= VISUAL_MIN_WORDS and words_body / v.count > WORDS_PER_VISUAL:
        out.append((0, "%d words for %d working visual(s), one per %d words; the rule asks for one per %d at most"
                    % (words_body, v.count, words_body // v.count, WORDS_PER_VISUAL)))
    return out


# ----------------------------------------------------------------

def short(text, rx=None, width=150):
    if rx:
        m = re.search(rx, text, re.I)
        if m:
            a = max(0, m.start() - 50)
            return ("..." if a else "") + text[a:a + width] + ("..." if a + width < len(text) else "")
    return text[:width] + ("..." if len(text) > width else "")


def base_fails(path, ref, only):
    """FAIL messages the same file already had at git ref (line numbers ignored)."""
    import os
    import subprocess
    import tempfile
    try:
        old = subprocess.run(["git", "show", "%s:%s" % (ref, path)], capture_output=True, check=True).stdout
    except Exception:
        return set()          # new file: nothing is legacy
    suffix = os.path.splitext(path)[1] or ".html"
    with tempfile.NamedTemporaryFile("wb", suffix=suffix, delete=False) as t:
        t.write(old)
    try:
        f, _, _ = check(t.name, only)
    finally:
        os.unlink(t.name)
    return {m for _, m in f}


def main(argv):
    only = None
    base_ref = None
    if "--only" in argv:
        i = argv.index("--only")
        only = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if "--base-ref" in argv:
        i = argv.index("--base-ref")
        base_ref = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        print(__doc__)
        return 2
    any_fail = False
    for path in argv:
        fails, reviews, stats = check(path, only)
        legacy = []
        if base_ref:
            old = base_fails(path, base_ref, only)
            legacy = [(l, m) for l, m in fails if m in old]
            fails = [(l, m) for l, m in fails if m not in old]
        print("=" * 78)
        print(path)
        print("regulation mentioned in %(reg_blocks)d blocks; %(intent_sentences)d effect sentences already framed as intent "
              "or hedged; %(ground_blocks)d blocks about what happens on the ground" % stats)
        for line, msg in fails:
            print("  FAIL    line %-5s %s" % (line or "-", msg))
        for line, msg in legacy:
            print("  LEGACY  line %-5s %s" % (line or "-", msg))
        for line, msg in reviews:
            print("  REVIEW  line %-5s %s" % (line or "-", msg))
        if not fails and not reviews and not legacy:
            print("  clean")
        print("  %d FAIL, %d REVIEW" % (len(fails), len(reviews)) + (", %d LEGACY (already in the page before this change)" % len(legacy) if base_ref else ""))
        any_fail = any_fail or bool(fails)
    return 1 if any_fail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
