"""Bible Study — consolidated Streamlit Community Cloud edition.

Run: streamlit run app.py

All Python source is in this file in named sections. Bible/reference data,
styles and original source notices are stored in the adjacent bible_data.zip.
Public visitors use separate temporary session databases, never a shared
personal database.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import hashlib
import zipfile

import streamlit as st

_BUNDLE_SHA256 = 'c2523917b82dce6b97519712cd48fc1e5668e43ed0e21b7175f13e92c0b013bf'
_BUNDLE_FILES = ['EXPLORATION_SOURCES.md', 'SCRIPTURE_SOURCES.md', 'WORD_STUDY_SOURCES.md', 'exploration_data/SOURCES.json', 'exploration_data/coordinates.json', 'exploration_data/geography.json', 'exploration_data/journeys.txt', 'exploration_data/people.txt', 'exploration_data/place_catalog.txt', 'exploration_data/timeline.txt', 'exploration_data/topics.txt', 'scripture/asv.json.gz', 'scripture/bbe.json.gz', 'scripture/darby.json.gz', 'scripture/headings.json.gz', 'scripture/kjv.json.gz', 'scripture/web.json.gz', 'ui_theme.css', 'word_data/BUNDLE.json', 'word_data/SOURCES.json', 'word_data/strongs.sqlite3.gz']


# ===========================================================================
# SESSION RUNTIME
# ===========================================================================
def _section_session_runtime(_modules, _asset_root):
    """Session-scoped guest storage for the public Streamlit application.

Only database files inside a newly generated private temporary directory are
used in public mode. No user-supplied path, cookie, or shared database is used.
"""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    _SESSION_KEY = "_bible_guest_directory"


    def _state():
        # Store modules are also used by CLI tools and standalone unit tests.
        # Avoid invoking Streamlit session state outside a script context.
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        if get_script_run_ctx(suppress_warning=True) is None:
            return None
        return st.session_state


    def start_guest_session():
        state = _state()
        if state is None:
            raise RuntimeError("Public storage requires an active Streamlit session.")
        if _SESSION_KEY not in state:
            state[_SESSION_KEY] = TemporaryDirectory(prefix="bible_guest_")
        return Path(state[_SESSION_KEY].name) / "bible_study.sqlite3"


    def guest_database_path():
        state = _state()
        if state is None or _SESSION_KEY not in state:
            return None
        # The temporary-directory owner is kept in the server's session state,
        # rather than a process-global variable. Its lifetime follows the session.
        return Path(state[_SESSION_KEY].name) / "bible_study.sqlite3"


    def is_guest():
        return guest_database_path() is not None


    def clear_guest_session():
        state = _state()
        if state is None or _SESSION_KEY not in state:
            raise RuntimeError("No guest session is active.")
        owner = state[_SESSION_KEY]
        # Create the new directory first; never fall back to shared local storage.
        replacement = TemporaryDirectory(prefix="bible_guest_")
        try:
            owner.cleanup()
        except OSError:
            replacement.cleanup()
            raise
        for key in list(state):
            del state[key]
        state[_SESSION_KEY] = replacement

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# PERSISTENT STORE
# ===========================================================================
def _section_persistent_store(_modules, _asset_root):
    """Small SQLite-backed persistence for a single-user local Bible Study install.

The public entrypoint establishes a private per-session temporary directory
before opening any database. Outside public sessions, the original local
storage helpers are retained for development and offline recovery.
"""

    import json
    import os
    import sqlite3
    import sys
    from contextlib import closing
    from pathlib import Path
    from typing import Any

    DEFAULT_STATE_ID = "default"


    def default_data_directory() -> Path:
        """One permanent directory per OS user, independent of the app release folder."""
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            configured = os.environ.get("XDG_DATA_HOME")
            base = Path(configured).expanduser() if configured else Path.home() / ".local" / "share"
            if not base.is_absolute():
                base = Path.home() / ".local" / "share"
        return base / "BibleStudy"


    def database_path() -> Path:
        guest_database_path = _modules['session_runtime'].guest_database_path
        guest = guest_database_path()
        if guest is not None:
            return guest
        configured = os.environ.get("BIBLE_STUDY_DB")
        if configured:
            return Path(configured).expanduser()
        return default_data_directory() / "bible_study.sqlite3"


    def _connect() -> sqlite3.Connection:
        path = database_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=10)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS app_state ("
            "state_id TEXT PRIMARY KEY, payload TEXT NOT NULL, "
            "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        return connection


    def load_state() -> dict[str, Any]:
        """Load the saved app state, returning an empty dict for a new install."""
        try:
            with closing(_connect()) as connection:
                row = connection.execute(
                    "SELECT payload FROM app_state WHERE state_id = ?",
                    (DEFAULT_STATE_ID,),
                ).fetchone()
            if not row:
                return {}
            payload = json.loads(row[0])
            return payload if isinstance(payload, dict) else {}
        except (OSError, sqlite3.Error, json.JSONDecodeError):
            return {}


    def save_state(state: dict[str, Any]) -> None:
        """Atomically persist a JSON-compatible app state snapshot."""
        payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        with closing(_connect()) as connection, connection:
            connection.execute(
                "INSERT INTO app_state (state_id, payload, updated_at) "
                "VALUES (?, ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(state_id) DO UPDATE SET "
                "payload = excluded.payload, updated_at = CURRENT_TIMESTAMP "
                "WHERE app_state.payload <> excluded.payload",
                (DEFAULT_STATE_ID, payload),
            )


    def storage_location() -> str:
        return str(database_path().resolve())

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BIBLE CONTENT
# ===========================================================================
def _section_bible_content(_modules, _asset_root):
    """Local, public-domain Scripture and deterministic whole-Bible search."""
    from pathlib import Path
    from functools import lru_cache
    from collections import defaultdict
    import gzip
    import html
    import json
    import re

    DATA_DIR = _asset_root / "scripture"
    CODES = "GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE 2PE 1JN 2JN 3JN JUD REV".split()
    VERSIONS = ("web", "kjv", "asv", "bbe", "darby")
    WORD = re.compile(r"[\w]+(?:[’'][\w]+)*", re.UNICODE)


    class CorpusUnavailable(RuntimeError):
        pass


    @lru_cache(maxsize=3)
    def load_translation(version):
        if version not in VERSIONS:
            raise ValueError("Unknown Bible translation.")
        try:
            with gzip.open(DATA_DIR / f"{version}.json.gz", "rt", encoding="utf-8") as file:
                payload = json.load(file)
            if set(payload["books"]) != set(CODES):
                raise ValueError("Incomplete books")
            return payload
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CorpusUnavailable(f"The local {version.upper()} Bible file is missing or unreadable. Re-extract the complete app ZIP.") from exc


    def local_verses(version, code, chapter, start=None, end=None):
        """Return verses from the exact edition used for search, in verse order."""
        entries = load_translation(version)["books"].get(code, {}).get(str(chapter), {})
        lower = start if start is not None else 1
        upper = end if end is not None else start if start is not None else float("inf")
        return [{"verse": int(n), "text": text}
                for n, text in sorted(entries.items(), key=lambda row: int(row[0]))
                if lower <= int(n) <= upper]


    @lru_cache(maxsize=1)
    def local_headings():
        try:
            with gzip.open(DATA_DIR / "headings.json.gz", "rt", encoding="utf-8") as file:
                return json.load(file)["books"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CorpusUnavailable("Local chapter headings are not available.") from exc


    def tokens(value):
        return tuple(w.group().casefold().replace("’", "'") for w in WORD.finditer(value))


    @lru_cache(maxsize=2)
    def search_index(version):
        """Build a bounded, translation-specific inverted index on first search."""
        rows = []
        postings = defaultdict(set)
        books = load_translation(version)["books"]
        for code in CODES:
            for chapter, verses in sorted(books[code].items(), key=lambda item: int(item[0])):
                for verse, text in sorted(verses.items(), key=lambda item: int(item[0])):
                    i = len(rows)
                    words = tokens(text)
                    rows.append((code, int(chapter), int(verse), text, " " + " ".join(words) + " "))
                    for term in set(words):
                        postings[term].add(i)
        return tuple(rows), dict(postings)


    def search_verses(version, query, mode="All words", book_codes=None):
        """Find verses in canonical order using local cached word postings.

    Search never sends the query or personal data to a service. The first
    search in an edition builds its index; later queries reuse it.
    """
        terms = tokens(query)
        if not terms or len(query) > 180 or len(terms) > 24:
            raise ValueError("Enter up to 24 words (180 characters) to search.")
        if mode not in ("All words", "Exact phrase"):
            raise ValueError("Unsupported search mode.")
        requested = set(book_codes or CODES)
        rows, postings = search_index(version)
        matches = [postings.get(term, set()) for term in set(terms)]
        if any(not ids for ids in matches):
            return []
        matches.sort(key=len)
        candidates = matches[0].copy()
        for ids in matches[1:]:
            candidates.intersection_update(ids)
            if not candidates:
                return []
        phrase = " " + " ".join(terms) + " "
        result = []
        for i in sorted(candidates):
            code, chapter, verse, text, normalized = rows[i]
            if code in requested and (mode != "Exact phrase" or phrase in normalized):
                result.append({"code": code, "chapter": chapter, "verse": verse, "text": text})
        return result


    def highlighted_text(text, query):
        """Return escaped HTML with matched words marked for visibility."""
        desired = set(tokens(query))
        result, previous = [], 0
        for match in WORD.finditer(text):
            result.append(html.escape(text[previous:match.start()]))
            word = html.escape(match.group())
            if match.group().casefold().replace("’", "'") in desired:
                result.append(f"<mark>{word}</mark>")
            else:
                result.append(word)
            previous = match.end()
        result.append(html.escape(text[previous:]))
        return "".join(result)

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BIBLE CATALOG
# ===========================================================================
def _section_bible_catalog(_modules, _asset_root):
    """Canonical book metadata, guided lesson content and reading-plan catalog."""
    import re

    # ---------- Data ----------
    BOOKS = [
        ('Genesis', 50), ('Exodus', 40), ('Leviticus', 27), ('Numbers', 36), ('Deuteronomy', 34),
        ('Joshua', 24), ('Judges', 21), ('Ruth', 4), ('1 Samuel', 31), ('2 Samuel', 24),
        ('1 Kings', 22), ('2 Kings', 25), ('1 Chronicles', 29), ('2 Chronicles', 36), ('Ezra', 10),
        ('Nehemiah', 13), ('Esther', 10), ('Job', 42), ('Psalms', 150), ('Proverbs', 31),
        ('Ecclesiastes', 12), ('Song of Solomon', 8), ('Isaiah', 66), ('Jeremiah', 52),
        ('Lamentations', 5), ('Ezekiel', 48), ('Daniel', 12), ('Hosea', 14), ('Joel', 3), ('Amos', 9),
        ('Obadiah', 1), ('Jonah', 4), ('Micah', 7), ('Nahum', 3), ('Habakkuk', 3), ('Zephaniah', 3),
        ('Haggai', 2), ('Zechariah', 14), ('Malachi', 4), ('Matthew', 28), ('Mark', 16), ('Luke', 24),
        ('John', 21), ('Acts', 28), ('Romans', 16), ('1 Corinthians', 16), ('2 Corinthians', 13),
        ('Galatians', 6), ('Ephesians', 6), ('Philippians', 4), ('Colossians', 4),
        ('1 Thessalonians', 5), ('2 Thessalonians', 3), ('1 Timothy', 6), ('2 Timothy', 4),
        ('Titus', 3), ('Philemon', 1), ('Hebrews', 13), ('James', 5), ('1 Peter', 5), ('2 Peter', 3),
        ('1 John', 5), ('2 John', 1), ('3 John', 1), ('Jude', 1), ('Revelation', 22),
    ]
    GUIDES = [{'title': 'Forgiveness',
      'aliases': ['forgive', 'forgiving'],
      'passage': 'Matthew 18:21-35',
      'meaning': 'Jesus tells a story about someone who receives great mercy but refuses to show mercy '
                 'to another person. The story asks us to consider how the mercy we receive shapes the '
                 'way we treat others.',
      'notes': ['Peter’s question about how often to forgive introduces the parable.',
                'Compare the size of the two debts and the servants’ responses.',
                'Read Matthew 18:15-20 for the preceding teaching on addressing harm within the '
                'community.'],
      'lesson': {'title': 'Practice mercy',
                 'body': 'Reflect on a time you received mercy and how that experience might shape a '
                         'choice you face.',
                 'apply': ['Where do I find forgiveness difficult?',
                           'What could a wise next step look like?']},
      'related': [{'ref': 'Ephesians 4:32',
                   'why': 'Connects forgiving one another with the forgiveness received in Christ.'},
                  {'ref': 'Luke 17:3-4',
                   'why': 'Places forgiveness alongside correction and repentance.'}]},
     {'title': 'God’s care in Psalm 23',
      'aliases': ['psalm 23', 'psalms 23', 'gods care', 'comfort', 'shepherd'],
      'passage': 'Psalms 23',
      'meaning': 'The psalm pictures God as a shepherd who provides and guides. Even when the speaker '
                 'walks through danger, God’s presence gives comfort.',
      'notes': ['Trace the movement from quiet pastures to danger and then to a meal.',
                'Notice when the speaker shifts from talking about God to speaking directly to God.',
                'Compare how the selected translations describe the valley in verse 4.'],
      'lesson': {'title': 'Notice God’s presence',
                 'body': 'Read the psalm slowly and identify one image that speaks to your '
                         'circumstances.',
                 'apply': ['Which picture of care stands out to me?',
                           'What would it look like to express that trust in prayer?']},
      'related': [{'ref': 'John 10:11-18',
                   'why': 'Jesus uses the image of a good shepherd who lays down his life for the '
                          'sheep.'},
                  {'ref': 'Ezekiel 34:11-16',
                   'why': 'God describes seeking and caring for scattered sheep.'}]},
     {'title': 'God’s love',
      'aliases': ['love', 'gods love', 'john 3:16'],
      'passage': 'John 3:16-21',
      'meaning': 'John connects God’s love for the world with the giving of his Son. The passage '
                 'invites people to trust him and describes coming into the light.',
      'notes': ['Read John 3:1-15 for the conversation with Nicodemus.',
                'Follow how the passage moves from love and salvation to the images of light and '
                'darkness.',
                'Compare how the selected translations express belief in verse 16.'],
      'lesson': {'title': 'Respond to God’s love',
                 'body': 'Consider how the passage connects belief with the way a person responds to '
                         'the light.',
                 'apply': ['What does this passage say God does first?',
                           'How might trust shape one decision this week?']},
      'related': [{'ref': 'Romans 5:6-8',
                   'why': 'Paul describes Christ’s death as a demonstration of God’s love.'},
                  {'ref': '1 John 4:7-12',
                   'why': 'Connects God’s love with the call to love one another.'}]}]


    def add_guide(title, aliases, passage, meaning, notes, lesson, body, apply, related):
        GUIDES.append({"title": title, "aliases": aliases.split(", "), "passage": passage,
                       "meaning": meaning, "notes": notes, "lesson": {"title": lesson, "body": body, "apply": apply},
                       "related": [{"ref": r, "why": w} for r, w in related]})


    add_guide("Prayer and fasting", "prayer, pray, praying, fasting, fast, prayer & fasting", "Matthew 6:5-18",
        "Jesus teaches that prayer and fasting are for God, not for impressing people.",
        ["The Lord’s Prayer moves from God’s name and kingdom to daily needs.", "Jesus says “when you fast”, and warns against making a show of it."],
        "Seek God sincerely", "Set aside quiet time to pray honestly. If you fast, take your health into account and ask a doctor if unsure.",
        ["When can I pray without distraction?", "What am I asking God for, and why?"],
        [("Isaiah 58:6-9", "The fasting God values includes justice and care for others."), ("Philippians 4:6-7", "Bring worries to God with thanks.")])
    add_guide("Sexual immorality", "sexual purity, purity, lust, adultery, fornication", "1 Corinthians 6:12-20",
        "Paul teaches that the body belongs to the Lord, and calls believers to flee sexual immorality.",
        ["Paul answers slogans people used to excuse their behaviour.", "The body is described as a temple of the Holy Spirit."],
        "Honor God with your body", "Grace is offered to those who turn to God. Guard what draws you into temptation and seek trusted support.",
        ["What situations should I avoid?", "Who can I talk to honestly?"],
        [("1 Thessalonians 4:3-7", "Connects holiness with self-control."), ("1 John 1:9", "Promises forgiveness to those who confess.")])
    add_guide("Hope", "hopeless, hopeful", "Romans 5:1-11",
        "Christian hope rests on God’s love, and can grow even through hardship.",
        ["Paul links suffering, endurance, character and hope.", "The death of Christ is given as proof of God’s love."],
        "Hold on to hope", "Hope does not deny pain. It trusts that God is still at work.",
        ["Where do I need hope?", "What has God already done that I can remember?"],
        [("Jeremiah 29:10-14", "A promise to a people in exile."), ("Lamentations 3:21-26", "Hope in the middle of grief.")])
    add_guide("Repentance", "repent, repenting, confession", "Psalm 51:1-17",
        "Repentance is turning back to God with honesty about sin and trust in his mercy.",
        ["The heading of the psalm links it to David after his sin with Bathsheba.", "David asks for a clean heart, not only relief from guilt."],
        "Turn around", "Name the wrong, receive mercy, and take a practical step to put things right.",
        ["What do I need to confess?", "Is there someone I should make amends with?"],
        [("Acts 3:19", "Repentance brings refreshing."), ("Luke 15:11-24", "A father welcomes his returning son.")])
    add_guide("Second coming of Jesus", "second coming, return of jesus, return of christ, rapture, end times", "1 Thessalonians 4:13-18",
        "Paul comforts believers with the promise that the Lord will return and the dead in Christ will rise.",
        ["The passage was written to encourage grieving people.", "Christians differ on the order of end-time events."],
        "Be ready", "Live faithfully now rather than trying to work out dates.",
        ["How does Jesus’ return affect my priorities?", "Who needs this comfort?"],
        [("Matthew 24:36-44", "No one knows the day or hour."), ("Acts 1:9-11", "Jesus will return as he was seen to go.")])
    add_guide("Sermon on the Mount", "sermon on mount, beatitudes", "Matthew 5:1-16",
        "Jesus describes the character of people who belong to God’s kingdom. The sermon runs from Matthew 5 to 7.",
        ["The Beatitudes call surprising people blessed.", "Salt and light picture a visible, useful witness."],
        "Live as salt and light", "Choose one quality Jesus names and practise it this week.",
        ["Which Beatitude challenges me most?", "Where can my actions point others to God?"],
        [("Matthew 6:25-34", "Trust God instead of worrying."), ("Matthew 7:24-27", "Build on the rock by doing what Jesus says.")])
    add_guide("Leadership", "leader, leaders, leading", "Mark 10:35-45",
        "Jesus teaches that greatness in his kingdom means serving others.",
        ["James and John ask for places of honor.", "Jesus contrasts his way with rulers who dominate people."],
        "Lead by serving", "Use whatever influence you have for the good of those you lead.",
        ["Whom do I serve through my role?", "Where am I seeking status?"],
        [("1 Peter 5:1-4", "Shepherd willingly, as an example."), ("Exodus 18:17-23", "Share the load with trustworthy people.")])
    add_guide("Faith", "believe, trust", "Hebrews 11:1-6",
        "Faith is confident trust in God, including in what we cannot yet see.",
        ["The chapter goes on to give examples of people who acted on faith."], "Act on trust", "Take one step that shows you trust God.",
        ["Where is trusting God hard for me?"], [("James 2:14-26", "Living faith shows in action."), ("Proverbs 3:5-6", "Trust the Lord with all your heart.")])
    add_guide("Salvation", "saved, grace, born again", "Ephesians 2:1-10",
        "Salvation is God’s gift of grace, received through faith, leading to a life of good works.",
        ["Paul contrasts the old life with new life in Christ."], "Receive the gift", "Give thanks, and let good works flow from grace.",
        ["Am I trying to earn what is given?"], [("John 3:16-17", "God sent his Son to save."), ("Romans 10:9-13", "Call on the name of the Lord.")])
    add_guide("Holy Spirit", "spirit, holy ghost, fruit of the spirit", "Galatians 5:16-26",
        "Life led by the Spirit produces a changed character.",
        ["Paul contrasts works of the flesh with the fruit of the Spirit."], "Walk by the Spirit", "Ask for help to grow in one part of the fruit.",
        ["Which fruit do I most need?"], [("John 14:15-27", "Jesus promises a Helper."), ("Acts 2:1-4", "The Spirit comes at Pentecost.")])
    add_guide("Worry and peace", "worry, anxiety, anxious, peace, fear", "Philippians 4:4-9",
        "Paul encourages bringing concerns to God and filling the mind with what is good.",
        ["Paul wrote this letter while imprisoned."], "Pray about it", "Turn a worry into a prayer. Lasting anxiety also deserves help from a trusted person or professional.",
        ["What can I hand to God today?"], [("Matthew 6:25-34", "God knows our needs."), ("1 Peter 5:7", "Cast your cares on him.")])
    add_guide("Marriage", "husband, wife, family", "Ephesians 5:21-33",
        "Marriage is described in terms of mutual reverence, sacrificial love and respect. Churches differ on how to apply the roles.",
        ["The section opens with submitting to one another.", "It never gives permission for abuse."], "Love sacrificially", "Choose one caring action for your spouse or family.",
        ["How can I show love and respect?"], [("Genesis 2:18-25", "The beginning of marriage."), ("1 Corinthians 13:4-7", "What love looks like.")])
    add_guide("Giving and money", "money, giving, tithe, tithing, wealth", "2 Corinthians 9:6-15",
        "Giving is to be willing and cheerful, not forced.",
        ["Paul is collecting help for believers in need."], "Give with a glad heart", "Plan what you can give honestly and responsibly.",
        ["What shapes how I give?"], [("1 Timothy 6:6-10", "Contentment and the love of money."), ("Malachi 3:8-12", "A call to Israel about tithes.")])
    add_guide("Suffering", "trials, pain, hardship, grief", "James 1:2-12",
        "Trials can produce endurance, and God gives wisdom to those who ask.",
        ["This does not mean that pain itself is good."], "Ask for wisdom", "Be honest with God and let others support you.",
        ["Who can walk with me through this?"], [("Psalm 34:17-19", "God is near the brokenhearted."), ("Romans 8:18-28", "Present suffering and future glory.")])

    # ----- Character and attitudes -----
    add_guide("Patience", "patience, patient, waiting, wait", "James 5:7-11",
        "James encourages patience while waiting for the Lord, using the farmer, the prophets and Job as examples.",
        ["A farmer cannot hurry the rains or the harvest.", "Job’s endurance is paired with a reminder that the Lord is compassionate and merciful."],
        "Wait well", "Choose one situation where you are waiting, and ask God for steadiness instead of hurrying.",
        ["What am I finding hard to wait for?", "How can I use this time well?"],
        [("Psalms 27:13-14", "Waiting on the Lord with courage."), ("Romans 8:22-25", "Hope that waits for what is not yet seen.")])
    add_guide("Anger", "anger, angry, wrath, temper, bitterness", "Ephesians 4:25-32",
        "Paul says anger need not lead to sin, and urges believers to replace bitterness and harsh words with kindness and forgiveness.",
        ["Paul does not say never to feel anger, but warns about what anger can grow into.", "The passage also covers honesty and the way we speak."],
        "Pause before you respond", "When anger rises, pause, name what is behind it and choose a calm response. If anger leads you to harm others, talk to a trusted person or counselor.",
        ["What usually triggers my anger?", "Who do I need to make peace with?"],
        [("Proverbs 15:1-4", "A gentle answer turns away anger."), ("James 1:19-20", "Be quick to listen and slow to speak and to anger.")])
    add_guide("Humility and pride", "humility, humble, pride, proud, arrogance", "Philippians 2:1-11",
        "Paul points to Christ, who gave up status to serve, as the pattern for how believers treat one another.",
        ["Verses 6-11 are often read as an early hymn about Christ.", "Humility here means valuing others, not thinking poorly of yourself."],
        "Put others first", "Look for one way to value someone else’s interests above your own today.",
        ["Where does pride show up in me?", "Whom can I serve quietly?"],
        [("James 4:6-10", "God opposes the proud but gives grace to the humble."), ("Luke 18:9-14", "An honest tax collector is contrasted with a self-righteous man.")])
    add_guide("Gratitude", "gratitude, thankful, thankfulness, thanksgiving, grateful, thanks", "Psalms 100",
        "The psalm calls everyone to worship God with thanksgiving because the Lord is good and faithful.",
        ["The psalm is short and moves from invitation to reasons.", "Verse 3 gives the basis: God made us and we belong to him."],
        "Give thanks", "Write down three things you are thankful for today and thank God for them.",
        ["What have I been taking for granted?", "Who can I thank today?"],
        [("Colossians 3:15-17", "Let thankfulness shape everyday life."), ("Luke 17:11-19", "Only one of ten healed men returned to give thanks.")])
    add_guide("Joy", "joy, rejoice, rejoicing, happiness, happy, glad", "John 15:9-17",
        "Jesus connects remaining in his love and keeping his commands with having complete joy.",
        ["The vine image comes just before this passage, in John 15:1-8.", "Joy is tied here to loving one another."],
        "Stay close to Jesus", "Joy in the Bible is more than a good mood. Notice where you sense it growing from your relationship with God.",
        ["When have I felt deep joy?", "What draws me closer to Jesus?"],
        [("Nehemiah 8:9-12", "The joy of the Lord is described as strength."), ("Psalms 16:5-11", "Joy is found in God’s presence.")])
    add_guide("Wisdom", "wisdom, wise, understanding, discernment", "Proverbs 2:1-11",
        "The writer urges seeking wisdom like treasure, and says the Lord is the source of wisdom and understanding.",
        ["The passage is built on a long ‘if… then’ sentence.", "Wisdom is described as both a gift from God and something to pursue."],
        "Ask and seek", "Choose a decision you face, ask God for wisdom, and seek advice from people you trust.",
        ["Where do I need wisdom right now?", "Who gives me wise counsel?"],
        [("James 3:13-18", "Wisdom from above is shown in good conduct."), ("1 Kings 3:5-14", "Solomon asks God for an understanding heart.")])
    add_guide("Courage", "courage, courageous, brave, bravery, strength, strong, bold, boldness", "Joshua 1:1-9",
        "God tells Joshua to be strong and courageous because he will be with him as he leads Israel into the land.",
        ["Joshua is taking over leadership after the death of Moses.", "Courage here is tied to God’s promise to be present and to following his law."],
        "Take a step", "Name one thing you are afraid of, and one small courageous step toward what is right.",
        ["What is God asking me to do that scares me?", "How does his presence change how I see it?"],
        [("Isaiah 41:10-13", "God promises to strengthen and help his people."), ("2 Timothy 1:6-9", "Timothy is reminded of a spirit of power, love and self-control.")])
    add_guide("Contentment", "contentment, content, greed, covetousness, covet, envy, jealousy, comparison", "Philippians 4:10-13",
        "Paul says he has learned to be content whether he has little or plenty.",
        ["Paul writes from prison.", "Verse 13 about doing all things through Christ comes in the context of contentment, not achievement."],
        "Learn to be content", "Notice where comparison or wanting more steals your peace, and give thanks for what you have.",
        ["What do I envy, and why?", "What do I already have that I can thank God for?"],
        [("Luke 12:13-21", "A warning against greed in the parable of the rich fool."), ("Psalms 73:1-17", "The writer is troubled by envy until he turns to God.")])
    add_guide("Honesty", "honesty, honest, truth, truthfulness, lying, lies, integrity", "Psalms 15",
        "The psalm asks who may live in God’s presence, and answers with people who live honestly, keep their word and treat others fairly.",
        ["The answer is a list of everyday character, not rituals.", "Verse 4 includes keeping a promise even when it costs."],
        "Tell the truth", "Look for one place where you have been less than honest, and take a step to put it right.",
        ["Where am I tempted to shade the truth?", "What would it cost me to be fully honest?"],
        [("Proverbs 12:17-22", "The Lord delights in people who deal truthfully."), ("Matthew 5:33-37", "Let your yes be yes and your no be no.")])
    add_guide("Words and speech", "words, tongue, speech, gossip, slander, speaking, cursing", "James 3:1-12",
        "James says the tongue is small but powerful, and that it needs careful control because it can bless or curse.",
        ["Bits for horses and rudders for ships picture how small things steer big ones.", "James points out the inconsistency of blessing God and cursing people."],
        "Choose your words", "Before you speak today, ask whether it is true, kind and helpful.",
        ["What kind of speech do I fall into most easily?", "Whose words have built me up?"],
        [("Proverbs 18:20-21", "Words carry the power of life and death."), ("Matthew 12:33-37", "Words reveal what is in the heart.")])
    add_guide("Perseverance", "perseverance, persevere, endurance, endure, keep going, dont give up, giving up, finishing", "Hebrews 12:1-13",
        "The writer urges believers to run with endurance, looking to Jesus, and to see hardship as God’s training.",
        ["Chapter 11’s list of faithful people leads into this passage.", "The ‘discipline’ in this passage includes training, like a father guiding a child."],
        "Keep going", "Pick one thing you are tempted to give up on, and take one small step today.",
        ["What is wearing me out?", "What encourages me to keep going?"],
        [("Galatians 6:9-10", "Do not grow weary of doing good."), ("2 Timothy 4:6-8", "Paul looks back on finishing the race.")])

    # ----- Struggles and the inner life -----
    add_guide("Loneliness", "loneliness, lonely, alone, abandoned, isolated", "Psalms 139:1-12",
        "The psalmist says that God knows him fully and is present everywhere, even in the dark.",
        ["The psalm moves from God knowing us, to God being near, to God seeing in darkness."],
        "Reach out", "Tell God honestly how you feel, then reach out to one person. If loneliness feels overwhelming, talk to someone you trust or a professional.",
        ["Who could I contact this week?", "How does knowing God is near change how I feel?"],
        [("Psalms 68:4-6", "God sets the lonely in families."), ("Hebrews 13:5-6", "God promises never to leave or forsake his people.")])
    add_guide("Doubt", "doubt, doubts, doubting, unbelief, questions, skeptic", "John 20:24-31",
        "Thomas refuses to believe until he sees. Jesus meets him, shows him his wounds, and Thomas calls him Lord and God.",
        ["Jesus answers Thomas’s doubt by showing him the evidence.", "John explains in verses 30-31 why he wrote his Gospel."],
        "Bring your questions", "Write down your honest questions, and take them to God and to a thoughtful, trusted believer.",
        ["What am I unsure about?", "Who can I talk through it with?"],
        [("Mark 9:21-27", "A father says, ‘I believe; help my unbelief,’ and Jesus still helps."), ("Matthew 11:2-6", "John the Baptist asks whether Jesus is the one, and Jesus points to what he is doing.")])
    add_guide("Temptation", "temptation, tempted, tempt, resisting temptation, self control, self-control", "Matthew 4:1-11",
        "After his baptism Jesus is tempted in the wilderness, and answers each temptation with Scripture.",
        ["Each time, Jesus replies with words from Deuteronomy.", "The devil also quotes Scripture, so context matters."],
        "Plan your way out", "Think about where you are most easily tempted and plan one practical step to avoid or resist it.",
        ["What situations make me most vulnerable?", "Who can I ask to help me?"],
        [("1 Corinthians 10:12-13", "God provides a way out of temptation."), ("Hebrews 4:14-16", "Jesus understands weakness and offers help.")])
    add_guide("Spiritual warfare", "armor of god, armour of god, spiritual warfare, devil, satan, demons, spiritual battle", "Ephesians 6:10-18",
        "Paul urges believers to stand firm in God’s strength, picturing spiritual resources as a soldier’s armor.",
        ["Paul says the struggle is not against people but against spiritual forces.", "Each piece of armor, such as truth, faith and prayer, pictures a spiritual resource.", "Christians differ on how they understand spiritual warfare."],
        "Stand firm", "Choose one piece of armor, such as truth or prayer, and practise it this week.",
        ["Where do I feel under pressure to give in?", "Which resource do I most neglect?"],
        [("1 Peter 5:8-9", "Be alert and resist, firm in faith."), ("James 4:7-8", "Submit to God, resist the devil and draw near to God.")])
    add_guide("Discouragement", "discouragement, discouraged, depression, depressed, despair, sad, sadness, downcast", "Psalms 42",
        "The psalmist speaks honestly about feeling downcast, talks to his own soul, and chooses to hope in God.",
        ["The psalm moves between longing, memory and hope without hiding the pain.", "Speaking to your own soul is part of how the psalmist copes."],
        "Bring it honestly to God", "Tell God exactly how you feel, and tell a trusted person too. Depression is a real health condition, and seeing a doctor or counselor is wise. If you ever think about harming yourself, contact emergency services or someone you trust right away.",
        ["Who can I be honest with this week?", "What reasons for hope can I remind myself of?"],
        [("1 Kings 19:1-18", "Worn-out Elijah is given food, rest and a gentle word from God."), ("Psalms 13", "A prayer of ‘how long?’ that ends in trust.")])
    add_guide("Guilt and shame", "guilt, shame, condemnation, guilty, ashamed, no condemnation, regret", "Romans 8:1-11",
        "Paul says there is no condemnation for those who are in Christ Jesus, because the Spirit gives life.",
        ["The opening ‘therefore’ draws on the struggle with sin in Romans 7.", "Paul contrasts living by the flesh with living by the Spirit."],
        "Receive forgiveness", "Bring what weighs on you to God, accept forgiveness, and take a step to put right what you can.",
        ["What am I still carrying?", "What would it mean to believe I am forgiven?"],
        [("Psalms 103:8-14", "God removes our sins as far as east is from west."), ("Psalms 32:1-5", "Relief comes from confessing.")])
    add_guide("Freedom from addiction", "addiction, addicted, addictions, bondage, freedom, drunkenness, alcohol, drinking, drugs, habits, stuck", "John 8:31-38",
        "Jesus says that everyone who sins is a slave to sin, and promises that the Son sets people free.",
        ["Freedom is linked to staying in Jesus’ teaching.", "The Bible treats the struggle as real, but not as the last word."],
        "Take a step toward freedom", "Change is rarely done alone. Talk to a trusted person, pastor, doctor or support group about what has a hold on you.",
        ["What has a hold on me?", "Who can I ask to walk with me?"],
        [("Galatians 5:1", "Christ has set us free for freedom."), ("Ephesians 5:15-21", "Be filled with the Spirit rather than drunk with wine.")])
    add_guide("Rest", "rest, sabbath, tired, burnout, weary, exhaustion, resting", "Matthew 11:25-30",
        "Jesus invites tired and burdened people to come to him and find rest, describing himself as gentle and humble.",
        ["A yoke is a farming tool, so Jesus is describing a shared load.", "The invitation follows Jesus’ praise to the Father in verses 25-27."],
        "Receive rest", "Schedule real rest this week and bring your burdens to God. Ongoing exhaustion is worth discussing with a doctor.",
        ["What is wearing me out?", "What would real rest look like for me?"],
        [("Exodus 20:8-11", "The Sabbath command sets aside a regular day of rest."), ("Mark 2:23-28", "Jesus says the Sabbath was made for people.")])

    # ----- Living it out -----
    add_guide("Guidance and God’s will", "guidance, gods will, will of god, direction, decisions, decision, decision making", "Romans 12:1-2",
        "Paul urges believers to offer themselves to God and let their minds be renewed so they can discern what is good and pleasing to him.",
        ["The opening ‘therefore’ connects this to Paul’s teaching about God’s mercy in the earlier chapters.", "Discernment is described as growing from a renewed mind."],
        "Seek direction", "Pray, read Scripture, ask wise people, and take the next faithful step.",
        ["What decision am I facing?", "Who could give me wise counsel?"],
        [("Psalms 119:105", "God’s word is a lamp for the path."), ("Proverbs 11:14", "There is safety in many advisers.")])
    add_guide("Identity in Christ", "identity, new creation, who am i, self worth, self-worth, worth, value, image of god, insecurity, chosen", "1 Peter 2:4-10",
        "Peter calls believers living stones, a chosen people and a royal priesthood who have received mercy.",
        ["Peter uses images that the Old Testament applied to Israel.", "Identity is described as something received, not earned."],
        "Remember who you are", "Choose one truth from this passage and remind yourself of it when you doubt your worth.",
        ["What do I believe about myself, and where did that come from?", "How does God describe me here?"],
        [("Psalms 139:13-18", "People are made with care by God."), ("Genesis 1:26-31", "People are made in God’s image.")])
    add_guide("Loving your neighbor", "neighbor, neighbour, compassion, mercy, kindness, good samaritan, samaritan, serving, service, helping", "Luke 10:25-37",
        "Asked who his neighbor is, Jesus tells of a Samaritan who helps a wounded stranger when others pass by.",
        ["Jews and Samaritans were bitter rivals.", "Jesus turns the question from ‘who is my neighbor?’ to ‘who acted as a neighbor?’"],
        "Show mercy", "Look for someone near you who needs help and do one practical thing.",
        ["Whom do I tend to pass by?", "What is one small act of help I could do?"],
        [("Matthew 25:31-46", "Caring for people in need is linked to serving Christ."), ("1 John 3:16-18", "Love shows itself in action.")])
    add_guide("Justice and the poor", "justice, injustice, poor, the poor, poverty, oppression, social justice, orphans, widows", "Micah 6:6-8",
        "The prophet says God wants justice, kindness and humility more than offerings.",
        ["The passage answers the question of what sacrifice would please God.", "Verse 8 summarizes what God requires: do justice, love kindness and walk humbly."],
        "Act justly", "Find one concrete way to help someone who is being overlooked or treated unfairly.",
        ["Who around me is being treated unfairly?", "What can I do with the influence I have?"],
        [("Amos 5:21-24", "God rejects worship that ignores justice."), ("Proverbs 31:8-9", "Speak up for those who cannot speak for themselves.")])
    add_guide("Work and purpose", "work, working, job, career, calling, purpose, vocation, diligence", "Ecclesiastes 9:7-10",
        "The writer says to enjoy life as God’s gift and to put real effort into whatever work you find to do.",
        ["Ecclesiastes wrestles honestly with the limits and frustrations of work.", "The call to effort is set against the reality that life is short."],
        "Work for God", "Offer your work, however ordinary, to God, and do one task today with full attention and integrity.",
        ["What gives my work meaning?", "How could I work as if for God?"],
        [("Colossians 3:23-24", "Work wholeheartedly, as for the Lord."), ("Genesis 2:15", "Work is part of caring for creation.")])
    add_guide("Parenting", "parenting, parents, parent, children, child, kids, raising children, mothers, fathers", "Deuteronomy 6:4-9",
        "Israel is told to love God fully and to pass this faith on to their children in everyday life.",
        ["Verses 4-5 are known as the Shema.", "Teaching happens in ordinary moments, at home and on the road."],
        "Teach by example", "Find one everyday moment to share your faith or values with a child, and live what you teach.",
        ["What am I modeling for the children around me?", "When do conversations come up naturally?"],
        [("Ephesians 6:1-4", "Children are told to honor parents, and parents not to provoke their children."), ("Mark 10:13-16", "Jesus welcomes children.")])
    add_guide("Friendship", "friend, friends, friendship, companionship", "Ecclesiastes 4:7-12",
        "The writer says two are better than one, because friends help, warm and defend each other.",
        ["The passage begins with a lonely person who works with no one to share the gain.", "The cord of three strands pictures strength in company."],
        "Invest in a friend", "Reach out to someone this week, either to encourage them or to ask for help.",
        ["Who has been a good friend to me?", "Who might need me to reach out?"],
        [("Proverbs 27:17", "Friends sharpen one another."), ("1 Samuel 18:1-4", "Jonathan’s loyal friendship with David.")])
    add_guide("Church and fellowship", "church, fellowship, body of christ, community, congregation", "Acts 2:42-47",
        "The first believers devoted themselves to teaching, shared meals, prayer and caring for those in need.",
        ["This follows the coming of the Spirit at Pentecost earlier in Acts 2.", "They shared with anyone who had need."],
        "Belong and serve", "Consider how you can take part in a community of believers, by attending, serving or encouraging someone.",
        ["What do I gain from being part of a community?", "What could I contribute?"],
        [("1 Corinthians 12:12-27", "The church is pictured as one body with many parts."), ("Hebrews 10:23-25", "Believers are urged to meet and encourage one another.")])
    add_guide("Spiritual gifts", "spiritual gifts, gifts, gifting, talents", "1 Corinthians 12:1-11",
        "Paul teaches that the Spirit gives different gifts to different people for the good of everyone.",
        ["Paul is correcting disorder in the church at Corinth.", "Christians differ on whether all the gifts listed continue today."],
        "Use what you’ve been given", "Ask trusted friends what strengths they see in you, then find a way to serve with them.",
        ["What am I good at that could help others?", "How can I serve without comparing myself?"],
        [("Romans 12:3-8", "Gifts are to be used with humility."), ("1 Peter 4:10-11", "Use your gift to serve others.")])
    add_guide("Sharing your faith", "evangelism, witnessing, witness, sharing your faith, great commission, mission, missions, make disciples, discipleship", "Matthew 28:16-20",
        "Jesus sends his disciples to make disciples of all nations, and promises to be with them always.",
        ["Baptizing and teaching are part of the commission.", "The passage begins with Jesus’ authority and ends with his promise of presence."],
        "Share your story", "Think about how you could share your own story with one person, with kindness and respect.",
        ["Who could I encourage in their faith?", "What would I want to say in a few sentences?"],
        [("Acts 1:6-8", "The disciples are promised the Spirit’s power to be witnesses."), ("1 Peter 3:13-17", "Give an answer with gentleness and respect.")])

    # ----- Core beliefs and practices -----
    add_guide("The Lord’s Prayer", "lords prayer, our father, teach us to pray", "Luke 11:1-13",
        "The disciples ask Jesus to teach them to pray. He gives a short prayer, then encourages persistence and trust that God gives good gifts.",
        ["Matthew 6:9-13 gives a longer version of the prayer.", "The prayer moves from God’s name and kingdom to daily bread, forgiveness and protection.", "The story of the friend at midnight encourages bold persistence."],
        "Pray it slowly", "Pray the Lord’s Prayer slowly, pausing at each line to add your own words.",
        ["Which line do I find hardest to pray?", "What would I add in my own words?"],
        [("Matthew 6:9-13", "The version in the Sermon on the Mount."), ("Luke 18:1-8", "A persistent widow shows why to keep praying.")])
    add_guide("The Ten Commandments", "ten commandments, 10 commandments, commandments, the law, law, obedience, obey", "Exodus 20:1-17",
        "God gives Israel ten commands that begin with who God is and set out how to love God and others.",
        ["The commandments open by reminding Israel that God rescued them from Egypt.", "The first set concern God and the later ones concern relationships with people.", "Traditions number the commandments differently."],
        "Love God and others", "Read the commands slowly, then ask which one you most need to take seriously.",
        ["Which commandment do I overlook most?", "How do these point to loving God and people?"],
        [("Matthew 22:34-40", "Jesus sums up the law as loving God and neighbor."), ("Romans 13:8-10", "Love fulfills the law.")])
    add_guide("Creation", "creation, creator, genesis, beginning, origins, in the beginning, nature, creation story", "Genesis 1:1-31",
        "The chapter presents God as the creator of everything, who calls creation good and makes people in his image.",
        ["The refrain ‘and God saw that it was good’ repeats through the chapter.", "Christians differ on how to read Genesis 1, such as literal days, long ages or a literary framework."],
        "Notice the Creator", "Spend time outside or look at something in nature, and thank God for it.",
        ["What does this chapter say about God?", "What does it say about people?"],
        [("Psalms 19:1-6", "The heavens declare God’s glory."), ("Colossians 1:15-17", "All things were made through Christ.")])
    add_guide("Baptism", "baptism, baptize, baptized, baptizing, baptise, baptised", "Romans 6:1-14",
        "Paul describes baptism as sharing in Christ’s death and resurrection, so that believers live a new life.",
        ["Paul is answering whether grace gives permission to sin.", "Verse 4 speaks of being buried with Christ and raised to walk in new life.", "Churches differ on how and when baptism is practised."],
        "Live the new life", "Remember what baptism points to, and choose one way to live out your new life in Christ.",
        ["What does baptism mean to me?", "What does new life look like day to day?"],
        [("Matthew 28:16-20", "Jesus tells his disciples to baptize and teach."), ("Acts 2:37-41", "Many are baptized after Peter’s sermon at Pentecost.")])
    add_guide("The Lord’s Supper", "communion, lords supper, eucharist, last supper, holy communion", "Luke 22:14-23",
        "At his last meal before his death, Jesus gives the bread and cup new meaning, pointing to his body and a new covenant.",
        ["The meal took place at Passover.", "Churches differ in how they understand and practise it, and what they call it."],
        "Remember Jesus", "Take a few minutes to reflect on what Jesus gave, and give thanks.",
        ["What does remembering Jesus mean to me?", "Is there anyone I need to be reconciled with first?"],
        [("1 Corinthians 11:23-29", "Paul passes on the tradition and urges care in how it is shared."), ("John 6:47-58", "Jesus calls himself the bread of life, which traditions read differently.")])
    add_guide("The cross", "cross, crucifixion, good friday, death of jesus, atonement", "Mark 15:21-39",
        "Mark describes how Jesus is crucified and dies, and how a Roman centurion declares him the Son of God.",
        ["Mark records darkness over the land and the tearing of the temple curtain.", "Churches describe the meaning of the cross in different ways."],
        "Remember the cost", "Read the account slowly, and thank God for what Jesus went through.",
        ["What stands out about how Jesus faced suffering?", "What does the cross say about God’s love?"],
        [("Isaiah 53:3-6", "A prophecy of a suffering servant who bears others’ sins."), ("1 Peter 2:21-25", "Christ’s suffering is described as an example and a healing.")])
    add_guide("The resurrection", "resurrection, easter, risen, empty tomb, he is risen, jesus rose", "Luke 24:1-12",
        "Women find the tomb empty and are told that Jesus has risen. They report it to the disciples, who struggle to believe.",
        ["The women are the first witnesses.", "The angels remind them what Jesus had told them earlier."],
        "Live in hope", "Reflect on what the resurrection means for your hopes and fears.",
        ["What would change if Jesus did rise?", "Where do I need resurrection hope?"],
        [("1 Corinthians 15:1-11", "Paul lists witnesses of the risen Christ."), ("1 Peter 1:3-9", "The resurrection gives a living hope.")])
    add_guide("Christmas", "christmas, birth of jesus, nativity, advent, incarnation, bethlehem", "Luke 2:1-20",
        "Jesus is born in Bethlehem, angels announce good news to shepherds, and the shepherds go to see him.",
        ["Luke places the birth in history, naming Caesar Augustus and Quirinius.", "The first announcement goes to shepherds, ordinary working people."],
        "Welcome the good news", "Slow down this season to read the story, and thank God for sending Jesus.",
        ["What does it mean that God came as a child?", "Who could I share this story with?"],
        [("Matthew 1:18-25", "Joseph’s account of the birth."), ("John 1:1-14", "The Word became flesh and lived among us.")])
    add_guide("Heaven and eternal life", "heaven, eternal life, afterlife, death, dying, life after death, new heaven, new earth", "Revelation 21:1-7",
        "John sees a new heaven and earth where God lives with his people and wipes away every tear.",
        ["Revelation uses symbolic imagery.", "The focus is on God living with people, and Christians differ on details of the afterlife."],
        "Hold on to the promise", "Let this promise comfort you, especially if you are grieving, and consider who might need it too.",
        ["What comfort does this passage give?", "Who needs this hope?"],
        [("John 14:1-7", "Jesus promises a place for his followers."), ("1 Corinthians 15:50-58", "The perishable will be raised imperishable.")])


    # ----- Everyday life and relationships -----
    add_guide("Dating and relationships", "dating, boyfriend, girlfriend, relationship, relationships, singleness, single, engagement",
        "1 Corinthians 13:4-7",
        "Healthy relationships are marked by patient, truthful love rather than selfishness or control.",
        ["Love describes conduct, not merely a feeling.", "Dating should include wisdom, boundaries and concern for each other's well-being."],
        "Choose healthy love", "Look for a relationship that encourages faithfulness, honesty and mutual respect.",
        ["What boundaries would protect both of us?", "Do we bring out the best in one another?"],
        [("2 Corinthians 6:14", "Paul encourages believers to consider spiritual unity."), ("Philippians 2:3-4", "Look to the interests of others, not only yourself.")])
    add_guide("Conflict and reconciliation", "conflict, reconciliation, reconcile, disagreement, arguments, fight, offense, offended",
        "Matthew 5:23-24",
        "Jesus teaches that worship is connected with repairing relationships and seeking peace.",
        ["Address the harm rather than hiding behind appearances.", "Reconciliation may require accountability and, in abusive situations, safe support."],
        "Pursue peace wisely", "Take an honest first step toward repair while protecting people from harm.",
        ["What happened, and what part am I responsible for?", "What next step is safe and reasonable?"],
        [("Romans 12:18", "Live at peace with others as far as it depends on you."), ("Colossians 3:13", "Forgive as the Lord has forgiven you.")])
    add_guide("Boundaries", "boundaries, boundary, saying no, limits, consent, people pleasing",
        "Galatians 6:2-5",
        "Scripture calls believers to carry one another's burdens while also taking responsibility for their own lives.",
        ["Healthy community includes both support and personal responsibility.", "A boundary makes a request or limit clear; it does not control another person."],
        "Set a loving limit", "Name a limit clearly and kindly, and choose a response you can sustain.",
        ["What am I responsible for?", "What is outside my responsibility?"],
        [("Matthew 10:14", "Jesus gives disciples freedom to move on in some situations."), ("Ephesians 4:15", "Speak truth in love.")])
    add_guide("Family", "family, relatives, parents, children, siblings, inlaws, extended family",
        "Joshua 24:15",
        "Joshua calls families to make a deliberate decision about whom they will serve.",
        ["Faith can shape family identity and daily choices.", "Family disagreements require patience, wisdom and respect."],
        "Love your household", "Choose one practical act of care or faith for someone in your family.",
        ["How can I serve my family?", "What conversation needs patience?"],
        [("Deuteronomy 6:4-9", "Teach faith in ordinary family life."), ("Colossians 3:18-21", "Relationships in a household should be marked by mutual care.")])
    add_guide("Marriage communication", "marriage communication, communication, listening, conversation, communication in marriage",
        "James 1:19",
        "Listening carefully and speaking slowly can help couples understand and respond rather than react.",
        ["This principle applies during ordinary and difficult conversations.", "Seek professional help if conflict becomes unsafe or controlling."],
        "Listen before replying", "Choose a calm time and repeat back what you heard before giving your response.",
        ["What am I trying to understand?", "How can I speak so the other person feels heard?"],
        [("Proverbs 15:1", "A gentle answer turns away anger."), ("Ephesians 4:29", "Let speech build others up.")])
    add_guide("Care for the elderly", "elderly, aging, old age, senior, grandparents, caregivers",
        "Leviticus 19:32",
        "People are instructed to honor and respect older adults.",
        ["Care is both practical and relational.", "Serving an elderly person may also involve respecting their wishes and dignity."],
        "Honor and help", "Ask an older person what kind of help or attention would be meaningful.",
        ["Who needs practical support?", "How can I listen and show respect?"],
        [("1 Timothy 5:8", "Families are called to care for their own."), ("Psalm 71:18", "Ask God to help people continue to testify of his faithfulness.")])
    add_guide("Singleness", "singleness, single, unmarried, celibacy",
        "1 Corinthians 7:32-35",
        "Paul describes singleness as an opportunity to devote attention to the Lord while acknowledging real human needs.",
        ["The Bible neither treats marriage as a prerequisite for faith nor as an achievement every person must pursue.", "Paul's advice depends on different circumstances and gifts."],
        "Live faithfully and fully", "Use this season for growth, service and meaningful relationships.",
        ["What is good about this season?", "Where might God be calling me to serve?"],
        [("Isaiah 56:3-5", "God gives belonging beyond the old family structures."), ("Matthew 19:10-12", "Jesus discusses singleness with care and nuance.")])
    add_guide("Divorce and separation", "divorce, separated, separation, remarriage, broken marriage",
        "Malachi 2:13-16",
        "Scripture treats marriage covenant seriously and takes the pain of broken relationships seriously too.",
        ["Believers differ on applications of divorce teaching.", "Safety is essential if abuse or danger is present."],
        "Seek truth and safety", "Talk with wise, trusted counselors and prioritize the safety of everyone involved.",
        ["What is the full context?", "Who can offer wise, safe counsel?"],
        [("Matthew 19:3-9", "Jesus discusses marriage, covenant and divorce."), ("Psalm 34:18", "God is near the brokenhearted.")])

    # ----- Health and difficult emotions -----
    add_guide("Fear", "fear, afraid, fright, scared, terror",
        "Isaiah 41:10",
        "God calls his people to courage because he promises his presence and strength.",
        ["Fear can be a signal that needs wisdom and support.", "God's presence does not mean denying danger or a health concern."],
        "Trust in small steps", "Name the fear, seek wise help and take the next safe step.",
        ["What am I afraid of?", "What evidence points to hope?"],
        [("Psalm 56:3-4", "Trust God even while afraid."), ("2 Timothy 1:7", "God gives power, love and self-control.")])
    add_guide("Anxiety", "panic, panic attack, anxious, anxiety, stress, overwhelmed",
        "Philippians 4:6-7",
        "Paul invites people to replace worry with prayer, thanksgiving and trust.",
        ["Prayer and emotional support can work together.", "Seek urgent help if anxiety is causing you to consider harming yourself or others."],
        "Bring worries to God", "Write down the concern, pray, breathe slowly and seek support if needed.",
        ["What is in my control?", "Who can help carry this with me?"],
        [("Psalm 94:18-19", "God's care brings comfort to a worried mind."), ("Matthew 11:28-30", "Jesus invites the burdened to come to him.")])
    add_guide("Grief", "grief, grieving, mourning, loss, bereavement, death",
        "John 11:32-36",
        "Jesus meets mourning people with compassion and even weeps beside them.",
        ["Grief is not a failure of faith.", "The pace and shape of grief vary widely."],
        "Mourn honestly", "Allow grief to be present, remember the loved one and seek a safe community.",
        ["What do I miss most?", "Who can sit with me without rushing me?"],
        [("Psalm 23", "God is near in the valley."), ("Revelation 21:4", "God will wipe away every tear.")])
    add_guide("Trauma", "trauma, traumatic, flashback, ptsd, abuse, survivor",
        "Psalm 147:3",
        "God heals the brokenhearted and binds wounds.",
        ["Trauma is a response to overwhelming harm, not a personal weakness.", "Professional trauma-informed care may be important."],
        "Protect and heal", "Create safety, reduce pressure and get help from someone equipped to support recovery.",
        ["What makes me feel safe?", "Who is trustworthy and safe to involve?"],
        [("Psalm 34:18", "God is near the brokenhearted."), ("Isaiah 61:1-3", "God brings comfort and restoration.")])
    add_guide("Body and health", "health, body, illness, sick, sickness, disease, healing",
        "Psalm 103:1-5",
        "The psalm thanks God for forgiveness and restoration while acknowledging human frailty.",
        ["Faith, treatment and wise care are not enemies.", "Prayer does not replace medical attention or emergency care."],
        "Care for body and soul", "Pray, accept support and take medically appropriate steps.",
        ["What care do I need?", "Who can help me access it?"],
        [("James 5:14-16", "The community is encouraged to pray and support those who are ill."), ("Luke 10:34", "A Samaritan uses practical care for an injured person.")])
    add_guide("Sleep", "sleep, insomnia, restlessness, sleep problems",
        "Psalm 4:8",
        "The psalmist rests in safety because he trusts God.",
        ["Regular routines and appropriate help can support sleep.", "Persistent sleep problems can have medical causes."],
        "Prepare for rest", "Create a simple, calm evening routine and seek care if sleep problems continue.",
        ["What is disrupting rest?", "What simple habit can support it?"],
        [("Matthew 11:28", "Jesus invites the weary to come to him."), ("Psalm 127:2", "God cares for his people even while they sleep.")])
    add_guide("Overthinking", "overthinking, rumination, indecision, decisions, worry loop",
        "Matthew 6:34",
        "Jesus encourages attention to today's needs rather than letting tomorrow's worries control us.",
        ["This is not a call to ignore planning.", "A trusted voice can help move rumination into action."],
        "Bring the thought to a point", "Write the concern, decide what needs action today and set the rest aside.",
        ["What can I do today?", "What do I need to stop trying to control?"],
        [("Isaiah 26:3", "God gives peace to a mind stayed on him."), ("Proverbs 16:9", "People plan, but God directs.")])

    # ----- Character, work and stewardship -----
    add_guide("Self-control", "self control, self-control, discipline, restraint, impulse",
        "Proverbs 25:28",
        "A person who lacks restraint is compared with a city with broken defenses.",
        ["Self-control grows through habits, support and wise limits.", "Repeated struggles may need practical or professional support."],
        "Build a wise defense", "Choose one clear boundary and a person or practice that helps you keep it.",
        ["What situation reduces my control?", "What structure would help?"],
        [("Galatians 5:22-23", "Self-control is part of the fruit of the Spirit."), ("1 Corinthians 9:24-27", "Train for lasting goals.")])
    add_guide("Procrastination", "procrastination, lazy, laziness, delay, discipline",
        "Proverbs 6:6-11",
        "Wisdom uses the example of an ant to encourage steady preparation and work.",
        ["Sometimes delay comes from fear or overwhelm, not laziness.", "Small starts can create momentum."],
        "Take the next small step", "Name one action that takes ten minutes and begin.",
        ["What am I avoiding?", "What would a small first step look like?"],
        [("Ecclesiastes 9:10", "Put effort into whatever your hands find to do."), ("Colossians 3:23", "Work wholeheartedly as for the Lord.")])
    add_guide("Success and achievement", "success, achievement, ambition, goals, ambition goals",
        "Psalm 127:1",
        "Effort is important, but lasting success depends on recognizing God's place in the work.",
        ["Success in Scripture is not merely status or wealth.", "Ambition can be healthy when governed by love and integrity."],
        "Build with purpose", "Choose goals that serve God, others and faithful responsibility.",
        ["Why do I want this success?", "Who or what might I harm to achieve it?"],
        [("Matthew 6:33", "Seek God's kingdom before other priorities."), ("Proverbs 16:3", "Commit plans to the Lord.")])
    add_guide("Failure", "failure, failing, setback, mistake, lost, starting over",
        "Micah 7:8",
        "Even after falling, God's people are encouraged to rise again.",
        ["Failure can reveal limits and need for help.", "Review it honestly without making it your identity."],
        "Learn and begin again", "Name what was learned, repair what you can and take the next faithful step.",
        ["What can I learn?", "What step is possible now?"],
        [("Proverbs 24:16", "The righteous rise again after falling."), ("Lamentations 3:22-23", "God's mercies are renewed.")])
    add_guide("Money and debt", "debt, budget, finances, financial stress, bills, borrowing",
        "Proverbs 22:7",
        "Debt creates pressure and Scripture encourages responsible, truthful stewardship.",
        ["Money stress deserves a practical plan and trusted support.", "No one should be shamed for seeking help."],
        "Make a practical plan", "List obligations, seek advice and choose a sustainable next step.",
        ["What is owed and what is coming in?", "Who can help me make a realistic plan?"],
        [("Matthew 6:19-21", "Do not let possessions become the center of life."), ("Luke 14:28", "Count the cost before committing.")])
    add_guide("Generosity", "generosity, generosity and giving, charitable, charity, sharing",
        "Acts 20:35",
        "The early church remembered Jesus' teaching that giving brings blessing.",
        ["Generosity includes resources, time and attention.", "Healthy giving leaves room for wise and responsible care."],
        "Give wisely", "Choose a specific, sustainable way to serve someone or a cause.",
        ["Who has a real need?", "What can I give without neglecting responsibility?"],
        [("2 Corinthians 9:7", "Give willingly and cheerfully."), ("Luke 6:38", "Give with a generous spirit.")])
    add_guide("Environment and creation care", "environment, creation care, nature care, ecology, stewardship of creation",
        "Genesis 2:15",
        "Humanity is given responsibility to care for creation.",
        ["Care for creation is a stewardship question, not only a debate.", "Small practical choices can be combined with support for fair policies."],
        "Care for creation", "Choose one responsible action that protects people and the natural world.",
        ["What needs care in my community?", "What change is realistic and lasting?"],
        [("Psalm 24:1", "The earth belongs to the Lord."), ("Psalm 104:24", "Creation reflects God's wisdom.")])
    add_guide("Technology and screen use", "technology, phone, screen time, social media, internet, digital life",
        "Psalm 101:3",
        "The psalm expresses the choice to avoid destructive influences.",
        ["Technology is a tool whose effects depend on how it is used.", "Set boundaries where digital habits harm attention or relationships."],
        "Use technology wisely", "Choose limits that protect sleep, relationships and attention.",
        ["How does technology affect me?", "What boundary would help?"],
        [("Colossians 3:17", "Let the Lord shape words and actions."), ("Ecclesiastes 4:9-10", "Human connection matters.")])
    add_guide("Content creation and influence", "influence, influencer, online presence, social media influence, content",
        "Matthew 5:14-16",
        "Jesus describes his followers as light that should be visible through good actions.",
        ["Influence carries responsibility and impact.", "Online honesty is as important as accuracy and kindness."],
        "Influence with integrity", "Create or share content that is truthful, useful and respectful.",
        ["What are my goals and values?", "Could this content harm or mislead others?"],
        [("Colossians 4:5-6", "Speak with grace and wisdom."), ("Philippians 4:8", "Focus on what is excellent and admirable.")])
    add_guide("Envy and comparison", "envy, jealousy, comparison, comparison trap, covet",
        "James 3:14-16",
        "Selfish ambition and jealousy can disturb relationships and lead to disorder.",
        ["Comparison is often intensified by incomplete information.", "Gratitude and trusted community can shift attention."],
        "Notice and release envy", "Name what you want, thank God for what you have and seek a constructive goal.",
        ["What do I assume about another person's life?", "What is mine to do?"],
        [("1 Corinthians 13:4", "Love does not envy."), ("Galatians 6:4", "Test your own work rather than comparing it.")])
    add_guide("Jealousy in relationships", "relationship jealousy, possessiveness, jealousy in love",
        "1 Corinthians 13:4",
        "Love is not possessive or jealous.",
        ["Jealous feelings may signal insecurity or fear, but they do not justify control.", "Trust is built through honesty and healthy boundaries."],
        "Build trust", "Communicate openly and avoid controlling or invasive behavior.",
        ["What fear is underneath the jealousy?", "What trustworthy action could build confidence?"],
        [("Song of Solomon 8:6", "Love is described as strong and committed."), ("Galatians 5:13", "Use freedom to serve rather than control.")])

    # ----- Society, service and calling -----
    add_guide("Race and reconciliation", "race, racism, racial justice, ethnicity, prejudice, equality",
        "Galatians 3:28",
        "Paul says that in Christ old divisions lose their status-separating power.",
        ["Biblical unity does not erase culture or experience.", "Reconciliation requires honest listening and action against injustice."],
        "Seek justice and unity", "Listen carefully, challenge prejudice and support fair treatment.",
        ["What voices need to be heard?", "What unjust barrier can I help remove?"],
        [("Acts 10:34-35", "God shows no favoritism."), ("James 2:1-9", "Judgment based on status is wrong.")])
    add_guide("Immigration", "immigration, immigrant, migrant, refugee, stranger, asylum",
        "Leviticus 19:33-34",
        "God instructs his people to welcome and treat the foreigner with justice.",
        ["Scripture repeatedly connects care for strangers with the people's own experience of vulnerability.", "Compassion and responsible policy are different subjects that require thoughtful discernment."],
        "Welcome with wisdom", "Support humane treatment and practical help for people in transition.",
        ["What need is visible here?", "How can care be fair and lawful?"],
        [("Matthew 25:35", "Jesus identifies with strangers and those in need."), ("Hebrews 13:2", "Hospitality can have a lasting significance.")])
    add_guide("Persecution", "persecution, persecution of christians, religious freedom, pressure",
        "Matthew 5:10-12",
        "Jesus blesses people who endure persecution for righteousness.",
        ["Believers should not provoke harm or disrespect others.", "Practical safety, advocacy and prayer can work together."],
        "Stand faithfully", "Keep integrity, seek safety and support those facing pressure.",
        ["What is my true witness?", "Who needs prayer or practical support?"],
        [("Acts 4:19-20", "The apostles choose obedience to God while facing pressure."), ("Hebrews 13:3", "Remember those who suffer.")])
    add_guide("Politics and public life", "politics, government, public life, citizenship, civic duty, voting",
        "Jeremiah 29:7",
        "Exiles are told to seek the welfare of the city in which they live.",
        ["Christians may differ about policy and partisan choices.", "Scripture calls for truth, justice and concern for neighbors."],
        "Serve the common good", "Stay informed, weigh policies carefully and act without hatred.",
        ["Who is affected by this issue?", "What outcome reflects justice and love?"],
        [("Romans 13:1-7", "Government and civic responsibility are discussed seriously."), ("Micah 6:8", "Do justice, love mercy and walk humbly.")])
    add_guide("Citizenship", "citizen, citizenship, country, nation, patriotism",
        "Acts 17:26",
        "God determines the times and boundaries of people and nations.",
        ["Loyalty to country can include honest reform.", "Christian identity also includes a wider community."],
        "Love neighbors responsibly", "Serve your community while resisting injustice and division.",
        ["How can I contribute to the common good?", "Where does my nation need truth or repair?"],
        [("Philippians 3:20", "Believers also have a citizenship in God's kingdom."), ("Romans 12:2", "Do not conform thoughtlessly to every pressure.")])
    add_guide("Hospitality", "hospitality, welcome, guests, host, hosting",
        "Romans 12:13",
        "Believers are urged to practice hospitality and share with people in need.",
        ["Hospitality can be simple or elaborate.", "Healthy hospitality includes appropriate boundaries and safety."],
        "Welcome well", "Make a practical invitation or create a warm place for someone.",
        ["Who is new or isolated?", "What welcome would cost me very little and mean much?"],
        [("Hebrews 13:2", "Hospitality may bless both host and guest."), ("Luke 14:12-14", "Include people who cannot repay you.")])
    add_guide("Serving at church", "church service, serving church, volunteer, volunteering, ministry",
        "Romans 12:6-8",
        "Different gifts are to be used faithfully for the good of the community.",
        ["Service should be sustainable and healthy.", "Ministry does not require neglecting family, work or rest."],
        "Serve within your gifts", "Choose one contribution that fits your abilities and season.",
        ["What am I equipped to do?", "What can I sustain faithfully?"],
        [("1 Peter 4:10", "Use your gifts to serve others."), ("Mark 10:45", "Greatness is shown through service.")])
    add_guide("Church conflict", "church conflict, church disagreement, church split, church hurt",
        "Ephesians 4:1-3",
        "The church is called to unity through humility and patient love.",
        ["Church conflict requires truth, discernment and often wise mediation.", "Leaving may be necessary for safety or faithfulness."],
        "Seek peace and truth", "Speak respectfully, involve wise leaders and protect vulnerable people.",
        ["What is the real issue?", "What process could make truth and repair possible?"],
        [("Matthew 18:15-17", "Address serious harm in careful steps."), ("Galatians 6:1", "Restore gently while watching yourself.")])
    add_guide("Doubt and deconstruction", "deconstruction, deconstructing, faith crisis, spiritual crisis, religious doubt",
        "John 20:24-31",
        "Jesus meets Thomas's honest doubt with evidence and presence.",
        ["Questions do not make someone faithless.", "A safe community and honest study can support a healthy search."],
        "Bring questions openly", "Name what no longer makes sense and seek patient, truthful conversation.",
        ["What changed?", "What sources can help me examine it carefully?"],
        [("Psalm 73", "A psalmist finds truth through honest struggle."), ("Mark 9:24", "Say, 'I believe; help my unbelief.'")])
    add_guide("Discipleship", "discipleship, disciple, following jesus, spiritual growth",
        "Luke 9:23",
        "Jesus calls disciples to follow him, deny selfish control and live sacrificially.",
        ["Discipleship includes belief, community, obedience and practice.", "Growth is gradual and supported by grace."],
        "Follow one step at a time", "Choose a daily practice that helps you know and obey Jesus.",
        ["What habit will help me follow Jesus?", "Who can encourage me?"],
        [("Matthew 28:19-20", "Make disciples and teach obedience."), ("John 15:4-5", "Remain in Jesus to bear fruit.")])
    add_guide("Prayer life", "prayer life, prayer habits, learn to pray, intercession",
        "Luke 11:1",
        "The disciples ask Jesus to teach them to pray.",
        ["Prayer can include praise, confession, petition and silence.", "A simple rhythm is more sustainable than occasional intensity."],
        "Build a prayer rhythm", "Set aside a small daily time and use Scripture or a simple pattern.",
        ["When could I pray consistently?", "What words or Scriptures help me begin?"],
        [("Psalm 145:18", "The Lord is near to all who call."), ("Romans 8:26", "The Spirit helps in weakness.")])
    add_guide("Bible reading", "bible reading, scripture reading, read the bible, bible habits",
        "Psalm 119:105",
        "God's word is described as guidance for a person's path.",
        ["Reading regularly matters more than reading quickly.", "Context, prayer and community improve understanding."],
        "Read with attention", "Choose a passage, read it slowly and answer simple questions.",
        ["What is the text saying?", "What does it mean for my choices?"],
        [("2 Timothy 3:16-17", "Scripture trains people for faithful living."), ("Acts 17:11", "The Bereans examined Scripture carefully.")])
    add_guide("Fasting", "fasting, fast, prayer and fasting, abstaining",
        "Isaiah 58:6-7",
        "God values fasting that leads to mercy and justice, not empty display.",
        ["Fasting can include food or other practices, but health and circumstances matter.", "Do not fast from food when it would be unsafe."],
        "Fast with purpose", "Pray and choose a safe, sincere practice that keeps attention on God and care for others.",
        ["What am I seeking from God?", "How can this practice help someone else?"],
        [("Matthew 6:16-18", "Fast without seeking human approval."), ("Joel 2:12-13", "Return to God with a sincere heart.")])


    CHAPTERS = dict(BOOKS)
    OT_COUNT = 39
    STUDY_PLANS = {
        "life": {
            "title": "Life of Jesus",
            "description": "Mark and John · 37 days",
            "readings": [("Mark", c) for c in range(1, 17)] + [("John", c) for c in range(1, 22)],
        },
        "psalms": {
            "title": "Psalms for Everyday Life",
            "description": "Prayer, praise and trust · 15 days",
            "readings": [("Psalms", c) for c in [1, 8, 16, 23, 27, 34, 51, 63, 91, 103, 121, 139, 145, 150, 42]],
        },
        "wisdom": {
            "title": "Wisdom in Proverbs",
            "description": "Practical choices · 12 days",
            "readings": [("Proverbs", c) for c in [1, 2, 3, 4, 6, 8, 10, 15, 16, 27, 31, 22]],
        },
        "romans": {
            "title": "Romans Journey",
            "description": "Grace, faith and life · 16 days",
            "readings": [("Romans", c) for c in range(1, 17)],
        },
        "genesis": {
            "title": "Beginning with God",
            "description": "Creation and early faith · 12 days",
            "readings": [("Genesis", c) for c in [1, 2, 3, 12, 15, 22, 28, 37, 39, 45, 50, 6]],
        },
        "faith": {
            "title": "Growing in Faith",
            "description": "Core passages for new believers · 10 days",
            "readings": [("John", 3), ("John", 14), ("Romans", 8), ("1 Corinthians", 13),
                         ("Galatians", 5), ("Ephesians", 2), ("Philippians", 4),
                         ("Hebrews", 11), ("James", 1), ("1 John", 4)],
        },
        "prayer": {
            "title": "A Life of Prayer",
            "description": "Learning to talk with God · 14 days",
            "readings": [("Psalms", c) for c in [3, 5, 13, 23, 25, 27, 51, 63, 86, 119, 139, 142, 143, 145]],
        },
        "sermon": {
            "title": "Sermon on the Mount",
            "description": "Jesus' kingdom teachings · 3 days",
            "readings": [("Matthew", c) for c in [5, 6, 7]],
        },
        "hope": {
            "title": "Hope in Hard Times",
            "description": "Comfort, courage and restoration · 12 days",
            "readings": [("Psalms", c) for c in [34, 42, 71, 121]] +
                        [("Isaiah", c) for c in [40, 41, 43]] +
                        [("Lamentations", 3), ("Romans", 8), ("2 Corinthians", 4),
                         ("Hebrews", 11), ("Revelation", 21)],
        },
        "forgiveness": {
            "title": "Forgiveness and Freedom",
            "description": "Grace, confession and reconciliation · 10 days",
            "readings": [("Psalms", 51), ("Matthew", 18), ("Luke", 15), ("Luke", 17),
                         ("John", 8), ("Romans", 8), ("2 Corinthians", 5),
                         ("Ephesians", 4), ("Colossians", 3), ("1 John", 1)],
        },
        "fruit": {
            "title": "The Fruit of the Spirit",
            "description": "Character formed by God · 9 days",
            "readings": [("Galatians", 5), ("Philippians", 2), ("Colossians", 3),
                         ("Romans", 12), ("James", 3), ("1 Peter", 5),
                         ("Ephesians", 4), ("John", 15), ("2 Peter", 1)],
        },
        "relationships": {
            "title": "Healthy Relationships",
            "description": "Love, family and community · 12 days",
            "readings": [("Genesis", 2), ("Ecclesiastes", 4), ("Matthew", 5),
                         ("Matthew", 22), ("Luke", 10), ("John", 13), ("Romans", 12),
                         ("1 Corinthians", 13), ("Ephesians", 4), ("Ephesians", 5),
                         ("Philippians", 2), ("Colossians", 3)],
        },
        "gospel": {
            "title": "The Gospel of Mark",
            "description": "Jesus, servant and King · 16 days",
            "readings": [("Mark", c) for c in range(1, 17)],
        },
        "acts": {
            "title": "Acts of the Apostles",
            "description": "The early church · 28 days",
            "readings": [("Acts", c) for c in range(1, 29)],
        },
        "corinthians": {
            "title": "Life Together",
            "description": "A journey through 1 Corinthians · 16 days",
            "readings": [("1 Corinthians", c) for c in range(1, 17)],
        },
        "exodus": {
            "title": "From Bondage to Freedom",
            "description": "The story of Exodus · 20 days",
            "readings": [("Exodus", c) for c in range(1, 21)],
        },
        "minor": {
            "title": "The Prophets",
            "description": "Justice, mercy and faithfulness · 12 days",
            "readings": [("Hosea", 6), ("Amos", 5), ("Micah", 6), ("Habakkuk", 2),
                         ("Zephaniah", 3), ("Haggai", 1), ("Zechariah", 7),
                         ("Malachi", 3), ("Isaiah", 53), ("Jeremiah", 29),
                         ("Ezekiel", 36), ("Daniel", 6)],
        },
        "revelation": {
            "title": "Revelation and Renewal",
            "description": "Faithfulness and the final hope · 11 days",
            "readings": [("Revelation", c) for c in [1, 2, 3, 4, 5, 7, 12, 19, 20, 21, 22]],
        },
        "faithful_people": {
            "title": "People Who Showed Faith",
            "description": "A survey of trust, courage and faithfulness · 14 days",
            "readings": [("Genesis", 4), ("Genesis", 6), ("Genesis", 12), ("Genesis", 22),
                         ("Judges", 4), ("Judges", 6), ("Judges", 7), ("Judges", 13),
                         ("1 Samuel", 17), ("2 Samuel", 7), ("1 Kings", 18),
                         ("Daniel", 1), ("Daniel", 6), ("Hebrews", 11)],
        },
        "cain_abel": {
            "title": "Cain and Abel",
            "description": "Worship, jealousy and responsibility · 3 days",
            "readings": [("Genesis", 4), ("Hebrews", 11), ("1 John", 3)],
        },
        "noah": {
            "title": "Noah: Faith in a Troubled World",
            "description": "Obedience, the flood and God's covenant · 5 days",
            "readings": [("Genesis", 6), ("Genesis", 7), ("Genesis", 8),
                         ("Genesis", 9), ("Hebrews", 11)],
        },
        "abraham": {
            "title": "Abraham: Trusting God's Promise",
            "description": "A journey of promise and faith · 8 days",
            "readings": [("Genesis", 12), ("Genesis", 15), ("Genesis", 17),
                         ("Genesis", 18), ("Genesis", 21), ("Genesis", 22),
                         ("Romans", 4), ("Hebrews", 11)],
        },
        "deborah": {
            "title": "Deborah: Courageous Leadership",
            "description": "A judge and prophet who led Israel · 3 days",
            "readings": [("Judges", 4), ("Judges", 5), ("Hebrews", 11)],
        },
        "gideon": {
            "title": "Gideon: From Fear to Faith",
            "description": "God works through a reluctant leader · 4 days",
            "readings": [("Judges", 6), ("Judges", 7), ("Judges", 8), ("Hebrews", 11)],
        },
        "samson": {
            "title": "Samson: Strength and Weakness",
            "description": "A complicated story of calling and choices · 4 days",
            "readings": [("Judges", 13), ("Judges", 14), ("Judges", 15), ("Judges", 16)],
        },
        "david": {
            "title": "David: A Heart Turned Toward God",
            "description": "Courage, leadership, failure and repentance · 8 days",
            "readings": [("1 Samuel", 16), ("1 Samuel", 17), ("1 Samuel", 24),
                         ("2 Samuel", 7), ("2 Samuel", 11), ("2 Samuel", 12),
                         ("Psalms", 23), ("Psalms", 51)],
        },
        "daniel": {
            "title": "Daniel: Faithfulness in Exile",
            "description": "Prayer and courage under pressure · 6 days",
            "readings": [("Daniel", 1), ("Daniel", 2), ("Daniel", 3),
                         ("Daniel", 6), ("Daniel", 9), ("Daniel", 10)],
        },
        "kings": {
            "title": "Kings: Faithful and Failing Leaders",
            "description": "Solomon, Rehoboam, Ahab, Hezekiah and Josiah · 9 days",
            "readings": [("1 Kings", 3), ("1 Kings", 8), ("1 Kings", 11),
                         ("1 Kings", 12), ("1 Kings", 18), ("2 Kings", 18),
                         ("2 Kings", 19), ("2 Kings", 22), ("2 Kings", 23)],
        },
        "obadiah": {
            "title": "Obadiah: Prophet and Palace Official",
            "description": "Two biblical figures with the same name · 3 days",
            "readings": [("Obadiah", 1), ("1 Kings", 18), ("1 Kings", 19)],
        },
        "joseph": {
            "title": "Joseph: From Pit to Purpose",
            "description": "Integrity, forgiveness and providence · 7 days",
            "readings": [("Genesis", 37), ("Genesis", 39), ("Genesis", 40),
                         ("Genesis", 41), ("Genesis", 42), ("Genesis", 45), ("Genesis", 50)],
        },
        "moses": {
            "title": "Moses: Called to Lead",
            "description": "Rescue, leadership and learning to trust · 8 days",
            "readings": [("Exodus", 3), ("Exodus", 4), ("Exodus", 12), ("Exodus", 14),
                         ("Exodus", 16), ("Exodus", 19), ("Exodus", 32), ("Deuteronomy", 34)],
        },
        "joshua": {
            "title": "Joshua: Courage to Cross Over",
            "description": "Entering the land and choosing faithfulness · 6 days",
            "readings": [("Joshua", 1), ("Joshua", 2), ("Joshua", 3),
                         ("Joshua", 6), ("Joshua", 23), ("Joshua", 24)],
        },
        "ruth": {
            "title": "Ruth: Loyalty and New Beginnings",
            "description": "Faithfulness, kindness and redemption · 4 days",
            "readings": [("Ruth", 1), ("Ruth", 2), ("Ruth", 3), ("Ruth", 4)],
        },
        "esther": {
            "title": "Esther: Courage for Such a Time",
            "description": "Wisdom and courage in a dangerous moment · 6 days",
            "readings": [("Esther", 1), ("Esther", 2), ("Esther", 3),
                         ("Esther", 4), ("Esther", 7), ("Esther", 8)],
        },
        "women_faith": {
            "title": "Women of Faith",
            "description": "Miriam, Rahab, Deborah, Ruth, Hannah, Abigail, Esther, Mary and Priscilla · 12 days",
            "readings": [("Exodus", 15), ("Joshua", 2), ("Judges", 4), ("Ruth", 1),
                         ("Ruth", 2), ("1 Samuel", 1), ("1 Samuel", 25), ("Esther", 4),
                         ("Luke", 1), ("Luke", 2), ("John", 20), ("Acts", 18)],
        },
        "elijah": {
            "title": "Elijah and Elisha",
            "description": "Prophets who served during troubled times · 8 days",
            "readings": [("1 Kings", 17), ("1 Kings", 18), ("1 Kings", 19),
                         ("1 Kings", 21), ("2 Kings", 2), ("2 Kings", 4),
                         ("2 Kings", 5), ("2 Kings", 6)],
        },
        "nehemiah": {
            "title": "Nehemiah: Rebuilding Together",
            "description": "Prayer, perseverance and community · 5 days",
            "readings": [("Nehemiah", 1), ("Nehemiah", 2), ("Nehemiah", 4),
                         ("Nehemiah", 6), ("Nehemiah", 8)],
        },
        "peter": {
            "title": "Peter: Learning to Follow Jesus",
            "description": "Calling, failure, restoration and leadership · 7 days",
            "readings": [("Luke", 5), ("Matthew", 14), ("Luke", 22),
                         ("John", 21), ("Acts", 2), ("Acts", 10), ("1 Peter", 5)],
        },
        "paul": {
            "title": "Paul: A Life Changed by Grace",
            "description": "Conversion, mission and perseverance · 8 days",
            "readings": [("Acts", 9), ("Acts", 13), ("Acts", 16), ("Acts", 17),
                         ("Acts", 20), ("Acts", 27), ("Romans", 8), ("2 Timothy", 4)],
        },
        "job": {
            "title": "Job: Faith in Suffering",
            "description": "Grief, honest questions and trust · 6 days",
            "readings": [("Job", 1), ("Job", 2), ("Job", 3), ("Job", 19), ("Job", 38), ("Job", 42)],
        },
        "jonah": {
            "title": "Jonah: Mercy Beyond Borders",
            "description": "Running away, second chances and compassion · 4 days",
            "readings": [("Jonah", 1), ("Jonah", 2), ("Jonah", 3), ("Jonah", 4)],
        },
        "parables": {
            "title": "Stories Jesus Told",
            "description": "Parables about God's kingdom and our choices · 8 days",
            "readings": [("Matthew", 13), ("Luke", 10), ("Luke", 15), ("Luke", 16),
                         ("Luke", 18), ("Matthew", 20), ("Matthew", 25), ("Luke", 12)],
        },
        "miracles": {
            "title": "The Miracles of Jesus",
            "description": "Signs of compassion, authority and hope · 8 days",
            "readings": [("Mark", 1), ("Mark", 2), ("Mark", 4), ("Mark", 5),
                         ("Mark", 6), ("Mark", 8), ("John", 9), ("John", 11)],
        },
        "holy_spirit": {
            "title": "The Holy Spirit",
            "description": "The Spirit's presence, gifts and fruit · 7 days",
            "readings": [("John", 14), ("John", 15), ("John", 16), ("Acts", 2),
                         ("Acts", 10), ("Romans", 8), ("Galatians", 5)],
        },
        "covenants": {
            "title": "God's Covenants and Promises",
            "description": "Tracing God's promises through Scripture · 8 days",
            "readings": [("Genesis", 9), ("Genesis", 15), ("Genesis", 17),
                         ("Exodus", 19), ("2 Samuel", 7), ("Jeremiah", 31),
                         ("Luke", 22), ("Hebrews", 8)],
        },
        "early_church": {
            "title": "The Early Church",
            "description": "Worship, community, mission and service · 8 days",
            "readings": [("Acts", 2), ("Acts", 4), ("Acts", 6), ("Acts", 8),
                         ("Acts", 10), ("Acts", 15), ("1 Corinthians", 12), ("Ephesians", 4)],
        },
        "justice": {
            "title": "Justice, Mercy and Compassion",
            "description": "God's call to protect and serve our neighbors · 7 days",
            "readings": [("Isaiah", 1), ("Isaiah", 58), ("Amos", 5), ("Micah", 6),
                         ("Luke", 4), ("James", 2), ("Matthew", 25)],
        },
        "worship": {
            "title": "Worship in Every Season",
            "description": "Praise, gratitude and whole-life worship · 7 days",
            "readings": [("Psalms", 95), ("Psalms", 100), ("Psalms", 150),
                         ("John", 4), ("Romans", 12), ("Ephesians", 5), ("Revelation", 4)],
        },
        "last_week": {
            "title": "The Final Week of Jesus",
            "description": "From Jerusalem to the empty tomb · 7 days",
            "readings": [("Mark", 11), ("Mark", 12), ("Mark", 13), ("John", 13),
                         ("Mark", 14), ("Mark", 15), ("Mark", 16)],
        },
        "advent": {
            "title": "Promises of the Messiah",
            "description": "A Scripture journey toward the birth of Jesus · 7 days",
            "readings": [("Isaiah", 7), ("Isaiah", 9), ("Micah", 5),
                         ("Matthew", 1), ("Luke", 1), ("Luke", 2), ("John", 1)],
        },
        "spiritual_habits": {
            "title": "Habits for a Grounded Faith",
            "description": "Prayer, Scripture, fellowship and service · 8 days",
            "readings": [("Psalms", 1), ("Matthew", 6), ("Luke", 11), ("John", 15),
                         ("Acts", 2), ("Romans", 12), ("1 Timothy", 4), ("Hebrews", 10)],
        },
    }
    # Public-domain translations available from bible-api.com
    VERSIONS = {"web": "World English Bible", "kjv": "King James Version",
                "asv": "American Standard Version", "bbe": "Bible in Basic English",
                "darby": "Darby Bible"}
    ALIASES = {
        "ps": "psalms", "psalm": "psalms", "jn": "john", "jhn": "john",
        "song of songs": "song of solomon", "songs": "song of solomon",
        "mk": "mark", "mrk": "mark", "mt": "matthew", "matt": "matthew",
        "lk": "luke", "luk": "luke", "ex": "exodus", "exod": "exodus",
        "dt": "deuteronomy", "deut": "deuteronomy", "rev": "revelation",
        "1 jn": "1 john", "2 jn": "2 john", "3 jn": "3 john",
        "1 sam": "1 samuel", "2 sam": "2 samuel", "1 kg": "1 kings", "2 kg": "2 kings",
        "1 cor": "1 corinthians", "2 cor": "2 corinthians",
        "1 thess": "1 thessalonians", "2 thess": "2 thessalonians",
        "phil": "philippians", "phlm": "philemon", "heb": "hebrews",
        "1 pet": "1 peter", "2 pet": "2 peter", "1 tim": "1 timothy", "2 tim": "2 timothy",
    }
    REF = re.compile(r"^((?:[1-3]\s*)?[A-Za-z][A-Za-z ]*?)\s*([0-9]+)"
                     r"(?:\s*:\s*([0-9]+)(?:\s*[-–]\s*([0-9]+))?)?$")

    # Book codes used by the section-title service, in the same order as BOOKS
    CODES = ("GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO "
             "ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL MAT "
             "MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE "
             "2PE 1JN 2JN 3JN JUD REV").split()

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BOOK CONTEXT
# ===========================================================================
def _section_book_context(_modules, _asset_root):
    """Original, concise reading context. Describes the text's setting and genre;
does not assert disputed dates or authorship as settled historical facts."""
    BOOK_CONTEXT = {
    "GEN": ("Origins and patriarchs", "Genesis moves from creation and humanity's early history to the families of Abraham, Isaac, Jacob and Joseph. Watch how promises, family relationships and human choices develop."),
    "EXO": ("Egypt, wilderness and Sinai", "Exodus follows Israel's oppression in Egypt, deliverance, journey to Sinai and covenant. Its narrative and laws concern God's presence and a liberated people's worship and conduct."),
    "LEV": ("Worship in the wilderness", "Leviticus presents instructions for sacrifices, priests, purity, holy days and community life. Read individual laws within the book's emphasis on holiness and covenant."),
    "NUM": ("Israel's wilderness journey", "Numbers recounts the journey from Sinai toward the promised land, including censuses, rebellion and God's provision. Notice the contrast between promise and the people's response."),
    "DEU": ("Renewing the covenant", "Deuteronomy presents Moses' speeches to Israel before entry into the land. The speeches revisit the wilderness story and call a new generation to remember and obey."),
    "JOS": ("Entering the land", "Joshua recounts Israel crossing the Jordan, conflicts in Canaan and the distribution of land. Read its conquest accounts in their ancient narrative and covenant setting."),
    "JDG": ("Israel before the monarchy", "Judges portrays a period of decentralized leadership and repeated cycles of conflict and rescue. Its narratives often describe failures rather than prescribe behavior."),
    "RUT": ("Family life in the time of the judges", "Ruth centers on a Moabite widow, Naomi and Boaz in Bethlehem. Kinship obligations, gleaning, loyalty and care for vulnerable people shape the story."),
    "1SA": ("The emergence of kingship", "First Samuel follows Samuel, Saul and the rise of David. The narrative explores Israel's request for a king, leadership and faithfulness."),
    "2SA": ("David's reign", "Second Samuel describes David's kingship, the establishment of Jerusalem, family conflict and the consequences of wrongdoing. Distinguish narrative description from moral approval."),
    "1KI": ("Solomon and the divided kingdoms", "First Kings begins with Solomon and the temple, then follows the divided kingdoms of Israel and Judah and the prophet Elijah."),
    "2KI": ("The divided kingdoms and exile", "Second Kings continues the histories of Israel and Judah, including Elisha, reform and the eventual falls of Samaria and Jerusalem."),
    "1CH": ("Israel's story and David", "First Chronicles uses genealogies and the account of David to emphasize Israel's identity, temple preparation and worship."),
    "2CH": ("The temple and Judah's kings", "Second Chronicles traces Solomon and the kings of Judah, with attention to the temple, worship, reform and exile."),
    "EZR": ("Return from exile", "Ezra recounts groups returning to Jerusalem under Persian rule, rebuilding the temple and restoring community life around the law."),
    "NEH": ("Rebuilding Jerusalem", "Nehemiah describes the rebuilding of Jerusalem's walls and the renewal of community commitments after exile."),
    "EST": ("Jewish life in Persia", "Esther is a court narrative about danger to Jewish communities and their deliverance. Power, courage, identity and reversal are important themes."),
    "JOB": ("Wisdom and suffering", "Job is a wisdom book framed by narrative and extended poetic dialogues. Its speakers offer differing accounts of suffering, so not every assertion represents the book's conclusion."),
    "PSA": ("Israel's songs and prayers", "Psalms is a collection of poetry for worship, lament, thanksgiving and reflection. Pay attention to genre, imagery, parallel lines and the movement of each psalm."),
    "PRO": ("Wisdom instruction", "Proverbs gathers short sayings and extended instruction about practical and moral wisdom. Read general observations as wisdom, rather than unconditional promises."),
    "ECC": ("Wisdom reflection", "Ecclesiastes examines work, pleasure, time, mortality and the limits of human understanding. Consider the tension between its observations and its concluding counsel."),
    "SNG": ("Love poetry", "Song of Solomon is poetic dialogue celebrating love and desire. Interpret its images as poetry and recognize differing traditions of interpretation."),
    "ISA": ("Judgment and hope", "Isaiah addresses Judah and the nations through prophetic messages of warning, judgment, restoration and hope. Attend to the setting of each oracle."),
    "JER": ("Judah approaching exile", "Jeremiah's prophetic words and narratives concern Jerusalem, covenant failure and the approaching Babylonian crisis, while holding out hope of restoration."),
    "LAM": ("Lament over Jerusalem", "Lamentations consists of grief-filled poems following Jerusalem's destruction. Their language expresses mourning, questioning, confession and hope amid loss."),
    "EZK": ("Prophecy among exiles", "Ezekiel's visions and symbolic actions address the exiled community, Jerusalem's fate and hopes of restoration. Read symbolic images within their prophetic context."),
    "DAN": ("Exile, faithful witness and visions", "Daniel combines stories of faithful Jewish life under foreign rulers with symbolic visions of kingdoms and divine rule. Its genres require different reading approaches."),
    "HOS": ("Israel and covenant faithfulness", "Hosea uses prophetic imagery and family metaphors to confront Israel's unfaithfulness and speak of judgment and restoration."),
    "JOL": ("Crisis and the day of the Lord", "Joel describes a devastating crisis, calls for communal repentance and speaks of restoration and the day of the Lord."),
    "AMO": ("Justice and worship", "Amos addresses Israel with prophetic criticism of injustice, false security and worship disconnected from ethical life."),
    "OBA": ("Edom and Judah", "Obadiah condemns Edom's hostility toward Judah and presents a prophetic vision of reversal and God's rule."),
    "JON": ("A prophet and Nineveh", "Jonah is a prophetic narrative about a reluctant prophet sent to Nineveh. It explores repentance, mercy and the prophet's response."),
    "MIC": ("Judgment, justice and hope", "Micah addresses Samaria and Jerusalem, condemning exploitation while speaking of justice, restoration and future hope."),
    "NAM": ("Nineveh and divine judgment", "Nahum is poetic prophecy against Nineveh, depicting the downfall of an oppressive imperial power."),
    "HAB": ("Questions amid violence", "Habakkuk presents a dialogue with God about injustice and coming judgment, ending in a prayer of trust."),
    "ZEP": ("Judgment and renewal", "Zephaniah announces the day of the Lord, calls people to seek righteousness and points toward restoration."),
    "HAG": ("Rebuilding after exile", "Haggai addresses the returned community in Jerusalem and urges renewed attention to the temple."),
    "ZEC": ("Visions of restoration", "Zechariah speaks to the postexilic community through visions, prophetic messages and hope for renewed Jerusalem."),
    "MAL": ("Covenant life after return", "Malachi presents disputes about worship, faithfulness and justice within the restored community."),
    "MAT": ("Gospel of Jesus", "Matthew narrates Jesus' life, teachings, death and resurrection, emphasizing the kingdom of heaven and connections with Israel's Scriptures."),
    "MRK": ("Gospel of Jesus", "Mark's fast-moving narrative highlights Jesus' actions, discipleship, suffering, death and resurrection. Notice repeated questions about Jesus' identity."),
    "LUK": ("Gospel of Jesus", "Luke presents an orderly narrative of Jesus' ministry and teaching, with attention to outsiders, mercy, prayer and salvation."),
    "JHN": ("Gospel of Jesus", "John organizes its account around Jesus' signs, conversations, identity, death and resurrection. Repeated themes include life, light, belief and love."),
    "ACT": ("The early church", "Acts continues from the resurrection and describes the spread of the gospel from Jerusalem across the Roman world through the work of the Spirit and the early church."),
    "ROM": ("Letter to believers in Rome", "Romans is an epistle developing an extended argument about sin, faith, grace, Israel and transformed life. Read each passage as part of the surrounding argument."),
    "1CO": ("Letter to the church in Corinth", "First Corinthians addresses disputes and questions within a diverse congregation, including unity, worship, ethics and resurrection."),
    "2CO": ("Letter to the church in Corinth", "Second Corinthians reflects on ministry, reconciliation, suffering, generosity and leadership in the relationship between Paul and the congregation."),
    "GAL": ("Letter to Galatian churches", "Galatians addresses questions about the gospel, the law, faith and freedom, including how Spirit-led life shapes relationships."),
    "EPH": ("Letter on the church and new life", "Ephesians develops themes of God's purpose in Christ, unity, reconciliation and practical conduct within the community."),
    "PHP": ("Letter to believers in Philippi", "Philippians is a letter of gratitude and encouragement written amid imprisonment, emphasizing joy, humility and steadfastness."),
    "COL": ("Letter to believers in Colossae", "Colossians stresses Christ's preeminence and the implications of new life in him, addressing teachings and practices within the community."),
    "1TH": ("Letter to believers in Thessalonica", "First Thessalonians encourages a young community facing hardship, commending faithfulness and discussing hope and Christ's return."),
    "2TH": ("Letter to believers in Thessalonica", "Second Thessalonians offers encouragement during hardship and addresses confusion about the day of the Lord and responsible conduct."),
    "1TI": ("Pastoral letter", "First Timothy provides instructions about teaching, leadership, worship and conduct within the church."),
    "2TI": ("Pastoral letter", "Second Timothy encourages endurance, faithful teaching and courage in the face of opposition and suffering."),
    "TIT": ("Pastoral letter", "Titus discusses healthy teaching, leadership and conduct within congregations on Crete."),
    "PHM": ("A personal letter", "Philemon appeals for Onesimus in a household shaped by ancient Roman slavery. Read it with attention to its personal appeal and social setting."),
    "HEB": ("Exhortation using Israel's Scriptures", "Hebrews develops sustained arguments connecting Jesus with priesthood, sacrifice, covenant and faith. Its author is not named in the text."),
    "JAS": ("Wisdom-shaped letter", "James connects faith with practical action, speech, justice, trials and community life. It often uses short, direct exhortations."),
    "1PE": ("Letter amid suffering", "First Peter encourages Christian communities facing social pressure, linking identity, hope and conduct."),
    "2PE": ("Letter about steadfastness", "Second Peter warns against destructive teaching and encourages growth, remembrance and hope."),
    "1JN": ("Letter on fellowship and faith", "First John emphasizes fellowship with God, love, truth, discernment and confidence in Christ."),
    "2JN": ("Brief letter", "Second John connects love, truth and discernment in the life of a community."),
    "3JN": ("Brief personal letter", "Third John addresses hospitality, leadership and conflict among members of the Christian community."),
    "JUD": ("Brief exhortation", "Jude warns about corrupt teaching and urges the community to remain faithful, using images and references from earlier traditions."),
    "REV": ("Apocalyptic prophecy and letters", "Revelation addresses seven churches in Asia Minor through letters and highly symbolic visions. Attend to its Scriptural echoes and ancient imperial setting, and recognize differing interpretive traditions."),
    }

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# REFERENCE LOGIC
# ===========================================================================
def _section_reference_logic(_modules, _asset_root):
    """Pure Bible reference parsing, section selection and guided lesson matching."""
    import re
    BOOKS = _modules['bible_catalog'].BOOKS
    CHAPTERS = _modules['bible_catalog'].CHAPTERS
    ALIASES = _modules['bible_catalog'].ALIASES
    REF = _modules['bible_catalog'].REF
    GUIDES = _modules['bible_catalog'].GUIDES

    def parse_ref(text):
        text = text.strip().replace(".", "").replace("—", "-")
        text = re.sub(r"^(III|II|I)\s+(?=[A-Za-z])", lambda m: str(len(m[1]))+" ", text, flags=re.I)
        m = REF.match(text)
        if not m:
            return None
        name = re.sub(r"\s+", " ", m[1].strip().lower())
        name = re.sub(r"^(\d)(?=[a-z])", r"\1 ", name)
        target = ALIASES.get(name, name)
        found = [b for b, _ in BOOKS if b.lower() == target] or \
                [b for b, _ in BOOKS if b.lower().startswith(target)]
        if len(found) != 1:
            return None
        book, chapter = found[0], int(m[2])
        verse = int(m[3]) if m[3] else None
        end = int(m[4]) if m[4] else None
        # Conventional shorthand for one-chapter books, e.g. Jude 3.
        if CHAPTERS[book] == 1 and verse is None and chapter > 1:
            verse, chapter = chapter, 1
        if (
            not 1 <= chapter <= CHAPTERS[book]
            or (verse is not None and not 1 <= verse <= 999)
            or (end is not None and (end < verse or end < 1))
        ):
            return None
        if end is not None and not 1 <= end <= 999:
            return None
        reference = f"{book} {chapter}" + (f":{verse}" if verse else "") + (f"-{end}" if end else "")
        return {"book": book, "chapter": chapter, "verse": verse, "end": end,
                "reference": reference}


    def choose_section(titles, verses, keywords):
        starts = sorted(titles)
        if not starts or not verses:
            return None
        terms = set(keywords)
        last_verse = max(v["verse"] for v in verses)
        sections = []
        for index, start in enumerate(starts):
            end = min(starts[index + 1] - 1, last_verse) if index + 1 < len(starts) else last_verse
            label = titles[start]
            label_terms = set(re.findall(r"[a-z0-9]+", label.lower()))
            score = sum(
                1 for term in terms
                if term in label_terms or term.rstrip("s") in label_terms
                or any(
                    len(label_term) >= 4
                    and (label_term.startswith(term[:4]) or term.startswith(label_term[:4]))
                    for label_term in label_terms
                )
            )
            sections.append((score, start, end, label))
        score, start, end, label = max(sections, key=lambda section: (section[0], -section[1]))
        if score == 0:
            return None
        return start, end, label


    def _plain(text):
        return re.sub(r"\s+", " ", re.sub(r"[’']", "", text.lower()))


    def find_guide(query, ref):
        key = _plain(ref["reference"] if ref else query)
        for guide in GUIDES:
            if key == _plain(guide["title"]) or key == _plain(guide["passage"]):
                return guide

        matches = [
            guide for guide in GUIDES
            if key in {_plain(alias) for alias in guide["aliases"]}
        ]
        if matches:
            return min(matches, key=lambda guide: len(_plain(guide["title"])))
        return None

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# READING PREFERENCES
# ===========================================================================
def _section_reading_preferences(_modules, _asset_root):
    """Validated reading preferences, shared by app state, settings and rendering."""
    from functools import lru_cache
    from pathlib import Path

    SIZES = {"Small": "1rem", "Medium": "1.19rem", "Large": "1.42rem", "Extra large": "1.65rem"}
    FONTS = {
        "Classic serif": "Georgia, 'Times New Roman', serif",
        "Book serif": "'Palatino Linotype', Palatino, 'Book Antiqua', Georgia, serif",
        "Clean sans": "system-ui, -apple-system, 'Segoe UI', sans-serif",
        "Open spacing": "Verdana, Arial, sans-serif",
    }
    SPACING = {"Compact": "1.48", "Comfortable": "1.75", "Relaxed": "2.05"}
    WIDTHS = {"Narrow": "42rem", "Standard": "50rem", "Wide": "68rem"}
    LAYOUTS = ("Automatic", "Verse tools", "Continuous")
    DEFAULTS = {
        "reader_size":"Medium", "reader_font":"Classic serif",
        "reader_spacing":"Comfortable", "reader_width":"Standard",
        "reader_layout":"Automatic", "reader_headings":True,
        "reader_numbers":True, "reader_notes":True,
    }
    CHOICES = {
        "reader_size":SIZES, "reader_font":FONTS, "reader_spacing":SPACING,
        "reader_width":WIDTHS, "reader_layout":LAYOUTS,
    }
    THEMES = ("light", "sepia", "dark", "contrast")
    THEME_NAMES = {"light":"Parchment", "sepia":"Warm sepia", "dark":"Night", "contrast":"High contrast"}

    def validated(values):
        result = {}
        for key, default in DEFAULTS.items():
            value = values.get(key, default)
            if key in CHOICES:
                result[key] = value if isinstance(value, str) and value in CHOICES[key] else default
            else:
                result[key] = value if type(value) is bool else default
        return result

    def continuous(layout, verse_count):
        return layout == "Continuous" or (layout == "Automatic" and verse_count > 60)

    @lru_cache(maxsize=1)
    def stylesheet():
        return (_asset_root / "ui_theme.css").read_text(encoding="utf-8")

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# STUDY RESOURCES
# ===========================================================================
def _section_study_resources(_modules, _asset_root):
    """Attributed original-source study resources, requested only when needed."""
    import httpx

    ROOT = "https://bible.helloao.org"
    COMMENTARIES = {
        "jamieson-fausset-brown": "Jamieson–Fausset–Brown Bible Commentary",
        "matthew-henry": "Matthew Henry Bible Commentary",
        "john-gill": "John Gill Bible Commentary",
    }
    CROSS_REFERENCE_SOURCE = "https://www.openbible.info/labs/cross-references/"
    CROSS_REFERENCE_LICENSE = "https://creativecommons.org/licenses/by/4.0/"
    COMMENTARY_LICENSE = "https://creativecommons.org/publicdomain/mark/1.0/"


    def _get(url):
        try:
            response = httpx.get(url, timeout=12)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid response")
            return data
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise RuntimeError("The online study resource is unavailable. Scripture and search still work locally; try again later.") from exc


    def get_commentary(author, code, chapter):
        if author not in COMMENTARIES:
            raise ValueError("Unknown commentary")
        data = _get(f"{ROOT}/api/c/{author}/{code}/{chapter}.simple.json")
        if data is None:
            return {"intro": "", "notes": []}
        try:
            content = data["chapter"]
            intro = content.get("introduction") or ""
            if not isinstance(intro, str):
                intro = ""
            notes = [{"verse": row["number"], "text": row["text"].strip()}
                     for row in content["content"] if row.get("type") == "verse"
                     and type(row.get("number")) is int and isinstance(row.get("text"), str)
                     and row["text"].strip()]
            return {"intro": intro.strip(), "notes": sorted(notes, key=lambda row: row["verse"])}
        except (KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError("The commentary response was not in the expected format.") from exc


    def commentary_for_verse(notes, anchor):
        exact = next((note for note in notes if note["verse"] == anchor), None)
        if exact:
            return exact, True
        preceding = [note for note in notes if note["verse"] < anchor]
        # Do not claim this is the commentary for the selected verse: some commentaries
        # group sections and do not supply the section's end.
        return max(preceding, key=lambda note: note["verse"], default=None), False


    def get_cross_references(code, chapter):
        data = _get(f"{ROOT}/api/d/open-cross-ref/{code}/{chapter}.json")
        if data is None:
            return {}
        try:
            entries = {}
            for row in data["chapter"]["content"]:
                verse = row.get("verse")
                if type(verse) is not int:
                    continue
                entries[verse] = [ref for ref in row.get("references", [])
                                  if isinstance(ref, dict) and isinstance(ref.get("book"), str)
                                  and type(ref.get("chapter")) is int and type(ref.get("verse")) is int
                                  and ref["chapter"] > 0 and ref["verse"] > 0]
            return entries
        except (KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError("The cross-reference response was not in the expected format.") from exc

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# DAILY DEVOTIONS
# ===========================================================================
def _section_daily_devotions(_modules, _asset_root):
    """Original, Scripture-centred devotionals and a date-stable local rotation.

These short reflections are editorial aids, not Bible text or commentary.
The verse itself is loaded from the user's selected bundled translation.
"""
    from dataclasses import dataclass
    from datetime import date, timedelta
    from collections.abc import Iterable


    @dataclass(frozen=True)
    class Devotional:
        reference: str
        title: str
        reflection: str
        practice: str
        prayer: str


    DEVOTIONALS = (
        Devotional("Psalms 119:105", "Light for the next step",
            "A lamp does not illuminate an entire journey at once. The psalm pictures God's word giving light where our feet actually stand. When the future feels uncertain, let Scripture shape the decision before you instead of demanding that every answer arrive today.",
            "Before your next important decision, read a passage slowly and identify one wise action.",
            "Lord, let your word guide my choices today. Give me courage to take the next faithful step."),
        Devotional("Philippians 4:6", "Bring everything to God",
            "Paul invites believers to meet anxious circumstances with prayer and thanksgiving. He does not suggest that hardship is imaginary. Prayer makes space to name our concerns honestly and entrust them to God, even before the circumstances change.",
            "Name one worry in prayer, alongside one specific thing for which you are grateful.",
            "Father, receive the things weighing on my heart. Teach me to pray with honesty and gratitude."),
        Devotional("Matthew 5:16", "A quiet witness",
            "Jesus tells his followers to let their light shine so others may glorify their Father. Faith can become visible in ordinary kindness, integrity and service. The aim is not recognition for ourselves, but goodness that points beyond us.",
            "Choose one act of kindness you can do without seeking attention.",
            "Lord, make my life a humble witness to your goodness."),
        Devotional("Isaiah 40:31", "Renewed strength",
            "Isaiah speaks hope to weary people through the image of renewed strength. Waiting on God is not the same as pretending we never tire. It invites trust in the One whose strength is greater than ours, while we take faithful care of the responsibilities before us.",
            "Set aside a few quiet minutes to rest, pray and acknowledge your limits.",
            "God, renew my strength and help me wait with patience rather than fear."),
        Devotional("Romans 12:2", "A renewed mind",
            "Paul describes a life transformed through the renewing of the mind. Our patterns of attention influence the choices we make. Scripture offers a way to examine familiar habits and learn what a life shaped by God's will might look like.",
            "Notice one thought pattern today and consider how Scripture challenges or redirects it.",
            "Lord, renew my thinking and help me discern what is good."),
        Devotional("1 John 4:19", "Love begins with grace",
            "John connects our love with God's first love for us. We are not called to manufacture goodness from an empty heart. Receiving mercy can change the way we respond to other people, especially when patience or generosity costs us something.",
            "Express appreciation to someone whose kindness you may have taken for granted.",
            "Father, teach me to receive your love and pass it on with sincerity."),
        Devotional("James 1:5", "Ask for wisdom",
            "James encourages those who lack wisdom to ask God. Wisdom is more than gathering information; it includes learning how to live faithfully amid complicated choices. We can pray, listen carefully and remain willing to be corrected.",
            "Identify a decision where you need wisdom, then ask for it and seek trustworthy counsel.",
            "God, grant me wisdom and a teachable spirit."),
        Devotional("Psalms 46:10", "Be still",
            "The psalm speaks of God's sovereignty amid turmoil. Its call to be still reminds us that we are not responsible for controlling everything. In quietness we can remember who God is and release the pressure to have every problem solved immediately.",
            "Spend a few minutes in silence, letting this verse shape your attention.",
            "Lord, quiet my restless heart and help me remember your greatness."),
        Devotional("Galatians 5:22", "Cultivating good fruit",
            "Paul describes the fruit of the Spirit through qualities seen in relationships and character. Growth often becomes visible in small responses: patience when interrupted, kindness when tired, or joy shared with another person. Fruit develops as a life is nurtured.",
            "Choose one quality from Galatians 5:22–23 to practice intentionally today.",
            "Holy Spirit, nurture good fruit in me, especially when it is difficult."),
        Devotional("Micah 6:8", "Walk humbly",
            "Micah brings justice, mercy and humility together. Faithfulness is not limited to religious words; it reaches into the way we treat others and use our influence. A humble walk with God can make us more attentive to fairness and compassion.",
            "Look for one opportunity to treat someone more fairly or mercifully.",
            "God, guide me to act justly, love mercy and walk humbly with you."),
        Devotional("John 15:5", "Stay connected",
            "Jesus uses the image of a vine and branches to speak of dependence on him. A branch receives life rather than producing it independently. Daily attention to prayer and Scripture can remind us that spiritual growth is relational, not merely a task to complete.",
            "Pause before your busiest activity and spend a moment acknowledging your dependence on Christ.",
            "Jesus, help me remain close to you and bear fruit through your grace."),
        Devotional("Proverbs 3:5", "Trust beyond understanding",
            "This proverb calls for wholehearted trust rather than relying solely on our own understanding. It need not mean abandoning careful thought or counsel. It invites humility: admitting that our perspective is limited while seeking God's wisdom.",
            "Where are you holding tightly to your preferred outcome? Bring that situation to God.",
            "Lord, help me trust you while seeking wisdom and acting responsibly."),
        Devotional("Ephesians 4:32", "Choose kindness",
            "Paul links kindness and forgiveness with the grace believers have received. In everyday disagreement, a gentle response may open room for understanding. Forgiveness can be pursued wisely without denying harm or abandoning appropriate boundaries.",
            "Consider a relationship where your words could become more compassionate.",
            "Father, make me kind and wise, and help me offer mercy without ignoring truth."),
        Devotional("Lamentations 3:23", "Mercy for a new morning",
            "In the middle of grief, Lamentations speaks of renewed mercy and faithfulness. Hope here does not erase lament; it sits alongside honest sorrow. A new morning can be an invitation to receive grace without pretending that yesterday was easy.",
            "Name one difficulty honestly and one small sign of care you noticed today.",
            "Faithful God, thank you for mercy that meets me in both joy and sorrow."),
        Devotional("Hebrews 12:1", "Run with endurance",
            "Hebrews pictures faith as a race that requires endurance. The image directs attention to what weighs us down and what helps us persevere. A steady journey does not require rushing; it requires continuing with purpose.",
            "Choose one unnecessary burden or distraction to set aside for today.",
            "Lord, help me persevere with patience and keep my attention on what matters."),
        Devotional("Colossians 3:23", "Work with purpose",
            "Paul encourages wholehearted work in the context of ancient household relationships. His words can invite integrity in the responsibilities we rightly undertake, without justifying exploitation or ignoring limits. Ordinary tasks can become opportunities to serve faithfully.",
            "Complete one necessary task with attention and care, even if nobody notices.",
            "God, give my work integrity, purpose and a generous spirit."),
        Devotional("Psalms 34:18", "Near to the brokenhearted",
            "The psalm speaks of God's nearness to people who are hurting. It makes room for grief rather than requiring constant cheerfulness. Faith can include tears, honest prayer and receiving support from people who care.",
            "If someone you know is hurting, check in with them gently; if you are hurting, reach toward trusted support.",
            "Lord, draw near to those who grieve, and teach me to offer patient care."),
        Devotional("Matthew 6:33", "First things first",
            "Jesus redirects attention toward God's kingdom and righteousness in a teaching about worry and daily needs. His invitation asks us to examine the priorities governing our lives. Seeking God's reign can shape what we pursue and how we pursue it.",
            "Review today's priorities and make space for one act of faithful service.",
            "Father, help me seek your kingdom in the practical decisions of my day."),
        Devotional("1 Peter 5:7", "You do not carry it alone",
            "Peter invites believers to cast their cares on God because he cares for them. The verse does not require us to hide our concerns. Bringing our burdens to God can help us admit our need and remain open to wise support.",
            "Write down what feels burdensome and turn that list into an honest prayer.",
            "God, I bring my worries to you. Help me receive care and take the next wise step."),
        Devotional("Psalms 100:4", "Practice thanksgiving",
            "Psalm 100 calls God's people into worship with thanksgiving. Gratitude makes us attentive to gifts that may otherwise pass unnoticed. It is something we can practice in both ordinary and extraordinary moments, without denying what is difficult.",
            "Name three specific things you are thankful for today.",
            "Lord, open my eyes to your goodness and teach me a grateful heart."),
        Devotional("2 Corinthians 12:9", "Grace in weakness",
            "Paul reflects on weakness and the sufficiency of Christ's grace. His testimony challenges the assumption that faithfulness means appearing strong at every moment. Our limitations can become places of honesty, dependence and mutual support.",
            "Acknowledge one limitation and consider what help or rest you need.",
            "Jesus, let your grace sustain me and help me be honest about my weakness."),
        Devotional("Joshua 1:9", "Courage for your calling",
            "God's words to Joshua come as he faces leadership after Moses. Courage is linked to God's presence and the responsibilities before him. We can draw encouragement from this story while recognizing the particular calling given to Joshua.",
            "Identify one responsibility you have been avoiding and take a manageable first step.",
            "Lord, give me courage to do what is right and wisdom to do it well."),
        Devotional("Romans 15:13", "Hope that sustains",
            "Paul prays that the God of hope will fill believers with joy and peace as they trust him. Hope is not an insistence that every problem will end as we expect. It is a deeper confidence that God's goodness gives meaning to faithful living.",
            "Offer a word of encouragement to someone who is waiting or struggling.",
            "God of hope, sustain me with your peace and make me a source of encouragement."),
        Devotional("James 1:19", "Listen before speaking",
            "James connects attentive listening and careful speech with a life shaped by God's righteousness. Conversations can become occasions for kindness when we pause long enough to understand another person's perspective.",
            "During one conversation today, listen without planning your reply until the other person finishes.",
            "Lord, give me patient ears, thoughtful words and a gentle response."),
        Devotional("John 14:27", "Receive Christ's peace",
            "Jesus speaks about peace to his disciples as they face uncertainty. His peace is not measured solely by comfortable circumstances. It offers reassurance amid change and invites a life of trust even when we do not understand everything.",
            "Pause when you feel unsettled and read this promise again.",
            "Jesus, help me receive your peace and respond to uncertainty with trust."),
        Devotional("Psalms 23:1", "The shepherd's care",
            "The psalm begins with the image of God as shepherd. A shepherd guides, provides and watches over the flock. In a world that encourages self-sufficiency, the image draws our attention toward care, guidance and trust.",
            "Reflect on one way you have received guidance or care, and give thanks.",
            "Lord, shepherd my steps and help me trust your care."),
        Devotional("1 Thessalonians 5:17", "Make prayer a rhythm",
            "Paul's short instruction invites believers to make prayer a continuing part of life. This does not require every moment to be filled with spoken words. It can involve returning to God throughout the day in gratitude, petition and quiet attention.",
            "Choose a regular moment in your day as a reminder to pause in prayer.",
            "Father, help me return to you throughout the ordinary moments of my day."),
        Devotional("Matthew 11:29", "Learn the gentle way",
            "Jesus invites those who are burdened to learn from him, describing himself as gentle and humble in heart. His teaching challenges harshness and self-importance. We can practice gentleness with ourselves and others as we learn his way.",
            "Respond gently to one mistake today, whether it is yours or someone else's.",
            "Jesus, teach me your humility and gentleness."),
        Devotional("Hebrews 10:24", "Encourage one another",
            "Hebrews urges the community to consider how to spur one another toward love and good deeds. Spiritual growth is not an entirely solitary journey. Encouragement becomes meaningful when it strengthens another person's ability to live faithfully.",
            "Send a sincere message encouraging someone in a good thing they are doing.",
            "Lord, help me strengthen others through my words and actions."),
        Devotional("Psalms 37:5", "Commit your way",
            "The psalm encourages trust in God while speaking to frustration over wrongdoing. Committing our way to him means more than wishing for a preferred result. It invites us to place our conduct and concerns before God and continue doing what is right.",
            "Bring an unresolved concern to God and identify one responsible action you can take.",
            "Lord, I commit my plans and concerns to you. Guide my actions with patience."),
        Devotional("Proverbs 15:1", "Words that make room for peace",
            "Proverbs observes that the way we speak can either soften or intensify conflict. Gentleness is not the same as avoiding necessary truth. It is the discipline of choosing words that respect others and make understanding more possible.",
            "Before replying to a frustrating message, pause and choose a thoughtful tone.",
            "God, guide my speech so that my words are truthful, patient and kind."),
        Devotional("John 13:34", "Love as Jesus loved",
            "Jesus gives his disciples a command to love one another in light of his own love for them. Love is made practical in attention, sacrifice and ordinary acts of care. We can ask what another person genuinely needs rather than assuming we already know.",
            "Ask someone how you can support them and listen to their answer.",
            "Jesus, teach me to love with the humility and care you show."),
        Devotional("Psalms 121:2", "Where help comes from",
            "Psalm 121 directs the pilgrim's confidence toward the Maker of heaven and earth. The song gives words for a journey in which we cannot foresee every difficulty. Trust in God can accompany practical care, preparation and receiving help.",
            "Begin a task or journey with a brief prayer for guidance and protection.",
            "Creator God, be my help as I travel through today's responsibilities."),
        Devotional("Romans 8:38", "Held in love",
            "Near the close of Romans 8, Paul lists forces that cannot separate believers from God's love in Christ. His confidence is spoken in the context of suffering, not a promise that suffering will never happen. The assurance invites steadfast trust.",
            "Read Romans 8:38–39 slowly and reflect on the assurance it offers.",
            "Lord, remind me of your faithful love, especially when I feel uncertain."),
        Devotional("Ephesians 2:10", "Created for good work",
            "Paul speaks of believers as God's workmanship, created in Christ for good works. Service follows grace; it does not purchase it. This perspective can free us to do good with gratitude rather than treating every act as a measure of our worth.",
            "Do one helpful thing you are equipped to do today, gratefully and without comparison.",
            "Father, guide me toward the good work you call me to do."),
        Devotional("Luke 6:36", "Mercy in action",
            "Jesus points his hearers toward the Father's mercy. Mercy concerns the way we respond to people who may not benefit us in return. It asks us to recognize another person's dignity while exercising wisdom and healthy boundaries.",
            "Offer a patient, respectful response to someone you might otherwise dismiss.",
            "Father, help me show mercy and treat people with dignity."),
        Devotional("Psalms 27:1", "Remember your refuge",
            "David's song describes God as light, salvation and strength amid danger. It gives language to trust without denying the reality of fear. We can bring fear into prayer while seeking the help and safety we need.",
            "When fear arises today, name it honestly and remember this verse.",
            "Lord, be my refuge and guide me toward courage and wise support."),
        Devotional("1 Corinthians 13:4", "Patient love",
            "Paul describes love not merely as a feeling but through recognizable actions and attitudes. His words invite us to examine how love behaves when we are tired, hurried or disappointed. Patience and kindness can be practiced in small ways.",
            "Offer someone your undivided attention for a few minutes.",
            "Lord, grow patience and kindness in my relationships."),
        Devotional("2 Timothy 1:7", "A spirit of courage",
            "Paul encourages Timothy in his calling, pointing toward power, love and self-discipline. Courage guided by love is different from recklessness or aggression. It includes the strength to speak thoughtfully and act with integrity.",
            "Practice one act of courage that is also loving and responsible.",
            "God, strengthen me to act with love, courage and self-control."),
        Devotional("Psalms 139:23", "An honest heart",
            "The psalmist asks God to search the heart. Such prayer makes room for self-examination rather than defensiveness. We can reflect on our motives with honesty, trusting that growth is possible through grace.",
            "Review a recent choice and ask what motive shaped your response.",
            "Lord, search my heart gently and lead me toward truth and faithfulness."),
        Devotional("Philippians 2:4", "Look beyond yourself",
            "Paul calls believers to consider the concerns of others. This invitation does not require neglect of our own legitimate needs. It encourages attention to the lives around us and a willingness to make room for another person's good.",
            "Ask someone about a concern that matters to them, and give their answer careful attention.",
            "Jesus, help me see beyond my own interests and care for others wisely."),
        Devotional("Matthew 7:24", "Build on what you hear",
            "Jesus compares hearing and doing his words with building on a firm foundation. Reflection alone is not the end of discipleship. Faith becomes concrete when we allow what we learn to shape the way we live.",
            "Choose one teaching of Jesus you've read recently and put it into practice today.",
            "Lord, make me not only a hearer but a faithful doer of your word."),
        Devotional("Psalms 118:24", "Receive this day",
            "The psalm celebrates God's saving action and invites rejoicing. We need not force ourselves to feel happy at every moment to appreciate a gift. We can receive today as an opportunity for prayer, gratitude and meaningful action.",
            "Notice one ordinary moment of beauty and give thanks for it.",
            "God, help me receive this day with attention, gratitude and hope."),
        Devotional("Colossians 3:13", "Room for patience",
            "Paul urges a community to bear with and forgive one another. Community life includes difference, misunderstandings and unmet expectations. Patience can help us address tension honestly without treating another person's mistake as their whole identity.",
            "Consider one irritation you can approach with greater patience.",
            "Father, help me be patient, forgiving and honest in my relationships."),
        Devotional("Hebrews 4:16", "Come with confidence",
            "Hebrews describes approaching the throne of grace to receive mercy and help. This invitation offers reassurance that we can come before God with our needs. Prayer does not require polished language or a flawless record.",
            "Pray about something you have been reluctant to bring before God.",
            "Lord, thank you for welcoming me to seek mercy and grace."),
        Devotional("Psalms 51:10", "A clean heart",
            "This psalm is a prayer of repentance that recognizes the need for inward renewal. Confession can become a beginning rather than an excuse for despair. Where we have caused harm, prayer can also lead toward accountability and repair.",
            "Acknowledge one wrong honestly and consider a wise, practical step toward repair.",
            "God, renew my heart and guide me toward sincere repentance."),
        Devotional("1 Corinthians 10:31", "Faith in ordinary moments",
            "Paul connects ordinary choices with the glory of God in a discussion of food, conscience and consideration for others. Faith can reach into daily decisions, not just public acts of worship. We can act with integrity and awareness of how our choices affect others.",
            "Approach an ordinary responsibility with renewed attention to God and those it affects.",
            "Father, let my daily choices reflect gratitude, integrity and care."),
        Devotional("Isaiah 26:3", "Steady attention",
            "Isaiah links peace with steadfast trust. Our minds may still become distracted by uncertainty, and returning our attention to God may take practice. Scripture and prayer can become habits that help us remember where our trust lies.",
            "Whenever you notice your thoughts racing, pause briefly and return to this verse.",
            "Lord, help me turn my attention toward you with patience and trust."),
        Devotional("Mark 10:45", "Serve rather than be served",
            "Jesus contrasts the desire for status with the path of service. Service grounded in love does not make someone's dignity less important. It shows that influence can be used to care for others rather than to demand recognition.",
            "Use one skill or opportunity you have to lighten someone else's load.",
            "Jesus, teach me to serve with a humble and willing heart."),
        Devotional("Ecclesiastes 3:1", "Seasons of life",
            "Ecclesiastes reflects on the different times and experiences of human life. Not every season looks productive, joyful or settled. Wisdom includes recognizing that life changes and learning how to respond honestly to the moment we are in.",
            "Name the season you are in and identify one appropriate next step.",
            "God, grant me wisdom to live faithfully in this season."),
        Devotional("Romans 12:12", "Faithful in the waiting",
            "Paul brings hope, patience in trouble and continuing prayer together. The verse recognizes that difficulty and waiting are part of life. We can cultivate a steady rhythm of prayer and practical faithfulness without expecting immediate results.",
            "Choose one small act of faithfulness to continue while you wait.",
            "Lord, sustain my hope, patience and attention to prayer."),
        Devotional("Proverbs 4:23", "Guard what shapes you",
            "Proverbs connects the heart with the direction of life. What we return to repeatedly can influence our attitudes, words and choices. Guarding the heart can include making thoughtful decisions about what receives our attention.",
            "Consider a habit that shapes your thoughts and make room for something life-giving.",
            "Father, help me care for my inner life and choose what leads toward wisdom."),
        Devotional("Luke 11:9", "Keep seeking",
            "Jesus teaches his disciples about prayer through images of asking, seeking and knocking. His words encourage persistence and trust in the Father's goodness. We can keep bringing our needs to God while remaining open to what we learn along the way.",
            "Return to one prayer you have been carrying, with patience and trust.",
            "Father, teach me to seek you sincerely and persist in prayer."),
        Devotional("Psalms 90:12", "Use time wisely",
            "The psalm asks God for wisdom in light of the brevity of human life. Learning to number our days can encourage attentiveness rather than constant hurry. Time becomes precious when we use it in ways that reflect love, care and purpose.",
            "Choose one meaningful use of your time today and make space for it.",
            "Lord, teach me wisdom in how I use the time entrusted to me."),
        Devotional("Galatians 6:9", "Keep doing good",
            "Paul encourages perseverance in doing good even when results are slow. Faithful service can be tiring, and little acts of kindness may remain unseen. The verse invites endurance while reminding us that growth has its own season.",
            "Continue one worthwhile act of care, and allow yourself appropriate rest.",
            "God, strengthen me to persevere in doing good with patience."),
        Devotional("John 8:12", "Walk in the light",
            "Jesus describes himself as the light of the world. The image invites us to follow him rather than remain guided only by confusion or self-interest. Walking in the light can involve seeking truth and choosing integrity when it is uncomfortable.",
            "Identify one choice where honest and loving action would reflect your faith.",
            "Jesus, guide me by your light and teach me to walk in truth."),
        Devotional("1 John 1:9", "Confess and begin again",
            "John speaks of confession and God's faithfulness to forgive and cleanse. Honest confession need not become endless self-condemnation. It can make room for receiving mercy and taking responsible steps to change.",
            "Bring one failure honestly to God and consider what change is needed.",
            "Faithful God, forgive me and help me walk in renewed integrity."),
        Devotional("Psalms 19:14", "Words and thoughts",
            "The psalm closes by asking that speech and inward meditation be pleasing to God. The prayer joins our visible actions with what happens privately in the heart. We can bring both our words and our motives into attentive reflection.",
            "Before a conversation, ask that your words and intentions be thoughtful and kind.",
            "Lord, guide my speech and meditation toward what is good."),
        Devotional("1 Peter 4:10", "Gifts for service",
            "Peter encourages believers to use their gifts to serve one another as stewards of grace. Gifts are not merely personal achievements; they can support a community. We can notice what we are able to offer without comparing our role with someone else's.",
            "Identify one ability you can use to help someone today.",
            "God, help me use the gifts I have received with generosity and care."),
        Devotional("Jude 1:21", "Stay in God's love",
            "Jude calls the community to remain in God's love while looking toward mercy. The letter's exhortation encourages faithfulness in the face of troubling influences. Daily prayer, attention to Scripture and compassion can help us nurture a steady life of faith.",
            "Choose one habit that helps you remain attentive to God's love and practice it today.",
            "Lord, keep my heart attentive to your love and merciful toward others."),
    )


    def devotional_for(day: date) -> Devotional:
        """Use a stable anchor and a 60-day rotation rather than random reruns."""
        return DEVOTIONALS[(day - date(2026, 12, 23)).days % len(DEVOTIONALS)]


    def reading_streak(completed_days: Iterable[str], today: date) -> int:
        """Consecutive completed dates ending today, or yesterday if today isn't complete."""
        done = set(completed_days)
        cursor = today if today.isoformat() in done else today - timedelta(days=1)
        count = 0
        while cursor.isoformat() in done:
            count += 1
            cursor -= timedelta(days=1)
        return count

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# DAILY STORE
# ===========================================================================
def _section_daily_store(_modules, _asset_root):
    """Local SQLite tables for devotional completion and personal prayer journal.

The previous app_state table is untouched. Each change is transactional, and
connections are closed after use. No journal contents are sent to web services.
"""
    from contextlib import contextmanager, closing
    from datetime import date
    import sqlite3

    database_path = _modules['persistent_store'].database_path

    CATEGORIES = (
        "Personal growth", "Family & friends", "Thanksgiving", "Work & studies",
        "Health & wellbeing", "Church & community", "Other",
    )
    STATUSES = ("Praying", "Answered")


    @contextmanager
    def _connection():
        path = database_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                conn.execute("""CREATE TABLE IF NOT EXISTS devotional_completion (
                reading_date TEXT PRIMARY KEY,
                completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
                conn.execute("""CREATE TABLE IF NOT EXISTS prayer_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                category TEXT NOT NULL,
                scripture_ref TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK(status IN ('Praying','Answered')),
                answer_note TEXT NOT NULL DEFAULT '',
                answered_date TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
                yield conn


    def _day(value):
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, str):
            return date.fromisoformat(value).isoformat()
        raise ValueError("A valid date is needed.")


    def completed_days():
        with _connection() as conn:
            return {row["reading_date"] for row in conn.execute("SELECT reading_date FROM devotional_completion")}


    def set_completed(day, done):
        value = _day(day)
        with _connection() as conn:
            if done:
                conn.execute("INSERT OR IGNORE INTO devotional_completion(reading_date) VALUES (?)", (value,))
            else:
                conn.execute("DELETE FROM devotional_completion WHERE reading_date = ?", (value,))


    def _clean(title, body, category, scripture_ref, status, answer_note):
        title, body, scripture_ref, answer_note = (value.strip() for value in (title, body, scripture_ref, answer_note))
        if not title or not body:
            raise ValueError("Enter a title and a prayer or reflection.")
        if len(title) > 120 or len(body) > 10000 or len(scripture_ref) > 100 or len(answer_note) > 5000:
            raise ValueError("One of the journal fields is too long.")
        if category not in CATEGORIES or status not in STATUSES:
            raise ValueError("Choose a valid category and prayer status.")
        return title, body, category, scripture_ref, status, answer_note


    def list_prayers():
        with _connection() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM prayer_journal ORDER BY entry_date DESC, id DESC")]


    def get_prayer(entry_id):
        with _connection() as conn:
            row = conn.execute("SELECT * FROM prayer_journal WHERE id = ?", (entry_id,)).fetchone()
            return dict(row) if row else None


    def create_prayer(entry_date, title, body, category, scripture_ref="", status="Praying", answer_note=""):
        values = _clean(title, body, category, scripture_ref, status, answer_note)
        answered_date = date.today().isoformat() if status == "Answered" else None
        with _connection() as conn:
            cursor = conn.execute("""INSERT INTO prayer_journal
            (entry_date,title,body,category,scripture_ref,status,answer_note,answered_date)
            VALUES (?,?,?,?,?,?,?,?)""", (_day(entry_date), *values, answered_date))
            return cursor.lastrowid


    def update_prayer(entry_id, entry_date, title, body, category, scripture_ref="", status="Praying", answer_note=""):
        values = _clean(title, body, category, scripture_ref, status, answer_note)
        with _connection() as conn:
            row = conn.execute("SELECT answered_date FROM prayer_journal WHERE id = ?", (entry_id,)).fetchone()
            if row is None:
                raise ValueError("This prayer entry no longer exists.")
            answered_date = (row["answered_date"] or date.today().isoformat()) if status == "Answered" else None
            conn.execute("""UPDATE prayer_journal SET entry_date=?, title=?, body=?, category=?,
            scripture_ref=?, status=?, answer_note=?, answered_date=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?""", (_day(entry_date), *values, answered_date, entry_id))


    def set_prayer_status(entry_id, status):
        if status not in STATUSES:
            raise ValueError("Choose a valid prayer status.")
        with _connection() as conn:
            row = conn.execute("SELECT answered_date FROM prayer_journal WHERE id = ?", (entry_id,)).fetchone()
            if row is None:
                raise ValueError("This prayer entry no longer exists.")
            answered_date = (row["answered_date"] or date.today().isoformat()) if status == "Answered" else None
            conn.execute("""UPDATE prayer_journal SET status=?, answered_date=?, updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                         (status, answered_date, entry_id))


    def delete_prayer(entry_id):
        with _connection() as conn:
            conn.execute("DELETE FROM prayer_journal WHERE id = ?", (entry_id,))

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# GROWTH LOGIC
# ===========================================================================
def _section_growth_logic(_modules, _asset_root):
    """Pure scheduling and recall helpers for the local Bible companion."""
    from datetime import date, timedelta
    from difflib import SequenceMatcher
    from collections import defaultdict
    tokens = _modules['bible_content'].tokens

    REVIEW_INTERVALS = (1, 3, 7, 14, 30, 60)
    RATINGS = ("Again", "Hard", "Remembered")
    WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


    def schedule_chapters(books, selected_books, per_day, start, weekdays=range(7)):
        """Build a chapter-by-chapter canonical schedule with chosen reading days."""
        if not isinstance(start, date) or type(per_day) is not int or not 1 <= per_day <= 20:
            raise ValueError("Choose a start date and 1–20 chapters per reading day.")
        days = set(weekdays)
        if not days or not days.issubset(range(7)):
            raise ValueError("Choose at least one reading day.")
        selected = set(selected_books)
        known = {name for name, _ in books}
        if not selected or not selected.issubset(known):
            raise ValueError("Choose at least one Bible book.")
        chapters = [(book, chapter) for book, count in books if book in selected
                    for chapter in range(1, count + 1)]
        day = start
        result = []
        try:
            for index, (book, chapter) in enumerate(chapters):
                if index % per_day == 0:
                    if index:
                        day += timedelta(days=1)
                    while day.weekday() not in days:
                        day += timedelta(days=1)
                result.append({"book": book, "chapter": chapter, "scheduled_date": day.isoformat()})
        except OverflowError as exc:
            raise ValueError("The schedule exceeds the supported calendar.") from exc
        return result


    def group_schedule(items):
        groups = defaultdict(list)
        for item in items:
            groups[item["scheduled_date"]].append(item)
        return list(groups.items())


    def next_review(stage, rating, today):
        if type(stage) is not int or not 0 <= stage <= len(REVIEW_INTERVALS):
            raise ValueError("Invalid review stage.")
        if rating not in RATINGS:
            raise ValueError("Choose a review rating.")
        if rating == "Again":
            return 0, today
        if rating == "Hard":
            return max(0, stage - 1), today + timedelta(days=1)
        return min(stage + 1, len(REVIEW_INTERVALS)), today + timedelta(days=REVIEW_INTERVALS[min(stage, len(REVIEW_INTERVALS)-1)])


    def recall_comparison(expected, answer):
        """Case/punctuation-insensitive word-sequence similarity, not a spiritual assessment."""
        reference, submitted = tokens(expected), tokens(answer)
        return int(round(100 * SequenceMatcher(None, reference, submitted, autojunk=False).ratio()))

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# GROWTH STORE
# ===========================================================================
def _section_growth_store(_modules, _asset_root):
    """Additive SQLite storage for personalized plans and memory cards."""
    from contextlib import contextmanager, closing
    from datetime import date
    import sqlite3
    database_path = _modules['persistent_store'].database_path
    schedule_chapters = _modules['growth_logic'].schedule_chapters
    next_review = _modules['growth_logic'].next_review
    VERSIONS = _modules['bible_content'].VERSIONS


    @contextmanager
    def _connection():
        path = database_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                conn.execute("""CREATE TABLE IF NOT EXISTS personal_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, start_date TEXT NOT NULL,
                chapters_per_day INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
                conn.execute("""CREATE TABLE IF NOT EXISTS personal_plan_chapters (
                plan_id INTEGER NOT NULL REFERENCES personal_plans(id) ON DELETE CASCADE,
                position INTEGER NOT NULL, book TEXT NOT NULL,
                chapter INTEGER NOT NULL, scheduled_date TEXT NOT NULL,
                completed_date TEXT,
                PRIMARY KEY(plan_id, position)
            )""")
                conn.execute("""CREATE TABLE IF NOT EXISTS memory_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference TEXT NOT NULL, version TEXT NOT NULL, verse_text TEXT NOT NULL,
                created_date TEXT NOT NULL, due_date TEXT NOT NULL,
                stage INTEGER NOT NULL DEFAULT 0,
                review_count INTEGER NOT NULL DEFAULT 0,
                last_review TEXT, UNIQUE(reference, version)
            )""")
                yield conn


    def create_plan(title, books, selected_books, per_day, start, weekdays):
        title = title.strip()
        if not title or len(title) > 100:
            raise ValueError("Enter a plan title (up to 100 characters).")
        schedule = schedule_chapters(books, selected_books, per_day, start, weekdays)
        with _connection() as conn:
            pk = conn.execute("INSERT INTO personal_plans(title,start_date,chapters_per_day) VALUES(?,?,?)",
                              (title, start.isoformat(), per_day)).lastrowid
            conn.executemany("""INSERT INTO personal_plan_chapters
            (plan_id,position,book,chapter,scheduled_date) VALUES(?,?,?,?,?)""",
                [(pk, i, row["book"], row["chapter"], row["scheduled_date"]) for i,row in enumerate(schedule)])
            return pk


    def list_plans():
        with _connection() as conn:
            return [dict(r) for r in conn.execute("""SELECT p.*, COUNT(c.position) AS total,
            COUNT(c.completed_date) AS completed, MIN(c.scheduled_date) AS first_day,
            MAX(c.scheduled_date) AS last_day
            FROM personal_plans p JOIN personal_plan_chapters c ON c.plan_id=p.id
            GROUP BY p.id ORDER BY p.id DESC""")]


    def plan_chapters(plan_id):
        with _connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM personal_plan_chapters WHERE plan_id=? ORDER BY position", (plan_id,))]


    def set_chapter_complete(plan_id, position, done, today=None):
        day = (today or date.today()).isoformat() if done else None
        with _connection() as conn:
            cursor = conn.execute("""UPDATE personal_plan_chapters
            SET completed_date=CASE WHEN ? IS NULL THEN NULL ELSE COALESCE(completed_date, ?) END
            WHERE plan_id=? AND position=?""", (day, day, plan_id, position))
            if cursor.rowcount != 1:
                raise ValueError("This reading is no longer in your plan.")


    def delete_plan(plan_id):
        with _connection() as conn:
            conn.execute("DELETE FROM personal_plans WHERE id=?", (plan_id,))


    def add_card(reference, version, verse_text, today=None):
        reference, verse_text = reference.strip(), verse_text.strip()
        if not reference or not verse_text or len(reference)>100 or len(verse_text)>12000 or version not in VERSIONS:
            raise ValueError("A valid Scripture reference, translation and verse text are needed.")
        today = (today or date.today()).isoformat()
        with _connection() as conn:
            conn.execute("""INSERT OR IGNORE INTO memory_cards(reference,version,verse_text,created_date,due_date)
                        VALUES(?,?,?,?,?)""", (reference,version,verse_text,today,today))
            return conn.execute("SELECT id FROM memory_cards WHERE reference=? AND version=?", (reference,version)).fetchone()[0]


    def list_cards():
        with _connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM memory_cards ORDER BY due_date,id")]


    def get_card(card_id):
        with _connection() as conn:
            row = conn.execute("SELECT * FROM memory_cards WHERE id=?", (card_id,)).fetchone()
            return dict(row) if row else None


    def review_card(card_id, rating, today=None):
        today = today or date.today()
        with _connection() as conn:
            # Serialize read-and-update so repeated concurrent reviews do not overwrite each other.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT stage FROM memory_cards WHERE id=?", (card_id,)).fetchone()
            if row is None:
                raise ValueError("This verse is no longer in your memory library.")
            stage, due = next_review(row["stage"], rating, today)
            conn.execute("""UPDATE memory_cards SET stage=?,due_date=?,review_count=review_count+1,last_review=?
                        WHERE id=?""", (stage,due.isoformat(),today.isoformat(),card_id))
        return due


    def delete_card(card_id):
        with _connection() as conn:
            conn.execute("DELETE FROM memory_cards WHERE id=?", (card_id,))

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# NOTEBOOK STORE
# ===========================================================================
def _section_notebook_store(_modules, _asset_root):
    """Permanent, additive storage for sermon notes and Bible studies."""
    from contextlib import contextmanager, closing
    from datetime import date
    import json
    import sqlite3
    database_path = _modules['persistent_store'].database_path
    VERSIONS = _modules['bible_content'].VERSIONS

    KINDS = ("Bible study", "Sermon", "Personal reflection")


    @contextmanager
    def _connection():
        path = database_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("""CREATE TABLE IF NOT EXISTS study_notebook (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            study_date TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL,
            speaker TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL, references_json TEXT NOT NULL DEFAULT '[]',
            version TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
            yield conn


    def _validate(study_date, title, kind, speaker, tags, body, references, version):
        title, speaker, tags, body = (v.strip() for v in (title, speaker, tags, body))
        if not title or not body:
            raise ValueError("Enter a title and your study notes.")
        if len(title)>150 or len(speaker)>200 or len(tags)>250 or len(body)>50000:
            raise ValueError("One of your note fields is too long.")
        if kind not in KINDS or version not in VERSIONS:
            raise ValueError("Choose a valid note type and translation.")
        if not isinstance(references, (list, tuple)) or len(references)>20 or any(
            not isinstance(r,str) or not r.strip() or len(r)>100 for r in references):
            raise ValueError("Choose up to 20 valid Scripture references.")
        refs=list(dict.fromkeys(r.strip() for r in references))
        day=study_date if isinstance(study_date,date) else date.fromisoformat(study_date)
        return day.isoformat(),title,kind,speaker,tags,body,json.dumps(refs,ensure_ascii=False),version


    def save_note(study_date, title, kind, speaker, tags, body, references, version, note_id=None):
        values=_validate(study_date,title,kind,speaker,tags,body,references,version)
        with _connection() as conn:
            if note_id is None:
                return conn.execute("""INSERT INTO study_notebook
                (study_date,title,kind,speaker,tags,body,references_json,version)
                VALUES(?,?,?,?,?,?,?,?)""", values).lastrowid
            result=conn.execute("""UPDATE study_notebook SET study_date=?,title=?,kind=?,speaker=?,tags=?,
            body=?,references_json=?,version=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""", (*values,note_id))
            if result.rowcount!=1:
                raise ValueError("This notebook entry no longer exists.")
            return note_id


    def _row(row):
        if row is None:
            return None
        item=dict(row)
        item["references"]=json.loads(item.pop("references_json"))
        return item


    def list_notes():
        with _connection() as conn:
            return [_row(r) for r in conn.execute("SELECT * FROM study_notebook ORDER BY study_date DESC,id DESC")]


    def get_note(note_id):
        with _connection() as conn:
            return _row(conn.execute("SELECT * FROM study_notebook WHERE id=?", (note_id,)).fetchone())


    def count_notes():
        with _connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM study_notebook").fetchone()[0]


    def delete_note(note_id):
        with _connection() as conn:
            conn.execute("DELETE FROM study_notebook WHERE id=?", (note_id,))

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# SCHOLAR LOGIC
# ===========================================================================
def _section_scholar_logic(_modules, _asset_root):
    """Pure helpers for translation comparison, notebook references and dashboard counts."""
    from datetime import date, timedelta
    import re
    corpus = _modules['bible_content']


    def code_for(book, books):
        return corpus.CODES[[b for b,_ in books].index(book)]


    def comparison_rows(parsed, versions, books):
        if len(versions)<2 or len(versions)>5 or len(set(versions))!=len(versions):
            raise ValueError("Choose between two and five distinct translations.")
        code=code_for(parsed["book"],books)
        editions={version:{v["verse"]:v["text"] for v in corpus.local_verses(
                    version,code,parsed["chapter"],parsed["verse"],parsed["end"])} for version in versions}
        numbers=sorted(set().union(*(set(items) for items in editions.values())))
        if not numbers:
            raise ValueError("No verses were found for that passage in the selected editions.")
        return [{"verse":number,"texts":{version:editions[version].get(number) for version in versions}}
                for number in numbers]


    def normalize_references(text, version, parse_ref, books):
        references=[]
        for raw in re.split(r"[;\n]+",text):
            raw=raw.strip()
            if not raw:
                continue
            parsed=parse_ref(raw)
            if not parsed:
                raise ValueError(f"Invalid Scripture reference: {raw[:100]}")
            code=code_for(parsed["book"],books)
            verses=corpus.local_verses(version,code,parsed["chapter"],parsed["verse"],parsed["end"])
            if not verses or (parsed["verse"] is not None and
                    (verses[0]["verse"]!=parsed["verse"] or verses[-1]["verse"]!=(parsed["end"] or parsed["verse"]))):
                raise ValueError(f"{parsed['reference']} is not fully available in {version.upper()}. Check the reference or select another translation.")
            if parsed["reference"] not in references:
                references.append(parsed["reference"])
            if len(references)>20:
                raise ValueError("Attach at most 20 distinct Scripture references.")
        return references


    def note_markdown(note):
        lines=[f"# {note['title']}","",f"Date: {note['study_date']}",f"Type: {note['kind']}"]
        if note["speaker"]:
            lines.append(f"Speaker / source: {note['speaker']}")
        if note["tags"]:
            lines.append(f"Tags: {note['tags']}")
        if note["references"]:
            lines.extend(["","## Scripture references","",*(f"- {r} ({note['version'].upper()})" for r in note["references"])])
        lines.extend(["","## Notes","",note["body"],""])
        return "\n".join(lines)


    def dashboard_counts(today, devotional_days, prayers, cards, plans, chapters, notes, marks, guided_days):
        reading_streak = _modules['daily_devotions'].reading_streak
        today_s=today.isoformat()
        dates=[(today-timedelta(days=offset)).isoformat() for offset in range(6,-1,-1)]
        return {
            "date":today_s,"devotion_today":today_s in devotional_days,
            "streak":reading_streak(devotional_days,today),"devotions":len(devotional_days),
            "prayers":len(prayers),"answered":sum(p["status"]=="Answered" for p in prayers),
            "praying":sum(p["status"]=="Praying" for p in prayers),
            "cards":len(cards),"due_cards":sum(c["due_date"]<=today_s for c in cards),
            "reviews":sum(c["review_count"] for c in cards),
            "plans":len(plans),"chapters_done":sum(p["completed"] for p in plans),
            "chapters_total":sum(p["total"] for p in plans),
            "chapters_due":sum(r["scheduled_date"]<=today_s and not r["completed_date"] for r in chapters),
            "chapters_today":sum(r["completed_date"]==today_s for r in chapters),
            "guided_days":guided_days,"notebook":notes,"saved_verses":marks,
            "week":[{"date":d,"chapters":sum(r["completed_date"]==d for r in chapters),
                     "devotional":d in devotional_days} for d in dates],
        }

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# SCHOLAR UI
# ===========================================================================
def _section_scholar_ui(_modules, _asset_root):
    """Local translation comparison, notebook editor and personal overview."""
    from datetime import date
    import html
    import re
    import sqlite3

    import streamlit as st
    corpus = _modules['bible_content']
    comparison_rows = _modules['scholar_logic'].comparison_rows
    normalize_references = _modules['scholar_logic'].normalize_references
    note_markdown = _modules['scholar_logic'].note_markdown
    dashboard_counts = _modules['scholar_logic'].dashboard_counts
    notebook = _modules['notebook_store']


    def _date_label(value):
        day=date.fromisoformat(value) if isinstance(value,str) else value
        return f"{day.strftime('%a, %b')} {day.day}, {day.year}"


    def open_compare(reference, version):
        st.session_state.compare_pending = {"reference":reference,"version":version}
        st.session_state.study_mode_pending="Compare"
        st.session_state.active_view="🔎 Study"


    def open_words(reference=None, strong=None):
        st.session_state.word_pending={"reference":reference,"strong":strong}
        st.session_state.study_mode_pending="Word study"
        st.session_state.active_view="🔎 Study"


    def open_notebook(reference=None, version=None):
        st.session_state.notebook_pending={"reference":reference or "", "version":version or st.session_state.version}
        st.session_state.saved_mode_pending="Notebook"
        st.session_state.active_view="🔖 Saved"


    def render_compare(parse_ref, books, versions, set_location, default_reference):
        st.subheader("Parallel translations")
        st.caption("Compare the same numbered verses in the bundled translations. Differences in verse numbering or omitted verses are not automatically reconciled.")
        pending=st.session_state.pop("compare_pending",None)
        if pending:
            st.session_state.compare_reference=pending["reference"]
            first=pending["version"]
            st.session_state.compare_versions=[first,"kjv" if first!="kjv" else "web"]
        elif "compare_reference" not in st.session_state:
            st.session_state.compare_reference=st.session_state.get("compare_last_reference",default_reference)
        with st.form("compare_form",border=True):
            ref=st.text_input("Bible reference",key="compare_reference",placeholder="John 3:16-18",max_chars=100)
            selected=st.multiselect("Translations (2–5)",list(versions), default=["web","kjv"] if "compare_versions" not in st.session_state else None,
                                    format_func=lambda v:v.upper(),key="compare_versions",max_selections=5)
            submit=st.form_submit_button("Compare translations",icon=":material/compare_arrows:",type="primary",width="stretch")
        if submit or pending or not st.session_state.get("compare_result"):
            parsed=parse_ref(ref)
            st.session_state.compare_last_reference=ref
            try:
                if not parsed:
                    raise ValueError("Enter a valid Bible chapter, verse or verse range.")
                rows=comparison_rows(parsed,selected,books)
                st.session_state.compare_result={"parsed":parsed,"versions":selected,"rows":rows}
            except (ValueError, corpus.CorpusUnavailable) as error:
                st.session_state.compare_result={"error":str(error)}
        result=st.session_state.get("compare_result",{})
        if result.get("error"):
            st.warning(result["error"])
            return
        if not result:
            return
        parsed,selected,rows=result["parsed"],result["versions"],result["rows"]
        st.subheader(parsed["reference"])
        left,right=st.columns(2,wrap=False)
        if left.button("Open in reader",key="compare_read",icon=":material/menu_book:",width="stretch"):
            set_location(parsed["book"],parsed["chapter"],parsed["verse"],parsed["end"],version=selected[0])
            st.rerun()
        if right.button("Add study note",key="compare_note",icon=":material/edit_note:",width="stretch"):
            open_notebook(parsed["reference"],selected[0])
            st.rerun()
        st.caption("— means this numbered verse is not present in that translation.")
        page_count=(len(rows)+14)//15
        page=st.number_input("Verse page",min_value=1,max_value=page_count,step=1,key=f"compare_page_{parsed['reference']}_{page_count}") if page_count>1 else 1
        visible=rows[(int(page)-1)*15:int(page)*15]
        # A single HTML grid retains verse alignment. At phone widths CSS stacks each
        # translation within a verse, so even five editions are readable.
        count=len(selected)
        header='<div class="compare-column-head"><span>Verse</span></div>'+''.join(
            f'<div class="compare-column-head">{html.escape(v.upper())}<span>{html.escape(versions[v])}</span></div>' for v in selected)
        blocks=[f'<div class="parallel-grid parallel-{count}">{header}']
        for row in visible:
            blocks.append(f'<div class="compare-verse-number">{row["verse"]}</div>')
            for v in selected:
                value=row["texts"][v]
                blocks.append(f'<div class="parallel-text"><span class="parallel-mobile-version">{html.escape(v.upper())}</span>'
                              f'{html.escape(value) if value else "<span class=parallel-missing>—</span>"}</div>')
        blocks.append('</div>')
        st.html("".join(blocks))
        focus=st.selectbox("Explore an original-language verse", [r["verse"] for r in rows],
                          format_func=lambda n:f"{parsed['book']} {parsed['chapter']}:{n}",key=f"compare_word_{parsed['reference']}")
        if st.button("Word study",key="compare_word_open",icon=":material/translate:",width="stretch"):
            open_words(f"{parsed['book']} {parsed['chapter']}:{focus}")
            st.rerun()


    def _notebook_editor(identifier,parse_ref,books,versions):
        editing=identifier!="new"
        saved=notebook.get_note(identifier) if editing else None
        if editing and saved is None:
            st.session_state.pop("notebook_editor",None)
            st.rerun()
        seed=st.session_state.get("notebook_seed",{}) if not editing else {}
        row=saved or {"study_date":date.today().isoformat(),"title":"","kind":"Bible study","speaker":"","tags":"","body":"",
                      "references":[seed["reference"]] if seed.get("reference") else [],
                      "version":seed.get("version",st.session_state.version)}
        suffix=str(identifier)
        st.subheader("Edit study note" if editing else "New study note")
        with st.form(f"notebook_form_{suffix}",border=True):
            title=st.text_input("Title",value=row["title"],key=f"notebook_title_{suffix}",max_chars=150)
            a,b=st.columns(2)
            kind=a.selectbox("Note type",notebook.KINDS,index=notebook.KINDS.index(row["kind"]),key=f"notebook_kind_{suffix}")
            day=b.date_input("Study date",value=date.fromisoformat(row["study_date"]),format="YYYY-MM-DD",key=f"notebook_date_{suffix}")
            speaker=st.text_input("Speaker or source (optional)",value=row["speaker"],max_chars=200,key=f"notebook_speaker_{suffix}")
            tags=st.text_input("Topics or tags (optional)",value=row["tags"],max_chars=250,placeholder="Faith, grace, Sunday sermon",key=f"notebook_tags_{suffix}")
            refs=st.text_area("Scripture references (one per line or separated by semicolons)",value="\n".join(row["references"]),
                               placeholder="John 3:16\nRomans 8:1-4",key=f"notebook_refs_{suffix}",max_chars=2200)
            version=st.selectbox("Reference translation",list(versions),index=list(versions).index(row["version"]),
                                 format_func=lambda v:f"{v.upper()} · {versions[v]}",key=f"notebook_version_{suffix}")
            body=st.text_area("Study notes",value=row["body"],placeholder="Main idea\nObservations\nApplication\nQuestions",
                              height=230,max_chars=50000,key=f"notebook_body_{suffix}")
            a,b=st.columns(2)
            submit=a.form_submit_button("Save note",type="primary",icon=":material/save:",width="stretch")
            cancel=b.form_submit_button("Cancel",width="stretch")
        if cancel:
            st.session_state.pop("notebook_editor",None)
            st.session_state.pop("notebook_seed",None)
            st.rerun()
        if submit:
            try:
                normalized=normalize_references(refs,version,parse_ref,books)
                notebook.save_note(day,title,kind,speaker,tags,body,normalized,version,identifier if editing else None)
                st.session_state.pop("notebook_editor",None)
                st.session_state.pop("notebook_seed",None)
                st.session_state.notebook_flash="Study note saved."
                st.rerun()
            except (ValueError,corpus.CorpusUnavailable) as error:
                st.warning(str(error))


    def render_notebook(parse_ref,books,versions,set_location):
        st.subheader("Study notebook")
        is_guest = _modules['session_runtime'].is_guest
        st.caption("Keep sermon notes and studies next to your Scripture references. Notes are temporary in this guest session; export them before leaving."
                   if is_guest() else "Keep sermon notes and personal studies next to your Scripture references. Everything stays in your permanent local database.")
        pending=st.session_state.pop("notebook_pending",None)
        if pending:
            st.session_state.notebook_seed=pending
            st.session_state.notebook_editor="new"
        flash=st.session_state.pop("notebook_flash",None)
        if flash:
            st.success(flash)
        try:
            if st.button("New study note",key="notebook_new",icon=":material/add:",type="primary",width="stretch",
                         disabled=st.session_state.get("notebook_editor") is not None):
                st.session_state.notebook_editor="new"
                st.session_state.pop("notebook_seed",None)
                st.rerun()
            editor=st.session_state.get("notebook_editor")
            if editor is not None:
                _notebook_editor(editor,parse_ref,books,versions)
            notes=notebook.list_notes()
            if not notes:
                st.info("No study notes yet. Add your first sermon or Bible study.")
                return
            query=st.text_input("Search notebook",key="notebook_search",placeholder="Title, notes, topics or reference…").strip().casefold()
            kind=st.selectbox("Note type",["All types",*notebook.KINDS],key="notebook_filter")
            visible=[n for n in notes if (kind=="All types" or n["kind"]==kind) and
                     (not query or query in " ".join([n["title"],n["speaker"],n["tags"],n["body"],*n["references"]]).casefold())]
            st.caption(f"{len(visible)} of {len(notes)} notes")
            if not visible:
                st.info("No notes match these filters.")
            else:
                pages=(len(visible)+7)//8
                page=st.number_input("Notebook page",min_value=1,max_value=pages,step=1,key=f"notebook_page_{pages}") if pages>1 else 1
                for row in visible[(int(page)-1)*8:int(page)*8]:
                    pk=row["id"]
                    with st.container(border=True):
                        st.html(f'<div class="saved-meta">{html.escape(row["kind"])} · {html.escape(_date_label(row["study_date"]))}</div>'
                                f'<h2 class="growth-title">{html.escape(row["title"])}</h2>')
                        meta=" · ".join(x for x in (row["speaker"],row["tags"]) if x)
                        if meta: st.caption(meta)
                        st.html(f'<div class="notebook-preview">{html.escape(row["body"][:250])}{"…" if len(row["body"])>250 else ""}</div>')
                        with st.expander("Read full note and Scripture links"):
                            st.html(f'<div class="notebook-full">{html.escape(row["body"])}</div>')
                            if row["references"]:
                                st.caption(f"Scripture links · {row['version'].upper()}")
                                for index,ref in enumerate(row["references"]):
                                    if st.button(ref,key=f"notebook_ref_{pk}_{index}",icon=":material/menu_book:",width="stretch"):
                                        p=parse_ref(ref)
                                        if p:
                                            set_location(p["book"],p["chapter"],p["verse"],p["end"],version=row["version"])
                                            st.rerun()
                        a,b=st.columns(2,wrap=False)
                        if a.button("Edit",key=f"notebook_edit_{pk}",icon=":material/edit:",width="stretch",disabled=editor is not None):
                            st.session_state.notebook_editor=pk
                            st.rerun()
                        name=re.sub(r"[^A-Za-z0-9_-]+","-",row["title"]).strip("-")[:70] or f"study-{pk}"
                        b.download_button("Export",note_markdown(row),file_name=name+".md",mime="text/markdown",
                                          key=f"notebook_export_{pk}",icon=":material/download:",width="stretch",on_click="ignore")
                        if st.session_state.get("notebook_delete")==pk:
                            st.warning("Delete this study note? This will not delete saved Bible verses.")
                            a,b=st.columns(2,wrap=False)
                            if a.button("Delete note",type="primary",key=f"notebook_confirm_{pk}",width="stretch"):
                                notebook.delete_note(pk)
                                st.session_state.pop("notebook_delete",None)
                                if st.session_state.get("notebook_editor")==pk: st.session_state.pop("notebook_editor",None)
                                st.session_state.notebook_flash="Study note deleted."
                                st.rerun()
                            if b.button("Cancel",key=f"notebook_cancel_{pk}",width="stretch"):
                                st.session_state.pop("notebook_delete",None)
                                st.rerun()
                        elif st.button("Delete",key=f"notebook_delete_{pk}",icon=":material/delete:",width="stretch"):
                            st.session_state.notebook_delete=pk
                            st.rerun()
            with st.expander("Export all study notes"):
                st.caption("The downloaded Markdown contains your private notebook. Keep it somewhere safe.")
                st.download_button("Download notebook", "\n---\n\n".join(note_markdown(n) for n in notes),
                                   file_name=f"study-notebook-{date.today().isoformat()}.md",mime="text/markdown",
                                   icon=":material/download:",width="stretch",on_click="ignore")
        except (sqlite3.Error,OSError):
            st.error("Your study notebook could not be opened or updated. Please try again.")


    def _metric(column,value,label):
        column.html(f'<div class="daily-stat-value">{html.escape(str(value))}</div>'
                    f'<div class="daily-stat-label">{html.escape(label)}</div>')


    def render_dashboard():
        daily_store = _modules['daily_store']
        growth_store = _modules['growth_store']
        devotional_for = _modules['daily_devotions'].devotional_for
        today=date.today()
        plans=growth_store.list_plans()
        chapter_rows=[row for p in plans for row in growth_store.plan_chapters(p["id"])]
        stats=dashboard_counts(today,daily_store.completed_days(),daily_store.list_prayers(),growth_store.list_cards(),
                               plans,chapter_rows,notebook.count_notes(),len(st.session_state.marks),
                               sum(len(days) for days in st.session_state.planDone.values()))
        st.subheader("Your dashboard")
        is_guest = _modules['session_runtime'].is_guest
        st.caption(_date_label(today)+(" · Your guest-session activity" if is_guest() else " · Your saved activity on this device"))
        devotion=devotional_for(today)
        with st.container(key="dashboard_today"):
            st.html(f'<div class="page-kicker">TODAY’S DEVOTIONAL</div><h2 class="growth-title">{html.escape(devotion.title)}</h2>'
                    f'<div class="daily-reference">{html.escape(devotion.reference)}</div>')
            st.caption("Completed today" if stats["devotion_today"] else "Ready to read")
            a,b=st.columns(2,wrap=False)
            _metric(a,stats["streak"],"Day streak")
            _metric(b,stats["devotions"],"Readings completed")
            if st.button("Today's devotional",key="dash_devotional",type="primary",icon=":material/menu_book:",width="stretch"):
                st.session_state.daily_mode_pending="Devotional"
                st.session_state.devotional_date=today
                st.rerun()
        with st.container(key="dashboard_reading"):
            st.subheader("Reading plans")
            c=st.columns(3,wrap=False)
            _metric(c[0],stats["chapters_today"],"Read today")
            _metric(c[1],stats["chapters_due"],"Due / overdue")
            _metric(c[2],stats["chapters_done"],"Plan chapters read")
            if stats["chapters_total"]:
                st.progress(stats["chapters_done"]/stats["chapters_total"],text=f"{stats['chapters_done']} of {stats['chapters_total']} scheduled chapters")
            st.caption(f"{stats['plans']} personal plans · {stats['guided_days']} guided reading days completed")
            if st.button("Open reading plans",key="dash_plans",icon=":material/checklist:",width="stretch"):
                st.session_state.personal_plan_mode_pending="Personal"
                st.session_state.active_view="✅ Plan"
                st.rerun()
        with st.container(key="dashboard_week"):
            st.subheader("Last 7 days")
            st.caption("Completed personal-plan chapters · green dot = devotional completed")
            highest=max(1,max(d["chapters"] for d in stats["week"]))
            nodes=[]
            for entry in stats["week"]:
                day=date.fromisoformat(entry["date"])
                count=entry["chapters"]
                label=f"{_date_label(day)}: {count} completed plan chapters; devotional {'completed' if entry['devotional'] else 'not completed'}"
                nodes.append(f'<div class="dashboard-day" title="{html.escape(label,quote=True)}"><div class="dashboard-bar-track">'
                             f'<div class="dashboard-bar" style="height:{max(2,round(100*count/highest)) if count else 0}%"></div></div>'
                             f'<span class="dashboard-count">{count}</span><span>{day.strftime("%a")}</span>'
                             f'<span class="dashboard-dot{" done" if entry["devotional"] else ""}" aria-label="{html.escape(label,quote=True)}"></span></div>')
            st.html('<div class="dashboard-chart">'+''.join(nodes)+'</div>')
        with st.container(key="dashboard_memory"):
            st.subheader("Scripture memory")
            c=st.columns(3,wrap=False)
            _metric(c[0],stats["due_cards"],"Due today")
            _metric(c[1],stats["cards"],"Memory verses")
            _metric(c[2],stats["reviews"],"Reviews")
            if st.button("Practice verses",key="dash_memory",icon=":material/psychology:",width="stretch"):
                st.session_state.memory_mode_pending="Practice"
                st.session_state.memory_filter_pending="Due today"
                st.session_state.active_view="🧠 Memory"
                st.rerun()
        with st.container(key="dashboard_prayer"):
            st.subheader("Prayer journal")
            c=st.columns(3,wrap=False)
            _metric(c[0],stats["prayers"],"Entries")
            _metric(c[1],stats["praying"],"Praying")
            _metric(c[2],stats["answered"],"Answered")
            if st.button("Open prayer journal",key="dash_journal",icon=":material/edit_note:",width="stretch"):
                st.session_state.daily_mode_pending="Prayer journal"
                st.rerun()
        with st.container(key="dashboard_library"):
            st.subheader("Study library")
            c=st.columns(2,wrap=False)
            _metric(c[0],stats["saved_verses"],"Saved verses")
            _metric(c[1],stats["notebook"],"Study notes")
            if st.button("Open study notebook",key="dash_notebook",icon=":material/book:",width="stretch"):
                st.session_state.saved_mode_pending="Notebook"
                st.session_state.active_view="🔖 Saved"
                st.rerun()
        st.caption("Counts reflect recorded activity only. Reading chapters outside a personal plan is not tracked as plan completion.")

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# DAILY UI
# ===========================================================================
def _section_daily_ui(_modules, _asset_root):
    """Native Streamlit Daily screen and private local journal."""
    from datetime import date
    import html
    import json
    import sqlite3

    import streamlit as st

    store = _modules['daily_store']
    devotional_for = _modules['daily_devotions'].devotional_for
    reading_streak = _modules['daily_devotions'].reading_streak


    def _date_label(day):
        return f"{day.strftime('%A, %B')} {day.day}, {day.year}"


    def _flash(message):
        st.session_state.daily_flash = message


    def _show_flash():
        message = st.session_state.pop("daily_flash", None)
        if message:
            st.success(message)


    def _set_daily_mode(mode):
        st.session_state.daily_mode_pending = mode


    def render_daily(page_heading, parse_ref, fetch_verses, set_location, open_deep_study,
                     mark_key, persist_app_state, versions, memorize=None):
        page_heading("Daily", "Make space for Scripture, reflection and prayer.")
        pending = st.session_state.pop("daily_mode_pending", None)
        if pending:
            st.session_state.daily_mode_selector = pending
        elif "daily_mode_selector" not in st.session_state:
            st.session_state.daily_mode_selector = st.session_state.get("daily_mode", "Devotional")
        mode = st.segmented_control("Daily tools", ["Devotional", "Prayer journal", "Dashboard"],
                                    key="daily_mode_selector", required=True,
                                    width="stretch", label_visibility="collapsed")
        st.session_state.daily_mode = mode or "Devotional"
        _show_flash()
        try:
            if mode == "Prayer journal":
                render_journal(parse_ref, set_location)
            elif mode == "Dashboard":
                render_dashboard = _modules['scholar_ui'].render_dashboard
                render_dashboard()
            else:
                render_devotional(parse_ref, fetch_verses, set_location, open_deep_study,
                                  mark_key, persist_app_state, versions, memorize)
        except (sqlite3.Error, OSError) as error:
            # Do not expose file paths or the user's private text in the error UI.
            st.error("The local Daily database could not be opened or updated. Check that the app folder is writable. Your previous data has not been deliberately overwritten.")
            if st.button("Retry", key="retry_daily"):
                st.rerun()


    def render_devotional(parse_ref, fetch_verses, set_location, open_deep_study,
                           mark_key, persist_app_state, versions, memorize=None):
        today = date.today()
        selected_date = st.date_input("Devotional date", value=today, max_value=today,
                                      key="devotional_date", format="YYYY-MM-DD")
        if not selected_date:
            selected_date = today
        completed = store.completed_days()
        is_read = selected_date.isoformat() in completed
        streak = reading_streak(completed, today)
        with st.container(key="devotional_progress"):
            left, right = st.columns(2, wrap=False)
            left.html(f'<div class="daily-stat-value">{streak}</div><div class="daily-stat-label">Day streak</div>')
            right.html(f'<div class="daily-stat-value">{len(completed)}</div><div class="daily-stat-label">Readings completed</div>')
        devotion = devotional_for(selected_date)
        parsed = parse_ref(devotion.reference)
        version = st.session_state.version
        st.caption(_date_label(selected_date))
        with st.container(key="daily_verse_card"):
            st.html('<div class="page-kicker">Verse of the day</div>' if selected_date == today else '<div class="page-kicker">Daily verse</div>')
            try:
                verses = fetch_verses(parsed["reference"], version)
            except RuntimeError as error:
                st.warning(str(error))
                verses = []
            if verses:
                verse_text = " ".join(v["text"] for v in verses)
                st.html(f'<div class="daily-quote">“{html.escape(verse_text.strip("“”"))}”</div>')
            st.html(f'<div class="daily-reference">{html.escape(parsed["reference"])} · {html.escape(versions[version])}</div>')
            a, b = st.columns(2, wrap=False)
            if a.button("Read chapter", key="daily_read_verse", icon=":material/menu_book:", width="stretch"):
                set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"],
                             full_chapter=True, version=version)
                st.rerun()
            if b.button("Study verse", key="daily_study_verse", icon=":material/school:", width="stretch"):
                open_deep_study(parsed["reference"], version)
                st.rerun()
            if verses:
                key = mark_key(parsed["book"], parsed["chapter"], version, parsed["verse"])
                mark = st.session_state.marks.get(key)
                if st.button("Saved in your verses" if mark else "Save verse", key="daily_save_verse",
                             icon=":material/bookmark_added:" if mark else ":material/bookmark:",
                             width="stretch", disabled=bool(mark)):
                    # Existing notes/highlight colors are never replaced by this button.
                    st.session_state.marks[key] = {"text": verses[0]["text"], "color": "gold", "note": None}
                    persist_app_state()
                    st.rerun()
                if memorize and st.button("Memorize verse", key="daily_memory", icon=":material/psychology:", width="stretch"):
                    memorize(parsed["reference"], version)

        with st.container(key="daily_devotion_card"):
            st.html('<div class="page-kicker">Devotional</div>')
            st.subheader(devotion.title)
            st.write(devotion.reflection)
            st.markdown("**Put it into practice**")
            st.write(devotion.practice)
            st.markdown("**A prayer for today**")
            st.html(f'<div class="daily-prayer">{html.escape(devotion.prayer)}</div>')
            if is_read:
                st.success("You've completed this devotional.")
                if st.button("Mark as unread", key="devotional_mark_unread", width="stretch"):
                    store.set_completed(selected_date, False)
                    st.rerun()
            else:
                if st.button("Mark devotional complete", key="devotional_mark_read", icon=":material/check_circle:",
                             type="primary", width="stretch"):
                    store.set_completed(selected_date, True)
                    st.rerun()
            if st.button("Write my prayer", key="devotional_journal", icon=":material/edit_note:", width="stretch"):
                st.session_state.journal_editor = "new"
                st.session_state.journal_seed = {"entry_date": selected_date.isoformat(),
                                                 "title": devotion.title, "scripture_ref": parsed["reference"]}
                _set_daily_mode("Prayer journal")
                st.rerun()
        st.caption("60 original devotionals rotate by calendar date. Read the passage in context; reflections are reading aids rather than Scripture.")


    def render_journal(parse_ref, set_location):
        st.subheader("Prayer journal")
        is_guest = _modules['session_runtime'].is_guest
        st.caption("Entries are held temporarily on the app server in your guest session. They are not durable or end-to-end encrypted; avoid sensitive prayer details. Download a backup before leaving."
                   if is_guest() else "Entries are stored on this device, not sent to an online service. The local database is not encrypted; don't use a shared deployment for private entries.")
        prayers = store.list_prayers()
        total = len(prayers)
        answered = sum(p["status"] == "Answered" for p in prayers)
        with st.container(key="journal_summary"):
            left, middle, right = st.columns(3, wrap=False)
            for column, value, label in [(left, total, "Entries"), (middle, total-answered, "Praying"), (right, answered, "Answered")]:
                column.html(f'<div class="daily-stat-value">{value}</div><div class="daily-stat-label">{label}</div>')

        if st.button("New prayer", key="journal_new", icon=":material/add:", type="primary", width="stretch"):
            st.session_state.journal_editor = "new"
            st.session_state.pop("journal_seed", None)
            st.session_state.pop("journal_delete", None)
            st.rerun()
        editor = st.session_state.get("journal_editor")
        if editor is not None:
            render_journal_editor(editor, parse_ref)

        if not prayers:
            st.info("Your journal is empty. Add a prayer, a thanksgiving or a reflection to begin.")
            return

        with st.container(key="journal_filters"):
            query = st.text_input("Search prayers", placeholder="Search title, prayer, Scripture or answer…",
                                  key="journal_search").strip().casefold()
            a, b = st.columns(2)
            status = a.selectbox("Prayer status", ["All", *store.STATUSES], key="journal_status_filter")
            category = b.selectbox("Category", ["All categories", *store.CATEGORIES], key="journal_category_filter")
        visible = [p for p in prayers if (status == "All" or p["status"] == status)
                   and (category == "All categories" or p["category"] == category)
                   and (not query or query in " ".join([p["title"], p["body"], p["scripture_ref"], p["answer_note"], p["category"]]).casefold())]
        st.caption(f"{len(visible)} {'entry' if len(visible)==1 else 'entries'}")
        if not visible:
            st.info("No journal entries match these filters.")
        else:
            pages = (len(visible)+9)//10
            page = st.number_input("Journal page", min_value=1, max_value=pages, step=1,
                                   key=f"journal_page_{pages}") if pages > 1 else 1
            for item in visible[(int(page)-1)*10:int(page)*10]:
                render_prayer_card(item, parse_ref, set_location)

        with st.expander("Export a private backup"):
            st.caption("This JSON file contains all your prayer entries. Store it somewhere safe.")
            data = json.dumps({"format": "bible-study-prayer-journal-v1",
                               "entries": prayers}, ensure_ascii=False, indent=2)
            st.download_button("Download journal backup", data=data,
                               file_name=f"prayer-journal-{date.today().isoformat()}.json",
                               mime="application/json", icon=":material/download:", width="stretch")


    def render_journal_editor(editor, parse_ref):
        editing = editor != "new"
        seed = store.get_prayer(editor) if editing else st.session_state.get("journal_seed", {})
        if seed is None:
            st.session_state.pop("journal_editor", None)
            st.warning("That entry no longer exists.")
            return
        st.markdown("### Edit prayer" if editing else "### New prayer")
        suffix = str(editor)
        with st.form(f"journal_editor_{suffix}", border=True):
            entry_date = st.date_input("Entry date", value=date.fromisoformat(seed["entry_date"]) if seed.get("entry_date") else date.today(),
                                       max_value=date.today(), format="YYYY-MM-DD", key=f"journal_date_{suffix}")
            title = st.text_input("Title", value=seed.get("title", ""), max_chars=120,
                                  placeholder="A person, concern or thanksgiving", key=f"journal_title_{suffix}")
            body = st.text_area("Prayer or reflection", value=seed.get("body", ""), height=160, max_chars=10000,
                                placeholder="Write what is on your heart…", key=f"journal_body_{suffix}")
            category = st.selectbox("Category", store.CATEGORIES,
                                    index=store.CATEGORIES.index(seed.get("category", store.CATEGORIES[0])),
                                    key=f"journal_category_{suffix}")
            ref = st.text_input("Scripture reference (optional)", value=seed.get("scripture_ref", ""), max_chars=100,
                                placeholder="e.g. Psalms 23:1", key=f"journal_reference_{suffix}")
            status = st.selectbox("Status", store.STATUSES, index=store.STATUSES.index(seed.get("status", "Praying")),
                                  key=f"journal_status_{suffix}")
            answer = st.text_area("Answer or follow-up (optional)", value=seed.get("answer_note", ""), max_chars=5000,
                                  height=100, key=f"journal_answer_{suffix}")
            a, b = st.columns(2, wrap=False)
            submit = a.form_submit_button("Save prayer", type="primary", icon=":material/check:", width="stretch")
            cancel = b.form_submit_button("Cancel", width="stretch")
        if cancel:
            st.session_state.pop("journal_editor", None)
            st.session_state.pop("journal_seed", None)
            st.rerun()
        if submit:
            try:
                if ref.strip():
                    parsed = parse_ref(ref)
                    if not parsed:
                        raise ValueError("Use a valid Bible reference, such as John 3:16, or leave it empty.")
                    ref = parsed["reference"]
                values = (entry_date, title, body, category, ref, status, answer)
                if editing:
                    store.update_prayer(editor, *values)
                else:
                    store.create_prayer(*values)
            except (ValueError, TypeError) as error:
                st.warning(str(error))
            else:
                st.session_state.pop("journal_editor", None)
                st.session_state.pop("journal_seed", None)
                _flash("Prayer updated." if editing else "Prayer saved to your journal.")
                st.rerun()


    def render_prayer_card(item, parse_ref, set_location):
        identifier = item["id"]
        with st.container(border=True):
            day = date.fromisoformat(item["entry_date"])
            status = item["status"]
            css = "answered" if status == "Answered" else "praying"
            st.html(f'<div class="journal-meta"><span>{html.escape(_date_label(day))}</span>'
                    f'<span class="journal-status {css}">{html.escape(status)}</span></div>')
            st.html(f'<div class="journal-title">{html.escape(item["title"])}</div>')
            st.caption(item["category"])
            st.html(f'<div class="journal-body">{html.escape(item["body"])}</div>')
            if item["scripture_ref"]:
                parsed = parse_ref(item["scripture_ref"])
                if parsed and st.button(f'📖 {parsed["reference"]}', key=f"journal_scripture_{identifier}", width="stretch"):
                    set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"])
                    st.rerun()
            if item["answer_note"]:
                st.html(f'<div class="journal-answer"><strong>Answer / follow-up</strong><div>{html.escape(item["answer_note"])}</div></div>')
            if item["answered_date"]:
                st.caption(f'Answered on {_date_label(date.fromisoformat(item["answered_date"]))}')
            a, b, c = st.columns(3)
            if a.button("Edit", key=f"journal_edit_{identifier}", icon=":material/edit:", width="stretch"):
                st.session_state.journal_editor = identifier
                st.session_state.pop("journal_delete", None)
                st.rerun()
            new_status = "Answered" if status == "Praying" else "Praying"
            if b.button("Mark answered" if status == "Praying" else "Reopen",
                        key=f"journal_toggle_{identifier}", width="stretch"):
                store.set_prayer_status(identifier, new_status)
                _flash("Prayer marked answered." if new_status == "Answered" else "Prayer reopened.")
                st.rerun()
            if c.button("Delete", key=f"journal_request_delete_{identifier}", icon=":material/delete:", width="stretch"):
                st.session_state.journal_delete = identifier
                st.rerun()
            if st.session_state.get("journal_delete") == identifier:
                st.warning("Permanently delete this prayer entry? This cannot be undone.")
                left, right = st.columns(2)
                if left.button("Delete prayer", key=f"journal_confirm_delete_{identifier}", type="primary", width="stretch"):
                    store.delete_prayer(identifier)
                    st.session_state.pop("journal_delete", None)
                    if st.session_state.get("journal_editor") == identifier:
                        st.session_state.pop("journal_editor", None)
                    _flash("Prayer deleted.")
                    st.rerun()
                if right.button("Keep prayer", key=f"journal_cancel_delete_{identifier}", width="stretch"):
                    st.session_state.pop("journal_delete", None)
                    st.rerun()

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# GROWTH UI
# ===========================================================================
def _section_growth_ui(_modules, _asset_root):
    """Reading-plan builder and Scripture memory screens (native Streamlit)."""
    from datetime import date
    import html
    import sqlite3

    import streamlit as st
    corpus = _modules['bible_content']
    store = _modules['growth_store']
    WEEKDAYS = _modules['growth_logic'].WEEKDAYS
    group_schedule = _modules['growth_logic'].group_schedule
    schedule_chapters = _modules['growth_logic'].schedule_chapters
    recall_comparison = _modules['growth_logic'].recall_comparison


    def _date_label(value):
        day = date.fromisoformat(value) if isinstance(value, str) else value
        return f"{day.strftime('%a, %b')} {day.day}, {day.year}"


    def _flash(key, message):
        st.session_state[key] = message


    def _show_flash(key):
        message = st.session_state.pop(key, None)
        if message:
            st.success(message)


    def _metric(column, value, label):
        column.html(f'<div class="daily-stat-value">{html.escape(str(value))}</div>'
                    f'<div class="daily-stat-label">{html.escape(label)}</div>')


    def _mode(key, label, options, default):
        pending = st.session_state.pop(key + "_pending", None)
        if pending in options:
            st.session_state[key] = pending
        elif key not in st.session_state:
            st.session_state[key] = st.session_state.get(key + "_saved", default)
        value = st.segmented_control(label, options, key=key, required=True,
                                     width="stretch", label_visibility="collapsed")
        st.session_state[key + "_saved"] = value
        return value


    def open_plan_chapter(row, set_location):
        set_location(row["book"], row["chapter"], full_chapter=True)
        st.session_state.personal_reading = (row["plan_id"], row["position"])


    def current_personal_reading():
        context = st.session_state.get("personal_reading")
        if context is None:
            return None, []
        rows = store.plan_chapters(context[0])
        current = next((r for r in rows if r["position"] == context[1]), None)
        if current is None:
            st.session_state.pop("personal_reading", None)
        return current, rows


    def render_plan_reader_controls(book, chapter, set_location):
        try:
            current, rows = current_personal_reading()
            if current is None or (book, chapter) != (current["book"], current["chapter"]):
                return
            with st.container(key="personal_reader_progress"):
                st.caption(f"Personal plan · Chapter {current['position'] + 1} of {len(rows)} · {_date_label(current['scheduled_date'])}")
                done = current["completed_date"] is not None
                if st.button("Mark chapter unread" if done else "Mark chapter read", key="personal_reader_complete",
                             icon=":material/check_circle:", type="secondary" if done else "primary", width="stretch"):
                    store.set_chapter_complete(current["plan_id"], current["position"], not done)
                    st.rerun()
                a, b = st.columns(2, wrap=False)
                if a.button("Back to plan", key="personal_reader_back", width="stretch", icon=":material/arrow_back:"):
                    st.session_state.personal_plan_mode_pending = "Personal"
                    st.session_state.personal_plan_pick_pending = current["plan_id"]
                    st.session_state.active_view = "✅ Plan"
                    st.rerun()
                if b.button("Next chapter", key="personal_reader_next", width="stretch",
                            icon=":material/arrow_forward:", disabled=current["position"] + 1 >= len(rows)):
                    open_plan_chapter(rows[current["position"] + 1], set_location)
                    st.rerun()
        except (sqlite3.Error, OSError, ValueError):
            st.warning("The personal plan could not be updated. Check that your local database is writable.")


    def render_personal_plans(books, set_location):
        _show_flash("personal_plan_flash")
        try:
            plans = store.list_plans()
            _render_plan_creator(books, not plans)
            plans = store.list_plans()
            if not plans:
                st.info("Create a personal plan to begin tracking your reading chapter by chapter.")
                return
            ids = [p["id"] for p in plans]
            lookup = {p["id"]: p for p in plans}
            pending = st.session_state.pop("personal_plan_pick_pending", None)
            if pending in ids:
                st.session_state.personal_plan_pick = pending
            elif st.session_state.get("personal_plan_pick") not in ids:
                st.session_state.personal_plan_pick = ids[0]
            plan_id = st.selectbox("My reading plans", ids, format_func=lambda v: lookup[v]["title"],
                                   key="personal_plan_pick")
            plan = lookup[plan_id]
            rows = store.plan_chapters(plan_id)
            remaining = next((r for r in rows if r["completed_date"] is None), None)
            with st.container(key="personal_plan_summary"):
                st.html(f'<h2 class="growth-title">{html.escape(plan["title"])}</h2>')
                st.caption(f"{_date_label(plan['first_day'])} – {_date_label(plan['last_day'])} · {plan['chapters_per_day']} chapters per reading day")
                c = st.columns(3, wrap=False)
                _metric(c[0], plan["completed"], "Chapters read")
                _metric(c[1], plan["total"] - plan["completed"], "Remaining")
                _metric(c[2], f"{round(100 * plan['completed'] / plan['total'])}%", "Complete")
                st.progress(plan["completed"] / plan["total"])
                if remaining is None:
                    st.success("Your plan is complete!")
                elif st.button(f"Continue · {remaining['book']} {remaining['chapter']}",
                               key="personal_continue", icon=":material/menu_book:", type="primary", width="stretch"):
                    open_plan_chapter(remaining, set_location)
                    st.rerun()
            st.subheader("Reading schedule")
            groups = group_schedule(rows)
            page_count = (len(groups) + 6) // 7
            default_page = next((i // 7 + 1 for i, (_, entries) in enumerate(groups)
                                 if remaining is not None and any(r["position"] == remaining["position"] for r in entries)), 1)
            page = st.number_input("Schedule page", min_value=1, max_value=page_count, value=default_page,
                                   step=1, key=f"personal_page_{plan_id}") if page_count > 1 else 1
            st.caption(f"Reading days {(int(page)-1)*7+1}–{min(int(page)*7, len(groups))} of {len(groups)}")
            for reading_date, entries in groups[(int(page)-1)*7:int(page)*7]:
                with st.container(border=True):
                    st.html(f'<div class="plan-day">{html.escape(_date_label(reading_date))} · {sum(r["completed_date"] is not None for r in entries)}/{len(entries)} read</div>')
                    for row in entries:
                        position = row["position"]
                        ref = f"{row['book']} {row['chapter']}"
                        left, right = st.columns([3, 2], wrap=False, vertical_alignment="center")
                        checked = left.checkbox(ref, value=row["completed_date"] is not None,
                                                key=f"personal_check_{plan_id}_{position}")
                        if checked != (row["completed_date"] is not None):
                            store.set_chapter_complete(plan_id, position, checked)
                            st.rerun()
                        if right.button("Read", key=f"personal_read_{plan_id}_{position}", icon=":material/menu_book:", width="stretch"):
                            open_plan_chapter(row, set_location)
                            st.rerun()
            with st.expander("Manage this plan"):
                if st.session_state.get("personal_delete") == plan_id:
                    st.warning("Delete this plan and its completion history? Your other plans and Bible notes are kept.")
                    a, b = st.columns(2)
                    if a.button("Delete plan", key="personal_confirm_delete", type="primary", width="stretch"):
                        store.delete_plan(plan_id)
                        st.session_state.pop("personal_delete", None)
                        st.session_state.pop("personal_reading", None)
                        _flash("personal_plan_flash", "Plan deleted.")
                        st.rerun()
                    if b.button("Cancel", key="personal_cancel_delete", width="stretch"):
                        st.session_state.pop("personal_delete", None)
                        st.rerun()
                elif st.button("Delete this plan", key="personal_request_delete", icon=":material/delete:", width="stretch"):
                    st.session_state.personal_delete = plan_id
                    st.rerun()
        except (sqlite3.Error, OSError):
            st.error("Your personal-plan database could not be opened or updated. Check the app folder's permissions.")


    def _render_plan_creator(books, open_initially):
        names = [b for b, _ in books]
        with st.expander("Create personal plan", expanded=open_initially):
            scope = st.selectbox("What would you like to read?", ["New Testament", "Whole Bible",
                                 "Old Testament", "Four Gospels", "Choose books"], key="personal_scope")
            if scope == "Choose books":
                selected = st.multiselect("Bible books", names, default=["John"], key="personal_books")
            else:
                selected = {"New Testament": names[39:], "Whole Bible": names,
                            "Old Testament": names[:39], "Four Gospels": names[39:43]}[scope]
            title = st.text_input("Plan name", placeholder="e.g. My morning Bible reading", max_chars=100, key="personal_title")
            a, b = st.columns(2)
            pace = a.number_input("Chapters per reading day", min_value=1, max_value=20, value=2, step=1, key="personal_pace")
            start = b.date_input("Start date", value=date.today(), key="personal_start", format="YYYY-MM-DD")
            weekdays = st.multiselect("Reading days", list(range(7)), default=list(range(7)),
                                      format_func=lambda d: WEEKDAYS[d], key="personal_weekdays")
            if selected and weekdays and start:
                try:
                    preview = schedule_chapters(books, selected, int(pace), start, weekdays)
                    total_days = len(group_schedule(preview))
                    st.caption(f"{len(preview)} chapters · {total_days} reading days · finishes {_date_label(preview[-1]['scheduled_date'])}")
                except ValueError as error:
                    st.warning(str(error))
            if st.button("Create plan", key="personal_create", type="primary", icon=":material/add:", width="stretch"):
                try:
                    pk = store.create_plan(title or scope, books, selected, int(pace), start, weekdays)
                    st.session_state.personal_plan_pick_pending = pk
                    _flash("personal_plan_flash", "Your personal reading plan is ready.")
                    st.rerun()
                except ValueError as error:
                    st.warning(str(error))


    def add_memory_reference(reference, version, parse_ref, books):
        """Read only the bundled edition; reject incomplete or overlong ranges."""
        parsed = parse_ref(reference)
        if not parsed or parsed["verse"] is None:
            raise ValueError("Enter a verse or short verse range, such as John 3:16 or Psalms 23:1-3.")
        first = parsed["verse"]
        last = parsed["end"] or first
        if last - first >= 5:
            raise ValueError("Choose no more than five consecutive verses per memory card.")
        code = corpus.CODES[[b for b, _ in books].index(parsed["book"])]
        verses = corpus.local_verses(version, code, parsed["chapter"], first, last)
        if [v["verse"] for v in verses] != list(range(first, last+1)):
            raise ValueError("Some of those verses are not present in the selected translation.")
        normalized = f"{parsed['book']} {parsed['chapter']}:{first}" + (f"-{last}" if last != first else "")
        return store.add_card(normalized, version, " ".join(v["text"].strip() for v in verses))


    def queue_memory_card(reference, version, parse_ref, books):
        try:
            identifier = add_memory_reference(reference, version, parse_ref, books)
            st.session_state.memory_mode_pending = "Practice"
            st.session_state.memory_card_pending = identifier
            st.session_state.memory_filter_pending = "All verses"
            st.session_state.pop("memory_reveal", None)
            _flash("memory_flash", f"{reference} is in your memory library.")
            st.session_state.active_view = "🧠 Memory"
            st.rerun()
        except (ValueError, corpus.CorpusUnavailable) as error:
            st.warning(str(error))
        except (OSError, sqlite3.Error):
            st.error("The verse could not be saved. Check the local database.")


    def render_memory(page_heading, parse_ref, books, versions, set_location):
        page_heading("Scripture memory", "Learn a verse, recall it from memory and review it over time.")
        _show_flash("memory_flash")
        try:
            cards = store.list_cards()
            today = date.today().isoformat()
            due = [c for c in cards if c["due_date"] <= today]
            with st.container(key="memory_summary"):
                c = st.columns(3, wrap=False)
                _metric(c[0], len(due), "Due today")
                _metric(c[1], len(cards), "Saved verses")
                _metric(c[2], sum(c["review_count"] for c in cards), "Reviews")
            mode = _mode("memory_mode", "Memory tools", ["Practice", "My verses", "Add verse"], "Practice")
            if mode == "Add verse":
                _render_add_card(parse_ref, books, versions)
            elif mode == "My verses":
                _render_memory_library(cards, parse_ref, set_location)
            else:
                _render_practice(cards, due)
        except (sqlite3.Error, OSError):
            st.error("The Scripture memory database could not be opened or updated. Your existing data has not been deliberately overwritten.")


    def _render_add_card(parse_ref, books, versions):
        st.subheader("Add a memory verse")
        st.caption("Use any bundled translation. The exact wording is saved with your card.")
        with st.form("memory_add_form", border=True):
            ref = st.text_input("Verse or verse range", key="memory_reference", placeholder="John 3:16", max_chars=100)
            version = st.selectbox("Translation", list(versions), index=list(versions).index(st.session_state.version),
                                   format_func=lambda v: f"{v.upper()} · {versions[v]}", key="memory_version")
            submitted = st.form_submit_button("Add to memory", icon=":material/add:", type="primary", width="stretch")
        if submitted:
            queue_memory_card(ref, version, parse_ref, books)
        st.caption("Need a starting point?")
        for ref in ["John 3:16", "Psalms 23:1", "Philippians 4:13", "Proverbs 3:5-6"]:
            if st.button(f"Add {ref}", key=f"memory_suggestion_{ref}", width="stretch"):
                queue_memory_card(ref, version, parse_ref, books)


    def _clear_reveal():
        st.session_state.pop("memory_reveal", None)
        st.session_state.memory_attempt = st.session_state.get("memory_attempt", 0) + 1


    def _render_practice(cards, due):
        if not cards:
            st.info("Your memory library is empty. Add your first Scripture verse.")
            if st.button("Add a memory verse", key="memory_first_add", type="primary", icon=":material/add:", width="stretch"):
                st.session_state.memory_mode_pending = "Add verse"
                st.rerun()
            return
        pending = st.session_state.pop("memory_filter_pending", None)
        if pending:
            st.session_state.memory_filter = pending
        scope = st.segmented_control("Practice selection", ["Due today", "All verses"],
                                     default="Due today", key="memory_filter", required=True, width="stretch",
                                     on_change=_clear_reveal)
        available = due if scope == "Due today" else cards
        if not available:
            st.success("You're caught up for today. Your next scheduled review is " + _date_label(cards[0]["due_date"]) + ".")
            st.caption("Choose All verses to practice ahead of schedule.")
            return
        lookup = {c["id"]: c for c in available}
        options = list(lookup)
        picked = st.session_state.pop("memory_card_pending", None)
        if picked in options:
            st.session_state.memory_review_select = picked
        elif st.session_state.get("memory_review_select") not in options:
            st.session_state.memory_review_select = options[0]
        card_id = st.selectbox("Verse to practice", options, format_func=lambda i: f"{lookup[i]['reference']} · {lookup[i]['version'].upper()}",
                               key="memory_review_select", on_change=_clear_reveal)
        card = lookup[card_id]
        revealed = st.session_state.get("memory_reveal")
        is_revealed = revealed is not None and revealed["id"] == card_id
        with st.container(key="memory_flashcard"):
            st.html(f'<div class="page-kicker">{html.escape(card["version"].upper())} · Recall practice</div>'
                    f'<h2 class="growth-title">{html.escape(card["reference"])}</h2>')
            if not is_revealed:
                st.write("Say the verse aloud from memory, or type what you remember.")
                response = st.text_area("Your recall (optional)", key=f"memory_answer_{card_id}_{st.session_state.get('memory_attempt', 0)}",
                                        placeholder="Type the words you remember…", max_chars=12000)
                if st.button("Reveal verse", key="memory_reveal_button", type="primary", icon=":material/visibility:", width="stretch"):
                    st.session_state.memory_reveal = {"id": card_id, "answer": response}
                    st.rerun()
            else:
                st.html(f'<div class="daily-quote">{html.escape(card["verse_text"])}</div>')
                response = revealed["answer"]
                if response.strip():
                    score = recall_comparison(card["verse_text"], response)
                    st.write(f"Word-sequence match: **{score}%** (ignores punctuation and letter case).")
                    st.caption("Your recall")
                    st.text(response)
                st.write("How well did you remember it?")
                cols = st.columns(3, wrap=False)
                for col, rating, hint in zip(cols, ("Again", "Hard", "Remembered"),
                                            ("Review today", "Review tomorrow", "Longer interval")):
                    if col.button(rating, key=f"memory_rate_{rating}", type="primary" if rating == "Remembered" else "secondary",
                                  width="stretch", help=hint):
                        next_day = store.review_card(card_id, rating)
                        _clear_reveal()
                        _flash("memory_flash", f"Review saved. Next review: {_date_label(next_day)}.")
                        # Switch to the normal due queue after rating; no repeated review is forced.
                        st.session_state.memory_filter_pending = "Due today"
                        st.rerun()
                if st.button("Hide verse and try again", key="memory_hide", width="stretch"):
                    _clear_reveal()
                    st.rerun()
        st.caption(f"Previous reviews: {card['review_count']} · Scheduled review: {_date_label(card['due_date'])}")
        st.caption("Practice uses your own rating: Again today, Hard tomorrow, or Remembered at increasing intervals of 1–60 days.")


    def _render_memory_library(cards, parse_ref, set_location):
        st.subheader("My memory verses")
        if not cards:
            st.info("Add a verse to start your collection.")
            return
        query = st.text_input("Search memory verses", key="memory_search", placeholder="Reference or words…").casefold().strip()
        visible = [c for c in cards if not query or query in (c["reference"]+" "+c["verse_text"]+" "+c["version"]).casefold()]
        if not visible:
            st.info("No memory verses match this search.")
            return
        pages = (len(visible)+9)//10
        page = st.number_input("Memory page", min_value=1, max_value=pages, step=1, key=f"memory_page_{pages}") if pages>1 else 1
        for card in visible[(int(page)-1)*10:int(page)*10]:
            pk = card["id"]
            with st.container(border=True):
                st.html(f'<div class="saved-meta">{html.escape(card["reference"])} · {html.escape(card["version"].upper())}</div>'
                        f'<div class="saved-verse">{html.escape(card["verse_text"])}</div>')
                st.caption(f"{card['review_count']} reviews · Next: {_date_label(card['due_date'])}")
                a,b = st.columns(2, wrap=False)
                if a.button("Practice", key=f"memory_practice_{pk}", icon=":material/psychology:", width="stretch"):
                    _clear_reveal()
                    st.session_state.memory_mode_pending = "Practice"
                    st.session_state.memory_card_pending = pk
                    st.session_state.memory_filter_pending = "All verses"
                    st.rerun()
                if b.button("Read passage", key=f"memory_read_{pk}", icon=":material/menu_book:", width="stretch"):
                    parsed = parse_ref(card["reference"])
                    if parsed:
                        set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"], version=card["version"])
                        st.rerun()
                if st.session_state.get("memory_delete") == pk:
                    st.warning("Remove this card and its review history? Your saved notes remain.")
                    a,b = st.columns(2, wrap=False)
                    if a.button("Delete card", key=f"memory_confirm_delete_{pk}", type="primary", width="stretch"):
                        store.delete_card(pk)
                        st.session_state.pop("memory_delete", None)
                        _clear_reveal()
                        _flash("memory_flash", "Memory card removed.")
                        st.rerun()
                    if b.button("Cancel", key=f"memory_cancel_delete_{pk}", width="stretch"):
                        st.session_state.pop("memory_delete", None)
                        st.rerun()
                elif st.button("Remove card", key=f"memory_request_delete_{pk}", icon=":material/delete:", width="stretch"):
                    st.session_state.memory_delete = pk
                    st.rerun()

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# WORD STUDY
# ===========================================================================
def _section_word_study(_modules, _asset_root):
    """Offline queries against the bundled, read-only scholarly word index."""
    from contextlib import contextmanager, closing
    from pathlib import Path
    import json
    import gzip
    import hashlib
    import tempfile
    from threading import Lock
    import re
    import sqlite3
    import unicodedata

    DATA=_asset_root / "word_data" / "strongs.sqlite3"
    COMPRESSED=DATA.with_suffix(".sqlite3.gz")
    _BUNDLE=DATA.with_name("BUNDLE.json")
    _unpack_lock=Lock()
    _unpacked=None
    TAG=re.compile(r"^([HG])\s*0*(\d{1,5})([A-Z]?)$",re.I)


    class WordDataUnavailable(RuntimeError):
        pass


    def normalize_tag(value):
        match=TAG.fullmatch(value.strip())
        if not match or int(match.group(2))<1:return None
        return f"{match.group(1).upper()}{int(match.group(2)):04d}{match.group(3).upper()}"


    def base_tag(value):
        tag=normalize_tag(value)
        return re.sub(r"[A-Z]$","",tag) if tag else None


    def normalized(text):
        return "".join(ch for ch in unicodedata.normalize("NFKD",text.casefold()) if not unicodedata.combining(ch))


    def database_file():
        """Lazily unpack the immutable public index once per server process.

    The archive stays below GitHub's web-upload limit. A unique temporary
    directory avoids races and repository writes; the verified file is shared
    only for read-only public Scripture/lexicon queries.
    """
        nonlocal _unpacked
        if DATA.is_file():  # optional locally rebuilt source database
            return DATA
        with _unpack_lock:
            if _unpacked is not None:
                candidate=Path(_unpacked.name)/DATA.name
                if candidate.is_file():
                    return candidate
                _unpacked.cleanup()
                _unpacked=None
            owner=None
            try:
                manifest=json.loads(_BUNDLE.read_text(encoding="utf-8"))
                expected=int(manifest["raw_size"])
                if not 0 < expected <= 150*1024*1024:
                    raise ValueError("Invalid reference data size")
                owner=tempfile.TemporaryDirectory(prefix="bible_word_index_")
                path=Path(owner.name)/DATA.name
                digest=hashlib.sha256()
                size=0
                with gzip.open(COMPRESSED,"rb") as source, path.open("wb") as output:
                    while chunk:=source.read(1024*1024):
                        size+=len(chunk)
                        if size>expected:
                            raise ValueError("Reference archive exceeds expected size")
                        digest.update(chunk)
                        output.write(chunk)
                if size!=expected or digest.hexdigest()!=manifest["raw_sha256"]:
                    raise ValueError("Reference archive checksum mismatch")
                _unpacked=owner
                return path
            except (OSError,EOFError,ValueError,KeyError,TypeError) as exc:
                if owner is not None:
                    owner.cleanup()
                raise WordDataUnavailable("The bundled word-study archive is missing or damaged. Restore the complete word_data folder.") from exc


    @contextmanager
    def _connection():
        try:
            with closing(sqlite3.connect(database_file().resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as conn:
                conn.row_factory=sqlite3.Row
                yield conn
        except (OSError,sqlite3.Error) as exc:
            raise WordDataUnavailable("The original-language word index is unavailable.") from exc


    def verse_tokens(book,chapter,verse,edition="All variants"):
        if edition not in ("All variants","Modern Greek (N)","Traditional Greek (K)"):
            raise ValueError("Choose a supported Greek text view.")
        with _connection() as conn:
            row=conn.execute("SELECT words FROM verse_words WHERE book=? AND chapter=? AND verse=?",(book,chapter,verse)).fetchone()
        if row is None:return []
        words=json.loads(row["words"])
        result=[dict(zip(("form","translit","gloss","tags","morphology","source","alternate"),w)) for w in words]
        if book>=39 and edition!="All variants":
            letter="N" if edition=="Modern Greek (N)" else "K"
            result=[w for w in result if letter in w["source"].split("(")[0].upper()]
        return result


    def lookup(value):
        """An extended tag's traditional entry is a base number, not the exact extended sense."""
        strong=base_tag(value)
        if not strong:return None
        with _connection() as conn:
            row=conn.execute("""SELECT strong,lang,lemma,translit,pronunciation,definition,derivation,usage
                            FROM lexicon WHERE strong=?""",(strong,)).fetchone()
        return dict(row) if row else None


    def search_entries(query,language="All",limit=80):
        if language not in ("All","Hebrew","Greek"):
            raise ValueError("Choose Hebrew, Greek or all languages.")
        term=normalized(query.strip())
        if not term or len(term)>100:return []
        lang={"Hebrew":"H","Greek":"G"}.get(language)
        with _connection() as conn:
            return [dict(r) for r in conn.execute("""SELECT strong,lang,lemma,translit,definition FROM lexicon
            WHERE (? IS NULL OR lang=?) AND instr(search_key,?)>0
            ORDER BY CASE WHEN lemma_key=? OR translit_key=? THEN 0
                          WHEN instr(lemma_key,?)=1 OR instr(translit_key,?)=1 THEN 1 ELSE 2 END,strong
            LIMIT ?""",(lang,lang,term,term,term,term,term,int(limit)))]


    def related_count(tag,book=None):
        code=normalize_tag(tag)
        if not code:return 0
        with _connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM related WHERE tag=? AND (? IS NULL OR book=?)",
                                (code,book,book)).fetchone()[0]


    def related_verses(tag,book=None,limit=10,offset=0):
        code=normalize_tag(tag)
        if not code:return []
        with _connection() as conn:
            return [dict(r) for r in conn.execute("""SELECT book,chapter,verse,occurrences FROM related
            WHERE tag=? AND (? IS NULL OR book=?) ORDER BY book,chapter,verse LIMIT ? OFFSET ?""",
                (code,book,book,int(limit),int(offset)))]

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# WORD UI
# ===========================================================================
def _section_word_ui(_modules, _asset_root):
    """Original-language verse analysis and historical Strong's dictionary."""
    import html

    import streamlit as st
    corpus = _modules['bible_content']
    words = _modules['word_study']
    open_notebook = _modules['scholar_ui'].open_notebook


    def render_word_study(parse_ref,books,versions,set_location,default_ref):
        st.subheader("Hebrew & Greek word study")
        st.caption("Explore actual tagged Hebrew/Aramaic Old Testament and Greek New Testament words. Source verse numbers follow STEP Bible's English reference system; some translation editions differ.")
        pending=st.session_state.pop("word_pending",None)
        if pending:
            st.session_state.word_mode="Dictionary" if pending.get("strong") else "Study a verse"
            if pending.get("reference"):
                st.session_state.word_reference=pending["reference"]
                st.session_state.word_verse_request=True
            if pending.get("strong"):
                st.session_state.word_query=pending["strong"]
                st.session_state.word_dictionary_request=True
        if "word_mode" not in st.session_state:
            st.session_state.word_mode="Study a verse"
        mode=st.segmented_control("Word study tools",["Study a verse","Dictionary"],
                                  key="word_mode",required=True,width="stretch",label_visibility="collapsed")
        try:
            if mode=="Dictionary":
                _dictionary(books,versions,set_location)
            else:
                _verse(parse_ref,books,versions,set_location,default_ref)
        except words.WordDataUnavailable as error:
            st.error(str(error))
        st.caption("Sources: [STEP Bible](https://www.stepbible.org/) / Tyndale House (CC BY 4.0) for tags and glosses; [Open Scriptures](https://github.com/openscriptures/strongs) public-domain Strong's XML for historical definitions.")


    def _verse(parse_ref,books,versions,set_location,default_ref):
        requested=st.session_state.pop("word_verse_request",False)
        if "word_reference" not in st.session_state:
            st.session_state.word_reference=st.session_state.get("word_last_reference",default_ref)
        with st.form("word_verse_form",border=True):
            reference=st.text_input("Bible verse or chapter",key="word_reference",placeholder="John 3:16",max_chars=100)
            submit=st.form_submit_button("Explore original words",icon=":material/translate:",type="primary",width="stretch")
        if submit or requested or "word_parsed" not in st.session_state:
            st.session_state.word_last_reference=reference
            st.session_state.word_parsed=parse_ref(reference)
            st.session_state.pop("word_focus",None)
        parsed=st.session_state.word_parsed
        if not parsed:
            st.warning("Enter a valid Bible reference, such as Psalms 23:1 or John 3:16.")
            return
        idx=[b for b,_ in books].index(parsed["book"])
        code=corpus.CODES[idx]
        available=corpus.local_verses(st.session_state.version,code,parsed["chapter"])
        # Include requested numbered verse even if this English edition omits it.
        options=sorted({v["verse"] for v in available}|({parsed["verse"]} if parsed["verse"] else set()))
        if not options:
            st.info("No verses are available for this chapter.")
            return
        focus=st.selectbox("Verse",options,index=options.index(parsed["verse"]) if parsed["verse"] in options else 0,
                           format_func=lambda v:f"{parsed['book']} {parsed['chapter']}:{v}",key="word_focus")
        ref=f"{parsed['book']} {parsed['chapter']}:{focus}"
        if idx>=39:
            edition=st.segmented_control("Greek text view",["Modern Greek (N)","Traditional Greek (K)","All variants"],default="Modern Greek (N)",
                                         required=True,key="word_greek_edition",width="stretch")
            st.caption("N = Nestlé-Aland-based text; K = traditional Textus Receptus-based readings. Source order is STEP's amalgamated order, not a new critical edition.")
        else:
            edition="All variants"
            st.caption("Hebrew/Aramaic main source includes the Qere and marked restorations or reconstructed additions.")
        tokens=words.verse_tokens(idx,parsed["chapter"],focus,edition)
        text=next((v["text"] for v in available if v["verse"]==focus),None)
        if text:
            st.html(f'<div class="word-passage"><div class="daily-reference">{html.escape(ref)} · {html.escape(st.session_state.version.upper())}</div>'
                    f'<div class="saved-verse">{html.escape(text)}</div></div>')
        if not tokens:
            st.info("No tagged words for this reference in the chosen source view. For NT verses, try Traditional Greek or All variants.")
            return
        st.caption(f"{len(tokens)} tagged word rows · contextual English glosses (not aligned word-for-word to your selected translation)")
        ref_aliases=sorted({w["alternate"] for w in tokens if w["alternate"]})
        if ref_aliases:
            st.caption("Source alternative verse numbers: "+", ".join(ref_aliases))
        parts=[]
        for i, token in enumerate(tokens):
            source=token["source"].split("(")[0]
            parts.append(f'<div class="word-token"><span class="word-token-index">{i+1}</span>'
                         f'<div class="original-word" dir="auto">{html.escape(token["form"])}</div>'
                         f'<div class="word-translit">{html.escape(token["translit"])}</div>'
                         f'<div class="word-gloss">{html.escape(token["gloss"])}</div>'
                         f'<div class="word-tags">{html.escape(" / ".join(token["tags"]))} · {html.escape(source)}</div></div>')
        direction="rtl" if idx<39 else "ltr"
        st.html(f'<div class="original-verse" dir="{direction}">{html.escape(" ".join(t["form"] for t in tokens))}</div>')
        with st.expander("View all tagged words", expanded=False):
            st.html('<div class="word-token-grid">'+''.join(parts)+'</div>')
        tagged=[i for i,t in enumerate(tokens) if t["tags"]]
        if tagged:
            choose=st.selectbox("Select an original word",tagged,
                               format_func=lambda i:f"{i+1}. {tokens[i]['form']} · {tokens[i]['gloss']}",
                               key=f"word_token_{idx}_{parsed['chapter']}_{focus}_{edition}")
            token=tokens[choose]
            # Prefer an ordinary historical root where available, instead of a prefix/punctuation code.
            tag_list=token["tags"]
            default=next((i for i,t in enumerate(tag_list) if words.lookup(t)),0)
            tag=st.selectbox("Strong's / STEP tag",tag_list,index=default,
                             key=f"word_tag_{idx}_{parsed['chapter']}_{focus}_{edition}_{choose}")
            st.caption(f"Source morphology: {token['morphology'] or 'not supplied'} · Source type {token['source']}")
            _entry(tag,books,versions,set_location,ref)
        else:
            st.info("No lexical tags are available for these word rows.")


    def _dictionary(books,versions,set_location):
        pending=st.session_state.pop("word_dictionary_request",False)
        with st.form("word_dictionary_form",border=True):
            query=st.text_input("Strong's number or word",key="word_query",placeholder="G26, H2617, love or agapē",max_chars=100)
            lang=st.selectbox("Language",["All","Hebrew","Greek"],key="word_language")
            go=st.form_submit_button("Find word",type="primary",icon=":material/search:",width="stretch")
        if go or pending:
            st.session_state.word_search_result={"query":query.strip(),"language":lang}
        result=st.session_state.get("word_search_result")
        if not result:
            st.caption("Try G26 (love), G3056 (word) or H2617 (kindness).")
            return
        query=result["query"]
        direct=words.normalize_tag(query)
        if direct:
            _entry(direct,books,versions,set_location)
            return
        entries=words.search_entries(query,result["language"])
        if not entries:
            st.info("No dictionary entries match that search.")
            return
        st.caption(f"{len(entries)} matches shown. Refine the search if needed.")
        lookup={entry["strong"]:entry for entry in entries}
        selected=st.selectbox("Matching dictionary entries",list(lookup),format_func=lambda tag:f"{tag} · {lookup[tag]['lemma']} · {lookup[tag]['translit']}",
                              key=f"word_dictionary_choice_{query}_{result['language']}")
        _entry(selected,books,versions,set_location)


    def _entry(tag,books,versions,set_location,ref=None):
        normalized=words.normalize_tag(tag)
        if not normalized:
            st.warning("Enter a valid Strong's number, for example G26 or H2617.")
            return
        entry=words.lookup(normalized)
        st.subheader("Lexical entry")
        with st.container(key="word_definition"):
            if entry:
                st.html(f'<div class="page-kicker">{html.escape(entry["strong"])} · Historical Strong’s dictionary</div>'
                        f'<div class="word-lemma" dir="auto">{html.escape(entry["lemma"])}</div>'
                        f'<div class="daily-reference">{html.escape(entry["translit"])}</div>')
                if normalized!=entry["strong"]:
                    st.caption(f"{normalized} is an extended STEP tag. This definition is for its traditional base number {entry['strong']}; it may not identify the exact extended sense.")
                if entry["definition"]:
                    st.write(entry["definition"])
                if entry["derivation"]:
                    st.caption("Derivation (historical dictionary)")
                    st.write(entry["derivation"])
                if entry["usage"]:
                    st.caption("KJV renderings listed in Strong's")
                    st.write(entry["usage"])
                if entry["pronunciation"]:st.caption(f"Pronunciation guide from Strong’s: {entry['pronunciation']}")
            else:
                st.html(f'<div class="page-kicker">{html.escape(normalized)} · Extended tag / dictionary lookup</div>')
                st.info("No traditional Strong's definition is available for this tag. It may be a grammatical or extended lexical tag; use the source word's contextual gloss.")
            if ref and st.button("Create study note for this verse",key=f"word_note_{normalized}",icon=":material/edit_note:",width="stretch"):
                open_notebook(ref,st.session_state.version)
                st.rerun()
        st.caption("A dictionary lists possible meanings, not the meaning of every occurrence. Interpret the word in its sentence and wider context.")
        base=words.base_tag(normalized)
        if normalized!=base:
            scope=st.segmented_control("Concordance scope",["Exact STEP tag","Base Strong's number"],default="Exact STEP tag",
                                       key=f"word_concordance_scope_{normalized}",required=True,width="stretch")
            search=normalized if scope=="Exact STEP tag" else base
        else:
            search=base
        st.subheader("Related verse references")
        options=[None]+list(range(len(books)))
        book=st.selectbox("Filter references by book",options,format_func=lambda i:"All books" if i is None else books[i][0],
                          key=f"word_related_book_{search}")
        count=words.related_count(search,book)
        st.caption(f"{count:,} tagged verse references for {search}. Includes source variant rows; this is not a count of occurrences in any one English translation.")
        if not count:
            st.info("No matching word tags in the bundled text.")
            return
        pages=(count+7)//8
        page=st.number_input("Related references page",min_value=1,max_value=pages,step=1,key=f"word_related_page_{search}_{book}_{pages}") if pages>1 else 1
        for item in words.related_verses(search,book,8,(int(page)-1)*8):
            name=books[item["book"]][0]
            reference=f"{name} {item['chapter']}:{item['verse']}"
            a,b=st.columns([3,2],wrap=False,vertical_alignment="center")
            a.html(f'<div class="saved-meta">{html.escape(reference)}</div><div class="guide-reference">{item["occurrences"]} tagged word row{"s" if item["occurrences"]!=1 else ""}</div>')
            if b.button("Read",key=f"word_related_{search}_{item['book']}_{item['chapter']}_{item['verse']}",icon=":material/menu_book:",width="stretch"):
                set_location(name,item["chapter"],item["verse"],version=st.session_state.version)
                st.rerun()

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BUILD EXPLORATION DATA
# ===========================================================================
def _section_build_exploration_data(_modules, _asset_root):
    """Offline map clipping helpers.

The curated descriptions and references are original study summaries, not source quotations.
"""
    from pathlib import Path
    import csv, json, sys, hashlib

    DIR = _asset_root / "exploration_data"
    BBOX=(9.0,25.0,51.0,45.0)

    def clip_ring(points, bbox):
        """Sutherland–Hodgman ring clipping to a geographic rectangle."""
        if not points: return []
        x0,y0,x1,y1=bbox
        pts=[tuple(p[:2]) for p in points]
        for axis,bound,greater in ((0,x0,True),(0,x1,False),(1,y0,True),(1,y1,False)):
            if not pts: return []
            output=[]
            def inside(p): return p[axis]>=bound if greater else p[axis]<=bound
            prev=pts[-1]
            for curr in pts:
                if inside(curr)!=inside(prev):
                    ratio=(bound-prev[axis])/(curr[axis]-prev[axis])
                    cross=[prev[i]+ratio*(curr[i]-prev[i]) for i in (0,1)]
                    cross[axis]=bound
                    output.append(tuple(cross))
                if inside(curr): output.append(curr)
                prev=curr
            pts=output
        unique=[]
        for p in pts:
            p=[round(v,4) for v in p]
            if not unique or unique[-1]!=p: unique.append(p)
        if len(unique)<3: return []
        if unique[-1]!=unique[0]: unique.append(unique[0])
        return unique if len(unique)>=4 else []

    def clip_polygon(poly,bbox):
        if not poly or not (outer:=clip_ring(poly[0],bbox)): return []
        return [outer]+[p for ring in poly[1:] if (p:=clip_ring(ring,bbox))]

    def crop_features(features,bbox):
        result=[]
        for item in features:
            g=item["geometry"]
            source=g["coordinates"] if g["type"]=="MultiPolygon" else [g["coordinates"]]
            for poly in source:
                if rings:=clip_polygon(poly,bbox):
                    result.append({"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":rings}})
        return result

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# EXPLORATION LOGIC
# ===========================================================================
def _section_exploration_logic(_modules, _asset_root):
    """Curated offline atlas, chronology, topical reference index and people catalog."""
    from functools import lru_cache
    from pathlib import Path
    import json
    import re
    crop_features = _modules['build_exploration_data'].crop_features

    DIR=_asset_root / "exploration_data"

    class ExplorationDataError(RuntimeError):
        pass

    def _lines(name,width):
        try:
            rows=[line.split("|") for line in (DIR/name).read_text(encoding="utf-8").splitlines() if line.strip()]
            if not all(len(row)==width for row in rows): raise ValueError("incorrect fields")
            return [[v.strip() for v in row] for row in rows]
        except (OSError,ValueError) as exc:
            raise ExplorationDataError(f"Missing or damaged exploration catalog: {name}. Re-extract the complete app ZIP.") from exc

    def _list(s): return tuple(v.strip() for v in s.split(";") if v.strip())
    def _pairs(s): return tuple(tuple(p.strip() for p in v.split("=",1)) for v in _list(s))

    def _json(name):
        try: return json.loads((DIR/name).read_text(encoding="utf-8"))
        except (OSError,ValueError) as exc: raise ExplorationDataError(f"Missing or damaged {name}. Re-extract the complete app ZIP.") from exc

    @lru_cache(maxsize=1)
    def places():
        coordinates=_json("coordinates.json")
        records={}
        for name,source,region,confidence,summary,refs in _lines("place_catalog.txt",6):
            pos=coordinates[source]
            records[name]={"name":name,"source":source,"region":region,"confidence":confidence,"summary":summary,
                           "refs":_list(refs),**pos}
        return records

    @lru_cache(maxsize=1)
    def events():
        return tuple({"era":era,"name":name,"date":date,"certainty":certainty,"summary":summary,"refs":_list(refs),
                      "places":_list(place),"people":_list(person)}
                     for era,name,date,certainty,summary,refs,place,person in _lines("timeline.txt",8))

    @lru_cache(maxsize=1)
    def people():
        return {name:{"name":name,"testament":testament,"era":era,"role":role,"summary":summary,"refs":_list(refs),
                       "reflection":reflection,"people":_list(related),"places":_list(place),"aliases":aliases}
                for name,testament,era,role,summary,refs,reflection,related,place,aliases in _lines("people.txt",10)}

    @lru_cache(maxsize=1)
    def topics():
        return {name:{"name":name,"category":category,"summary":summary,
                       "passages":_pairs(passages),"refs":tuple(r for r,_ in _pairs(passages)),
                       "reflection":reflection,"related":_list(related),"aliases":aliases}
                for name,category,summary,passages,reflection,related,aliases in _lines("topics.txt",7)}

    @lru_cache(maxsize=1)
    def journeys():
        return {name:{"name":name,"range":reference,"summary":summary,"stops":tuple({"name":stop,"ref":ref,"place":places().get(stop)}
                     for stop,ref in _pairs(stops))} for name,reference,summary,stops in _lines("journeys.txt",4)}

    def matching(records,query,fields):
        """Case-insensitive AND-word search over catalog fields only."""
        words=re.findall(r"\w+",query.casefold())
        def contains(row):
            hay=" ".join(" ".join(row[f]) if isinstance(row.get(f),(tuple,list)) else str(row.get(f,"")) for f in fields).casefold()
            return all(word in hay for word in words)
        return [row for row in records if contains(row)]

    def related_events(field,name):
        return [e for e in events() if name in e[field]]

    def map_bounds(entries,min_lon_span=3.0,min_lat_span=2.1):
        """Bounds padded for pins and labels; keep within bundled geographic area."""
        if not entries: return (9.,25.,51.,45.)
        xs=[p["longitude"] for p in entries]; ys=[p["latitude"] for p in entries]
        xmid=(min(xs)+max(xs))/2; ymid=(min(ys)+max(ys))/2
        sx=max(min_lon_span,(max(xs)-min(xs))*1.2)
        sy=max(min_lat_span,(max(ys)-min(ys))*1.25)
        return (round(max(9.,xmid-sx/2),4),round(max(25.,ymid-sy/2),4),
                round(min(51.,xmid+sx/2),4),round(min(45.,ymid+sy/2),4))

    @lru_cache(maxsize=1)
    def _geography(): return _json("geography.json")

    @lru_cache(maxsize=40)
    def geography(bounds):
        return {k:crop_features(v,bounds) for k,v in _geography().items()}

    def journey_points(journey):
        """One marker per location; keep all ordinal visits for repeat stops."""
        markers={}
        lines=[]
        for i,stop in enumerate(journey["stops"],1):
            if not stop["place"]: continue
            name=stop["name"]
            markers.setdefault(name,{**stop["place"],"visits":[]})["visits"].append(i)
            lines.append({"name":name,"order":i,"longitude":stop["place"]["longitude"],"latitude":stop["place"]["latitude"]})
        return [{**p,"label":", ".join(map(str,p["visits"]))} for p in markers.values()],lines

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# EXPLORATION UI
# ===========================================================================
def _section_exploration_ui(_modules, _asset_root):
    """Bible exploration views. Geographic and study data stay on this device."""
    import hashlib
    import html
    import streamlit as st
    import altair as alt
    corpus = _modules['bible_content']
    data = _modules['exploration_logic']
    open_notebook = _modules['scholar_ui'].open_notebook

    TOOLS=("Maps","Timeline","Topics","People")

    def open_explorer(mode,name=None):
        st.session_state.explore_pending={"mode":mode,"name":name}
        st.session_state.study_mode_pending="Explore"
        st.session_state.active_view="🔎 Study"

    def _go(mode,name):
        open_explorer(mode,name)
        st.rerun()

    def _read(ref,parse_ref,set_location,version):
        p=parse_ref(ref)
        if p:
            set_location(p["book"],p["chapter"],p["verse"],p["end"],version=version)
            st.rerun()

    def _card(kicker,title,summary,detail=None):
        esc=html.escape
        st.html(f'<div class="explore-card"><div class="explore-kicker">{esc(kicker)}</div><h3>{esc(title)}</h3>'
                + (f'<div class="explore-subtitle">{esc(detail)}</div>' if detail else '')
                + f'<p>{esc(summary)}</p></div>')

    def _refs(refs,parse_ref,books,set_location,version,prefix,labels=None,preview=False):
        """Reference buttons open the precise local passage in the chosen edition."""
        codes={b[0]:code for b,code in zip(books,corpus.CODES)}
        for i,ref in enumerate(refs):
            p=parse_ref(ref)
            if not p: continue
            with st.container(border=True,key=f"{prefix}_passage_{i}"):
                if labels: st.html(f'<div class="explore-passage-label">{html.escape(labels[i])}</div>')
                if preview:
                    rows=corpus.local_verses(version,codes[p["book"]],p["chapter"],p["verse"],p["end"])
                    if rows:
                        first=rows[:2]
                        content=" ".join(v["text"] for v in first)
                        if len(content)>500: content=content[:500].rsplit(" ",1)[0]+"…"
                        elif len(rows)>2: content+=" …"
                        st.html(f'<div class="explore-verse">{html.escape(content)}</div>')
                    else: st.caption("This numbered passage is not present in the selected edition.")
                if st.button(ref,key=f"{prefix}_read_{i}",icon=":material/menu_book:",width="stretch"):
                    _read(ref,parse_ref,set_location,version)

    def _links(title,mode,names,prefix):
        if not names: return
        st.markdown(f"**{title}**")
        for i,name in enumerate(names):
            if st.button(name,key=f"{prefix}_{i}",icon=":material/arrow_forward:",width="stretch"):
                _go(mode,name)

    def _version(prefix,versions):
        return st.selectbox("Scripture translation",list(versions),index=list(versions).index(st.session_state.version),
                            format_func=lambda v:v.upper()+" · "+versions[v],key=f"{prefix}_version")

    def _note(refs,version,key):
        if refs and st.button("Start a study note",icon=":material/edit_note:",key=key,width="stretch"):
            open_notebook(refs[0],version)
            st.rerun()

    def _filtered_select(records,query,fields,selected,key,label):
        names=[r["name"] for r in data.matching(records,query,fields)]
        if not names:
            st.info("No matching entries. Try another search or filter.")
            return None
        if selected in names: st.session_state[key]=selected
        elif st.session_state.get(key) not in names: st.session_state[key]=names[0]
        return st.selectbox(label,names,key=key)

    def _atlas_chart(pins,lines,bounds,label,key):
        """Native interactive Vega-Lite map, with bundled geography and click selection."""
        dark=st.session_state.theme=="dark"
        sea,land,edge,water,ink,pin,accent=("#263943","#354b3d","#839583","#263943","#e5eae0","#b8c9a8","#ffd58a") if dark else ("#dce8e8","#ede7d5","#a4ad9b","#dce8e8","#233b33","#34634a","#a45d35")
        geo=data.geography(bounds)
        def shape(features,color,stroke):
            return alt.Chart(alt.Data(values=features)).mark_geoshape(fill=color,stroke=stroke,strokeWidth=.65)
        layers=[shape(geo["land"],land,edge),shape(geo["lakes"],water,edge)]
        # Fit projection to explicit study bounds, including water-only corners.
        x0,y0,x1,y1=bounds
        corners=[{"longitude":x,"latitude":y} for x in (x0,x1) for y in (y0,y1)]
        layers.append(alt.Chart(alt.Data(values=corners)).mark_point(opacity=0).encode(
            longitude="longitude:Q",latitude="latitude:Q"))
        if lines:
            layers.append(alt.Chart(alt.Data(values=lines)).mark_line(color=accent,strokeWidth=2.5,strokeDash=[6,5],opacity=.9).encode(
                longitude="longitude:Q",latitude="latitude:Q",order="order:Q"))
        pick=alt.selection_point(name="place_pick",fields=["name"],on="click",clear=False,toggle=False,empty=False)
        dots=alt.Chart(alt.Data(values=pins)).mark_circle(stroke=sea,strokeWidth=1.2,opacity=1,size=94 if lines else 80).encode(
            longitude="longitude:Q",latitude="latitude:Q",
            color=alt.condition(pick,alt.value(accent),alt.value(pin)),
            tooltip=[alt.Tooltip("name:N",title="Place"),alt.Tooltip("confidence:N",title="Identification"),alt.Tooltip("region:N",title="Region")]
        ).add_params(pick)
        layers.append(dots)
        if lines:
            layers.append(alt.Chart(alt.Data(values=pins)).mark_text(color=ink,dy=-13,fontSize=11,fontWeight="bold").encode(
                longitude="longitude:Q",latitude="latitude:Q",text="label:N"))
        # Label the currently selected point even on a crowded small-screen map.
        if label:
            selected=[p for p in pins if p["name"]==label]
            if selected:
                sel=alt.Chart(alt.Data(values=selected))
                layers.append(sel.mark_circle(stroke=accent,strokeWidth=2,fillOpacity=0,size=250).encode(longitude="longitude:Q",latitude="latitude:Q"))
                # Place the label inward from the closest east/west edge.
                right=selected[0]["longitude"]>(x0+x1)/2
                layers.append(sel.mark_text(color=ink,dy=18,dx=-6 if right else 6,align="right" if right else "left",fontSize=12,fontWeight="bold",limit=160).encode(longitude="longitude:Q",latitude="latitude:Q",text="name:N"))
        chart=alt.layer(*layers).project(type="equirectangular").properties(height=360,background=sea).configure_view(stroke=None)
        event=st.altair_chart(chart,width="stretch",theme=None,key=key,on_select="rerun",selection_mode="place_pick",
                             alt="Offline Bible geography. Select a map pin or use the place list below.")
        picks=event.selection.get("place_pick",[]) if event else []
        if isinstance(picks,list) and picks: return picks[-1].get("name")
        if isinstance(picks,dict):
            n=picks.get("name")
            return n[-1] if isinstance(n,list) and n else n
        return None

    def _map_selection(pins,lines,bounds,key,selected,zoom=False):
        marker=st.session_state.get(key)
        if selected in [p["name"] for p in pins]: marker=selected
        if marker not in [p["name"] for p in pins]: marker=pins[0]["name"]
        displayed=pins
        if zoom and not lines:
            focus=next(p for p in pins if p["name"]==marker)
            bounds=data.map_bounds([focus],min_lon_span=1.1,min_lat_span=.85)
            x0,y0,x1,y1=bounds
            displayed=[p for p in pins if x0<=p["longitude"]<=x1 and y0<=p["latitude"]<=y1]
        digest=hashlib.sha1((";".join(p["name"] for p in displayed)+str(bounds)+str(bool(lines))).encode()).hexdigest()[:10]
        chartkey=f"{key}_chart_{digest}"
        chosen=_atlas_chart(displayed,lines,bounds,marker,chartkey)
        tracking=f"{chartkey}_last"
        if chosen and chosen!=st.session_state.get(tracking):
            marker=chosen
            st.session_state[tracking]=chosen
        if marker!=st.session_state.get(key): st.session_state[key]=marker
        return st.selectbox("Select a place", [p["name"] for p in pins],key=key)

    def _maps(parse_ref,books,versions,set_location,selected):
        st.subheader("Bible atlas")
        st.caption("Explore named locations and journeys. Select a pin or choose a place below the map. Modern geography is a guide, not an ancient-boundary reconstruction.")
        if selected:
            st.session_state.atlas_mode="Places"
            st.session_state.atlas_region="All regions"
            st.session_state.atlas_search=""
            st.session_state.atlas_zoom=False
        if "atlas_mode" not in st.session_state: st.session_state.atlas_mode="Places"
        mode=st.segmented_control("Atlas view",["Places","Journeys"],key="atlas_mode",required=True,width="stretch",label_visibility="collapsed")
        version=_version("atlas",versions)
        if mode=="Journeys":
            routes=data.journeys()
            name=st.selectbox("Journey",list(routes),key="atlas_journey")
            journey=routes[name]
            _card(journey["range"],name,journey["summary"])
            pins,lines=data.journey_points(journey)
            chosen=_map_selection(pins,lines,data.map_bounds(pins),"atlas_journey_place",None)
            st.caption("Dashed connectors show selected stops in narrative order, not verified travel paths. Numbered pins represent visits; repeated stops can have several numbers.")
            st.markdown("**Journey stops**")
            for i,stop in enumerate(journey["stops"],1):
                if st.button(f"{i}. {stop['name']} · {stop['ref']}",key=f"journey_stop_{i}",icon=":material/menu_book:",width="stretch"):
                    _read(stop["ref"],parse_ref,set_location,version)
            st.divider()
        else:
            regions=["All regions"]+sorted({p["region"] for p in data.places().values()})
            region=st.selectbox("Region",regions,key="atlas_region")
            query=st.text_input("Find a place",placeholder="Jerusalem, Galilee, Antioch…",key="atlas_search",max_chars=100)
            candidates=[p for p in data.places().values() if region=="All regions" or region==p["region"]]
            pins=data.matching(candidates,query,("name","region","summary","source","refs"))
            if not pins:
                st.info("No matching places. Try another name or choose All regions.")
                return
            # Bounds follow the visible region or search results. The overview is intentionally uncluttered.
            if "atlas_zoom" not in st.session_state: st.session_state.atlas_zoom=False
            zoom=st.toggle("Zoom to selected place",key="atlas_zoom",help="Show the selected location and nearby matching places. Use the place list to move to another location.")
            st.caption(f"{len(pins)} matching places · choose a region, search or use local zoom.")
            chosen=_map_selection(pins,[],data.map_bounds(pins),"atlas_place",selected,zoom)
        place=data.places()[chosen]
        _card(place["region"],place["name"],place["summary"],place["confidence"])
        st.caption(f"Approximate modern marker: {place['latitude']:.3f}°, {place['longitude']:.3f}° · OpenBible.info geocoding")
        st.markdown("**Read in Scripture**")
        _refs(place["refs"],parse_ref,books,set_location,version,"atlas_refs",preview=False)
        _note(place["refs"],version,"atlas_note")
        _links("Related timeline events","Timeline",[e["name"] for e in data.related_events("places",chosen)],"atlas_events")
        _links("People connected with this place","People",[p["name"] for p in data.people().values() if chosen in p["places"]],"atlas_people")
        st.caption("Coordinates: [OpenBible.info](https://openbible.info/geo/) (CC BY; selected 2007 data). Physical geography: [Natural Earth](https://www.naturalearthdata.com/) (public domain). Identification labels are editorial; check individual sites for alternative proposals.")

    def _set_event(name):
        st.session_state.timeline_event=name

    def _timeline(parse_ref,books,versions,set_location,selected):
        st.subheader("Biblical timeline")
        st.caption("Follow Scripture's narrative eras. Early and visionary material is deliberately undated; dated historical anchors are distinguished from approximate chronology. This is not a scale drawing or a chronology of future prophecy.")
        events=data.events()
        if selected: 
            st.session_state.explore_era="All eras"
            st.session_state.timeline_search=""
            st.session_state.timeline_certainty="All events"
        era=st.selectbox("Era",["All eras"]+list(dict.fromkeys(e["era"] for e in events)),key="explore_era")
        query=st.text_input("Find an event",placeholder="Exodus, exile, Pentecost…",key="timeline_search",max_chars=100)
        certainty=st.selectbox("Date confidence",["All events","Historical anchor","Approximate date","Narrative sequence","Literary sequence"],key="timeline_certainty")
        visible=[e for e in events if (era=="All eras" or e["era"]==era) and (certainty=="All events" or e["certainty"]==certainty)]
        visible=data.matching(visible,query,("name","era","date","summary","refs"))
        if not visible:
            st.info("No events match your filters.")
            return
        version=_version("timeline",versions)
        names=[e["name"] for e in visible]
        if selected in names: st.session_state.timeline_event=selected
        elif st.session_state.get("timeline_event") not in names: st.session_state.timeline_event=names[0]
        name=st.selectbox("Explore an event",names,key="timeline_event")
        event=next(e for e in visible if e["name"]==name)
        # Expandable overview is an actual chronological list, not decorative numbering.
        with st.expander(f"View timeline · {len(visible)} events",expanded=False):
            prev=None
            for i,e in enumerate(visible):
                if e["era"]!=prev:
                    st.markdown(f"**{e['era']}**")
                    prev=e["era"]
                st.button(f"{e['date']} · {e['name']}",key=f"timeline_row_{i}",width="stretch",on_click=_set_event,args=(e["name"],))
        _card(event["era"],event["name"],event["summary"],event["date"]+" · "+event["certainty"])
        a,b=st.columns(2,wrap=False)
        i=names.index(name)
        a.button("Previous",icon=":material/chevron_left:",disabled=i==0,key="timeline_prev",width="stretch",on_click=_set_event,args=(names[max(0,i-1)],))
        b.button("Next",icon=":material/chevron_right:",disabled=i==len(names)-1,key="timeline_next",width="stretch",on_click=_set_event,args=(names[min(len(names)-1,i+1)],))
        st.markdown("**Key passages**")
        _refs(event["refs"],parse_ref,books,set_location,version,"timeline_refs",preview=True)
        _note(event["refs"],version,"timeline_note")
        _links("Explore places","Maps",event["places"],"timeline_places")
        _links("People in this event","People",event["people"],"timeline_people")
        st.caption("Chronology notes: biblical narrative order and broad conventional dates; see EXPLORATION_SOURCES.md for historical references and limitations.")

    def _topics(parse_ref,books,versions,set_location,selected):
        st.subheader("Topical Bible explorer")
        st.caption("Find related passages by theme, including passages that do not use the exact topic word. These are curated starting points, not exhaustive or a substitute for context.")
        records=list(data.topics().values())
        if selected:
            st.session_state.topic_category="All categories"
            st.session_state.topic_search=""
        category=st.selectbox("Category",["All categories"]+sorted({r["category"] for r in records}),key="topic_category")
        query=st.text_input("Search topics",placeholder="faith, forgiveness, fear…",key="topic_search",max_chars=100)
        records=[r for r in records if category=="All categories" or r["category"]==category]
        name=_filtered_select(records,query,("name","aliases","summary","category"),selected,"topic_name","Topic")
        if not name:return
        topic=data.topics()[name]
        version=_version("topic",versions)
        _card(topic["category"],name,topic["summary"])
        st.markdown("**Connected Scriptures**")
        test=st.segmented_control("Passages",["All","Old Testament","New Testament"],default="All",key="topic_testament",required=True,width="stretch")
        book_index={b[0]:i for i,b in enumerate(books)}
        passages=[(r,l) for r,l in topic["passages"] if test=="All" or (book_index[parse_ref(r)["book"]]<39)==(test=="Old Testament")]
        if passages:
            _refs([r for r,_ in passages],parse_ref,books,set_location,version,"topic_refs",[l for _,l in passages],preview=True)
        else: st.info("No curated passages from that Testament for this topic.")
        _card("Reflection","Study question",topic["reflection"])
        _note(topic["refs"],version,"topic_note")
        _links("Related topics","Topics",topic["related"],"topic_links")

    def _people(parse_ref,books,versions,set_location,selected):
        st.subheader("Bible character encyclopedia")
        st.caption("Discover the people in Scripture through their narrated lives, key passages and reflection questions. Profiles distinguish shared names and avoid claiming dates or identities where uncertain.")
        if selected:
            st.session_state.people_testament="All"
            st.session_state.people_era="All eras"
            st.session_state.people_search=""
        records=list(data.people().values())
        if "people_testament" not in st.session_state: st.session_state.people_testament="All"
        testament=st.segmented_control("Testament",["All","Old Testament","New Testament"],key="people_testament",required=True,width="stretch")
        candidates=[r for r in records if testament=="All" or r["testament"]==testament]
        eras=["All eras"]+list(dict.fromkeys(r["era"] for r in candidates))
        if st.session_state.get("people_era") not in eras: st.session_state.people_era="All eras"
        era=st.selectbox("Era",eras,key="people_era")
        query=st.text_input("Find a person",placeholder="Paul, Saul, Mary, prophet…",key="people_search",max_chars=100)
        candidates=[r for r in candidates if era=="All eras" or r["era"]==era]
        name=_filtered_select(candidates,query,("name","role","aliases","era","summary"),selected,"people_name","Person")
        if not name:return
        profile=data.people()[name]
        version=_version("person",versions)
        _card(profile["testament"]+" · "+profile["era"],name,profile["summary"],profile["role"])
        st.markdown("**Key Scripture references**")
        _refs(profile["refs"],parse_ref,books,set_location,version,"person_refs",preview=True)
        _card("Reflection","Lessons to explore",profile["reflection"])
        _note(profile["refs"],version,"person_note")
        _links("Related people","People",profile["people"],"person_related")
        _links("Explore places","Maps",profile["places"],"person_places")
        _links("Timeline events","Timeline",[e["name"] for e in data.related_events("people",name)],"person_events")

    def render_explorer(parse_ref,books,versions,set_location):
        pending=st.session_state.pop("explore_pending",None)
        if pending: st.session_state.explore_tool=pending["mode"]
        if "explore_tool" not in st.session_state: st.session_state.explore_tool="Maps"
        mode=st.segmented_control("Explore Bible",TOOLS,key="explore_tool",required=True,label_visibility="collapsed",width="stretch",wrap=True)
        callbacks={"Maps":_maps,"Timeline":_timeline,"Topics":_topics,"People":_people}
        try:
            callbacks[mode](parse_ref,books,versions,set_location,pending.get("name") if pending else None)
        except (data.ExplorationDataError,corpus.CorpusUnavailable) as error:
            st.error(str(error))

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# NARRATION
# ===========================================================================
def _section_narration(_modules, _asset_root):
    """Generate spoken Scripture locally, without sending text to any online API."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import base64
    import hashlib
    import os
    import shutil
    import subprocess
    import sys
    import unicodedata
    import wave
    from threading import BoundedSemaphore

    _NARRATION_SLOTS = BoundedSemaphore(2)

    SPEEDS = {"Slow": (-2, "0.8"), "Normal": (0, "1.0"), "Fast": (2, "1.2")}

    # Fixed script; user-selected text is read from a UTF-8 file, never executable code.
    WINDOWS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$reader = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $reader.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en'
    } | Select-Object -First 1
    if (-not $voice) { throw "No English desktop speech voice is installed." }
    $reader.SelectVoice($voice.VoiceInfo.Name)
    $reader.Rate = [int]$env:BIBLE_NARRATION_RATE
    $text = [System.IO.File]::ReadAllText($env:BIBLE_NARRATION_INPUT, [System.Text.Encoding]::UTF8)
    $reader.SetOutputToWaveFile($env:BIBLE_NARRATION_OUTPUT)
    $reader.Speak($text)
} finally {
    $reader.Dispose()
}
"""


    def engine():
        if sys.platform == "win32":
            path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            executable = str(path) if path.is_file() else shutil.which("powershell.exe")
            if executable:
                return "windows", executable
        # Optional Linux/macOS fallback: ffmpeg must have the libflite voice filter.
        executable = shutil.which("ffmpeg")
        if executable:
            return "flite", executable
        return None, None


    def narration_text(verses, include_numbers=False):
        return "\n".join(f"Verse {v['verse']}. {v['text'].strip()}" if include_numbers else v["text"].strip()
                         for v in verses if v.get("text", "").strip())


    def audio_signature(reference, version, text, speed):
        return hashlib.sha256("\0".join((reference, version, text, speed)).encode("utf-8")).hexdigest()


    def _wav_bytes(path):
        try:
            with wave.open(str(path), "rb") as wav:
                if wav.getnframes() <= 0 or wav.getframerate() <= 0:
                    raise RuntimeError("The speech engine produced an empty audio file.")
            if path.stat().st_size > 120_000_000:
                raise RuntimeError("This audio is too large. Generate a shorter Bible passage.")
            return path.read_bytes()
        except (OSError, EOFError, wave.Error) as exc:
            raise RuntimeError("The speech engine did not produce playable WAV audio.") from exc


    def synthesize(text, speed="Normal"):
        """Limit concurrent CPU-heavy narration jobs on the shared app server."""
        if not _NARRATION_SLOTS.acquire(blocking=False):
            raise RuntimeError("The narration engine is busy. Try again in a moment.")
        try:
            return _synthesize(text, speed)
        finally:
            _NARRATION_SLOTS.release()


    def _synthesize(text, speed="Normal"):
        """Return WAV bytes from the installed system voice or ffmpeg's local flite filter."""
        if not text.strip() or len(text) > 100_000:
            raise ValueError("Select a readable passage of up to 100,000 characters.")
        if speed not in SPEEDS:
            raise ValueError("Choose a supported narration speed.")
        kind, executable = engine()
        if executable is None:
            raise RuntimeError("No supported local speech engine was found. Use Windows PowerShell with System.Speech, or install ffmpeg with libflite.")
        with TemporaryDirectory(prefix="bible_narration_") as directory:
            workspace = Path(directory)
            source = workspace / "scripture.txt"
            output = workspace / "narration.wav"
            try:
                if kind == "windows":
                    source.write_text(text, encoding="utf-8")
                    env = dict(os.environ, BIBLE_NARRATION_INPUT=str(source),
                               BIBLE_NARRATION_OUTPUT=str(output), BIBLE_NARRATION_RATE=str(SPEEDS[speed][0]))
                    command = [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                               base64.b64encode(WINDOWS_SCRIPT.encode("utf-16-le")).decode("ascii")]
                    subprocess.run(command, env=env, cwd=workspace, check=True, capture_output=True, timeout=180)
                else:
                    # Flite's English voice uses ASCII; retain ordinary punctuation and approximate accents.
                    plain = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "—": "-", "–": "-", "…": "..."}))
                    plain = unicodedata.normalize("NFKD", plain).encode("ascii", "ignore").decode("ascii")
                    source.write_text(plain, encoding="ascii")
                    command = [executable, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                               "-f", "lavfi", "-i", "flite=textfile=scripture.txt:voice=slt",
                               "-af", "atempo="+SPEEDS[speed][1], "-ac", "1", "-c:a", "pcm_s16le", output.name]
                    subprocess.run(command, cwd=workspace, check=True, capture_output=True, timeout=180)
                return _wav_bytes(output)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Narration took too long. Try a shorter passage.") from exc
            except (OSError, subprocess.CalledProcessError) as exc:
                message = ("Windows could not generate narration. Check that an English desktop speech voice is installed in Windows Settings → Time & language → Speech."
                           if kind == "windows" else "This ffmpeg installation could not generate local speech. It needs the libflite filter.")
                raise RuntimeError(message) from exc

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# NARRATION UI
# ===========================================================================
def _section_narration_ui(_modules, _asset_root):
    """A hands-free device voice player, with the original downloadable WAV fallback."""
    import re
    import streamlit as st
    SPEEDS = _modules['narration'].SPEEDS
    audio_signature = _modules['narration'].audio_signature
    engine = _modules['narration'].engine
    narration_text = _modules['narration'].narration_text
    synthesize = _modules['narration'].synthesize

    # The markup and script are fixed. Scripture is passed separately as data,
    # never interpolated into executable HTML or JavaScript. Only the passage,
    # not any personal journal entry or note, is given to the device voice.
    VOICE_HTML = """
<section class="voice-player" aria-label="Scripture narration">
  <label for="voice-choice">Voice</label>
  <select id="voice-choice" disabled aria-label="Narration voice" title="Online voices may use your browser’s speech service."><option>Finding voices…</option></select>
  <label for="voice-speed">Narration speed</label>
  <select id="voice-speed" aria-label="Narration speed">
    <option value="0.80">Slow</option><option value="0.94" selected>Normal</option><option value="1.15">Fast</option>
  </select>
  <div class="voice-actions">
    <button class="voice-play" type="button" disabled>Listen</button>
    <button class="voice-stop" type="button" disabled>Stop</button>
  </div>
  <p class="voice-status" aria-live="polite" role="status"></p>
</section>
"""
    VOICE_CSS = """
:host {color:var(--ink,#25362b);font-family:var(--sans,system-ui,sans-serif);display:block;}
.voice-player {display:grid;grid-template-columns:minmax(0,1fr);gap:.45rem;}
.voice-player label {font-size:.86rem;font-weight:500;color:var(--ink,#25362b);margin-top:.15rem;}
.voice-player select,.voice-player button {box-sizing:border-box;min-width:0;width:100%;font:inherit;font-size:.9rem;min-height:44px;border:1px solid var(--line,#d8ddd4);border-radius:.7rem;padding:.5rem .7rem;background:var(--paper,#fffdf8);color:var(--ink,#25362b);}
.voice-player select {text-overflow:ellipsis;}
.voice-actions {display:grid;grid-template-columns:minmax(0,2.5fr) minmax(0,1fr);gap:.5rem;margin-top:.45rem;}
.voice-player .voice-play {background:var(--accent,#316249);border-color:var(--accent,#316249);color:var(--on-accent,#fff);font-weight:600;}
.voice-player button:not(:disabled) {cursor:pointer;}
.voice-player button:disabled,.voice-player select:disabled {opacity:.55;}
.voice-player button:focus-visible,.voice-player select:focus-visible {outline:2px solid var(--accent,#316249);outline-offset:2px;}
.voice-status {font-size:.8rem;line-height:1.4;color:var(--muted,#5e7065);margin:0;overflow-wrap:anywhere;}
.voice-status:empty {display:none;}
"""
    VOICE_JS = r"""
export default function(component) {
  const root = component.parentElement;
  // One narration controller per page. Stop any previous instance even when
  // the host reuses DOM nodes rather than unmounting the component cleanly.
  const playerKey = Symbol.for('bible.study.device.voice.controller');
  if (typeof window[playerKey] === 'function') window[playerKey]();
  const voiceChoice = root.querySelector('#voice-choice');
  const rateChoice = root.querySelector('#voice-speed');
  const play = root.querySelector('.voice-play');
  const stop = root.querySelector('.voice-stop');
  const status = root.querySelector('.voice-status');
  if (!voiceChoice || !rateChoice || !play || !stop || !status) return;
  const synth = window.speechSynthesis;
  const passage = Array.isArray(component.data?.verses) ? component.data.verses : [];
  if (!synth || typeof window.SpeechSynthesisUtterance === 'undefined') {
    voiceChoice.replaceChildren(new Option('Unavailable', ''));
    status.textContent = 'Use Download audio on this browser.';
    return;
  }
  // Keep utterances short to avoid the long-utterance limits of some mobile
  // speech engines. Break at punctuation where possible without changing words.
  function chunks(text) {
    const words = String(text).trim().split(/\s+/).filter(Boolean);
    const result = [];
    let part = '';
    for (const word of words) {
      if (part && part.length + word.length + 1 > 220) {
        result.push(part); part = '';
      }
      part += (part ? ' ' : '') + word;
      if (part.length >= 75 && /[.!?;:][”"’']*$/.test(word)) {
        result.push(part); part = '';
      }
    }
    if (part) result.push(part);
    return result;
  }
  const queue = passage.flatMap(v => chunks(v.text).map(text => ({number: v.number, text})));
  let voices = [], state = 'idle', index = 0, epoch = 0;
  let utterance = null, nextTimer = null, startTimer = null, refreshTimer = null;
  function rank(v) {
    const name = v.name.toLowerCase();
    return (v.localService ? 100 : 0) + (/natural|neural|premium|enhanced/.test(name) ? 35 : 0)
      + (/google|microsoft/.test(name) ? 10 : 0) + (v.default ? 5 : 0);
  }
  function refreshVoices() {
    // Only English voices match the five bundled English editions. The browser
    // may list both downloaded device voices and optional online voices.
    const selected = voiceChoice.value;
    voices = synth.getVoices().filter(v => /^en(?:[-_]|$)/i.test(v.lang));
    voices.sort((a,b) => rank(b) - rank(a) || a.name.localeCompare(b.name));
    voiceChoice.replaceChildren();
    if (!voices.length) {
      voiceChoice.append(new Option('No English voice available', ''));
      if (state === 'idle') status.textContent = 'Try Download audio instead.';
    } else {
      for (const v of voices) {
        const label = `${v.name} · ${v.lang}${v.localService ? '' : ' · Online'}`;
        voiceChoice.append(new Option(label, v.voiceURI));
      }
      if (voices.some(v => v.voiceURI === selected)) voiceChoice.value = selected;
      if (state === 'idle') status.textContent = '';
    }
    controls();
  }
  function controls() {
    voiceChoice.disabled = !voices.length || state !== 'idle';
    rateChoice.disabled = state !== 'idle';
    play.disabled = !voices.length || !queue.length;
    play.textContent = state === 'playing' ? 'Pause' : state === 'paused' ? 'Resume' : 'Listen';
    stop.disabled = state === 'idle';
  }
  function clearTimers() {
    if (nextTimer !== null) clearTimeout(nextTimer);
    if (startTimer !== null) clearTimeout(startTimer);
    nextTimer = null; startTimer = null;
  }
  function cancelOwnSpeech() {
    // Ignore callbacks for a cancelled or replaced utterance.
    epoch++; clearTimers();
    if (utterance) { utterance = null; synth.cancel(); }
  }
  function halt(message) {
    cancelOwnSpeech(); state = 'idle'; index = 0;
    status.textContent = message || ''; controls();
  }
  function speakNext(token) {
    if (!play.isConnected) { dispose(); return; }
    if (state !== 'playing' || token !== epoch) return;
    if (index >= queue.length) { halt('Reading complete.'); return; }
    const selected = voices.find(v => v.voiceURI === voiceChoice.value);
    if (!selected) { halt('Choose a voice or use Download audio.'); return; }
    const current = queue[index];
    const u = new SpeechSynthesisUtterance(current.text);
    utterance = u; u.voice = selected; u.lang = selected.lang;
    u.rate = Number(rateChoice.value); u.pitch = 1; u.volume = 1;
    status.textContent = `Reading verse ${current.number}`;
    startTimer = setTimeout(() => {
      if (token === epoch && state === 'playing' && utterance === u) halt('Voice did not start. Try another or use Download audio.');
    }, 15000);
    u.onstart = () => {
      if (token === epoch && utterance === u && startTimer !== null) {
        clearTimeout(startTimer); startTimer = null;
      }
    };
    u.onend = () => {
      if (token !== epoch || state !== 'playing' || utterance !== u) return;
      clearTimers(); utterance = null;
      const next = queue[++index];
      nextTimer = setTimeout(() => speakNext(token), next && next.number !== current.number ? 240 : 90);
    };
    u.onerror = () => {
      if (token === epoch && state === 'playing' && utterance === u) halt('Voice unavailable. Try another or use Download audio.');
    };
    try { synth.speak(u); }
    catch (_) { halt('Voice unavailable. Use Download audio.'); }
  }
  function togglePlay() {
    if (state === 'playing') {
      cancelOwnSpeech(); state = 'paused'; status.textContent = `Paused at verse ${queue[index]?.number ?? ''}`; controls(); return;
    }
    // Restart the current phrase on resume: this also works on mobile engines
    // that do not implement the native pause/resume methods consistently.
    if (state === 'idle') index = 0;
    state = 'playing'; controls(); speakNext(++epoch);
  }
  function stopPlay() { halt(''); }
  play.addEventListener('click', togglePlay);
  stop.addEventListener('click', stopPlay);
  synth.addEventListener('voiceschanged', refreshVoices);
  refreshVoices();
  // Some browsers populate getVoices asynchronously without a timely event.
  refreshTimer = setTimeout(() => { if (!voices.length) refreshVoices(); }, 900);
  let disposed = false;
  const observer = new MutationObserver(() => { if (!play.isConnected) dispose(); });
  observer.observe(document.documentElement, {childList:true, subtree:true});
  observer.observe(root, {childList:true, subtree:true});
  function dispose() {
    if (disposed) return;
    disposed = true;
    cancelOwnSpeech(); state = 'idle'; clearTimeout(refreshTimer);
    observer.disconnect();
    window.removeEventListener('pagehide', dispose);
    synth.removeEventListener('voiceschanged', refreshVoices);
    play.removeEventListener('click', togglePlay); stop.removeEventListener('click', stopPlay);
    if (window[playerKey] === dispose) delete window[playerKey];
  }
  window[playerKey] = dispose;
  window.addEventListener('pagehide', dispose);
  return dispose;
}
"""
    device_player = st.components.v2.component("bible_device_voice", html=VOICE_HTML,
        css=VOICE_CSS, js=VOICE_JS)

    def render_narration(reference, version, verses):
        if not verses or not (text := narration_text(verses)):
            return
        panel = st.expander("Listen to Scripture", expanded=False, icon=":material/headphones:",
                            key="listen_panel", on_change="rerun")
        if not panel.open:
            return
        with panel:
            mode = st.segmented_control("Audio mode", ["Listen", "Download audio"],
                default="Listen", key="narration_mode", label_visibility="collapsed", required=True,
                width="stretch", wrap=False)
            if mode != "Download audio":
                # Only public Scripture is passed to the browser. User-selected
                # online voices are clearly identified in the voice list.
                device_player(key="device_narration_" + audio_signature(reference, version, text, "device")[:16],
                    data={"reference":reference, "version":version,
                    "verses":[{"number":v["verse"], "text":v["text"].strip()} for v in verses if v.get("text", "").strip()]})
                return

            kind, executable = engine()
            if not executable:
                st.info("Downloadable audio is unavailable. Try Listen instead.")
                st.session_state.pop("narration_audio", None)
                return
            speed = st.selectbox("Narration speed", list(SPEEDS), index=1, key="narration_speed")
            if _modules['session_runtime'].is_guest() and len(text) > 6000:
                st.info("Select a shorter passage of up to 6,000 characters using Book & chapter.")
                st.session_state.pop("narration_audio", None)
                return
            signature = audio_signature(reference, version, text, speed)
            previous = st.session_state.get("narration_audio")
            if previous and previous["signature"] != signature:
                st.session_state.pop("narration_audio", None)
                previous = None
            if st.button("Generate audio" if not previous else "Regenerate audio",
                         key="narration_generate", icon=":material/play_circle:", type="primary", width="stretch"):
                try:
                    with st.spinner("Preparing Scripture audio…"):
                        audio = synthesize(text, speed)
                    previous = {"signature": signature, "audio": audio}
                    st.session_state.narration_audio = previous
                except (RuntimeError, ValueError):
                    st.warning("Audio could not be generated. Try a shorter passage or switch to Listen.")
            if previous:
                st.audio(previous["audio"], format="audio/wav")
                filename = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{reference}-{version}").strip("-") + ".wav"
                st.download_button("Download narration", previous["audio"], file_name=filename,
                                   mime="audio/wav", key="narration_download", icon=":material/download:", width="stretch",
                                   on_click="ignore")

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# STORAGE MIGRATION
# ===========================================================================
def _section_storage_migration(_modules, _asset_root):
    """One-time migration from version-local databases to the permanent user directory."""

    from contextlib import closing
    from dataclasses import dataclass
    from pathlib import Path
    from tempfile import mkstemp
    import json
    import os
    import re
    import sqlite3
    import time

    persistent_store = _modules['persistent_store']

    DB_NAME = "bible_study.sqlite3"
    DATA_TABLES = ("devotional_completion", "prayer_journal", "personal_plans",
                   "personal_plan_chapters", "memory_cards", "study_notebook")
    KNOWN_TABLES = {"app_state", *DATA_TABLES}


    @dataclass(frozen=True)
    class LegacyDatabase:
        path: Path
        modified: float
        marks: int
        guided_days: int
        devotionals: int
        prayers: int
        plans: int
        plan_chapters_read: int
        memory_cards: int
        notebook: int

        @property
        def entries(self):
            return sum((self.marks, self.guided_days, self.devotionals, self.prayers,
                        self.plans, self.plan_chapters_read, self.memory_cards, self.notebook))


    def project_directory():
        return Path(__file__).resolve().parent


    def _read_only(path):
        return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)


    def _tables(connection):
        return {r[0] for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}


    def inspect_legacy(path):
        """Read counts only from a previous app's database; never write to it."""
        path = Path(path).resolve()
        with closing(_read_only(path)) as connection:
            tables = _tables(connection)
            if not tables.intersection(KNOWN_TABLES):
                raise ValueError("This is not a recognized Bible Study database.")
            state = {}
            if "app_state" in tables:
                row = connection.execute("SELECT payload FROM app_state WHERE state_id='default'").fetchone()
                if row:
                    state = json.loads(row[0])
                    if not isinstance(state, dict):
                        raise ValueError("The previous app state is not valid.")
            def count(table, condition=""):
                if table not in tables:
                    return 0
                # Table names and condition are fixed internal constants.
                return connection.execute(f"SELECT COUNT(*) FROM {table} {condition}").fetchone()[0]
            marks = state.get("marks", {})
            done = state.get("planDone", {})
            guided = sum(len(v) for v in done.values() if isinstance(v, list)) if isinstance(done, dict) else 0
            modified = path.stat().st_mtime
            wal = path.with_name(path.name+"-wal")
            if wal.exists():
                modified = max(modified, wal.stat().st_mtime)
            return LegacyDatabase(path, modified, len(marks) if isinstance(marks, dict) else 0,
                guided, count("devotional_completion"), count("prayer_journal"),
                count("personal_plans"), count("personal_plan_chapters", "WHERE completed_date IS NOT NULL"),
                count("memory_cards"), count("study_notebook"))


    def _app_folder(path):
        name = re.sub(r"[^a-z0-9]", "", path.name.casefold())
        return name.startswith("biblestudy") or name.startswith("bibleapp")


    def candidate_paths(project_root=None):
        """Check just this project and nearby, recognizable Bible app folders."""
        root = Path(project_root or project_directory()).resolve()
        roots = {root}
        parents = {root.parent}
        # Windows users commonly keep extracted releases in Downloads, even if
        # the next release has been opened from a different local directory.
        if os.name == "nt":
            parents.add(Path.home() / "Downloads")
        if _app_folder(root.parent):
            parents.add(root.parent.parent)
        for parent in parents:
            try:
                siblings = list(parent.iterdir())
            except OSError:
                continue
            for sibling in siblings:
                if sibling.is_dir() and _app_folder(sibling):
                    roots.add(sibling)
                    # Support ZIP extraction that created an additional named folder.
                    try:
                        for child in sibling.iterdir():
                            if child.is_dir() and _app_folder(child):
                                roots.add(child)
                    except OSError:
                        pass
        found = set()
        target = persistent_store.database_path().resolve()
        for folder in roots:
            path = folder / ".data" / DB_NAME
            if path.is_file() and (folder == root or (folder / "bible_app_streamlit.py").is_file()):
                resolved = path.resolve()
                if resolved != target:
                    found.add(resolved)
        return sorted(found)


    def discover_legacy(project_root=None):
        candidates, unreadable = [], []
        for path in candidate_paths(project_root):
            try:
                candidates.append(inspect_legacy(path))
            except (sqlite3.Error, OSError, ValueError):
                unreadable.append(path)
        return sorted(candidates, key=lambda c: (-c.modified, str(c.path))), unreadable


    def choose_automatic(candidates, unreadable=()):
        """Only auto-pick if no meaningful saved collections could be overlooked."""
        if unreadable or not candidates:
            return None
        meaningful = [c for c in candidates if c.entries]
        if len(meaningful) == 1:
            return meaningful[0]
        if not meaningful:
            return candidates[0]  # newest preferences/empty state
        return None  # never guess between several sets of personal progress


    def migrate_database(source, target=None):
        """Snapshot the full SQLite database, including live WAL data, without overwriting."""
        source = Path(source).resolve()
        target = Path(target or persistent_store.database_path()).resolve()
        if target.exists():
            return False
        if source == target:
            raise ValueError("The source and destination database must be different.")
        inspect_legacy(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = mkstemp(prefix=".migration-", suffix=".sqlite3", dir=target.parent)
        os.close(fd)
        temporary = Path(temporary)
        try:
            deadline = time.monotonic() + 30
            def progress(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("The previous database is busy. Stop the old app and retry.")
            with closing(_read_only(source)) as old, closing(sqlite3.connect(temporary, timeout=10)) as new:
                old.backup(new, pages=128, progress=progress, sleep=0.10)
                if new.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise sqlite3.DatabaseError("The snapshot failed its integrity check.")
                # Publish a self-contained main database, not a WAL-dependent snapshot.
                new.execute("PRAGMA journal_mode=DELETE")
            # Never overwrite an existing shared DB, including one created concurrently.
            try:
                if os.name == "nt":
                    os.rename(temporary, target)  # Windows rename does NOT replace an existing file.
                else:
                    os.link(temporary, target)
            except FileExistsError:
                return False
            return True
        finally:
            for path in (temporary, temporary.with_name(temporary.name+"-wal"),
                         temporary.with_name(temporary.name+"-shm"), temporary.with_name(temporary.name+"-journal")):
                path.unlink(missing_ok=True)


    def create_empty_database(target=None):
        """Explicit fresh start, atomically reserve the stable database if still absent."""
        target = Path(target or persistent_store.database_path())
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb"):
                pass
        except FileExistsError:
            pass

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# STORAGE UI
# ===========================================================================
def _section_storage_ui(_modules, _asset_root):
    """Minimal first-launch storage setup; ordinary upgrades need no interaction."""
    from datetime import datetime
    from pathlib import Path
    import os
    import sqlite3

    import streamlit as st
    persistent_store = _modules['persistent_store']
    migration = _modules['storage_migration']


    def _import_one(candidate):
        try:
            if migration.migrate_database(candidate.path):
                st.session_state.storage_migrated = True
            return True
        except (sqlite3.Error, OSError, ValueError) as error:
            st.error("Your previous database could not be safely imported. Stop the old Streamlit app and retry. The original data has not been deleted.")
            return False


    def ensure_storage_ready():
        """Return True only when the app may safely initialize the selected database."""
        is_guest = _modules['session_runtime'].is_guest
        if is_guest():
            return True
        if os.environ.get("BIBLE_STUDY_DB"):
            return True   # Honor the explicitly selected destination without scanning.
        target = persistent_store.database_path()
        if target.exists():
            return True   # Existing permanent data always takes priority.
        candidates, unreadable = migration.discover_legacy()
        automatic = migration.choose_automatic(candidates, unreadable)
        if automatic:
            if _import_one(automatic):
                return True
            if st.button("Retry import", key="storage_retry"):
                st.rerun()
            return False
        if not candidates and not unreadable:
            # A normal new install; all subsequent releases open the same database.
            try:
                migration.create_empty_database(target)
                return True
            except OSError:
                st.error("The permanent Bible Study data folder is not writable. Check your Windows user account permissions.")
                return False

        st.title("Keep your saved Bible data")
        st.write("This is a one-time setup. Future versions will use the same permanent database automatically.")
        if unreadable:
            st.warning(f"{len(unreadable)} previous database(s) could not be read. You can stop the old app and retry, or choose an available copy. No previous data will be deleted.")
        if candidates:
            meaningful = [c for c in candidates if c.entries]
            recommended = meaningful[0] if meaningful else candidates[0]
            def label(item):
                timestamp = datetime.fromtimestamp(item.modified).strftime("%d %b %Y, %H:%M")
                return (f"{item.path.parent.parent.name} · {item.entries} saved items · {timestamp}")
            selected = st.radio("Choose which saved collection to keep", candidates, index=candidates.index(recommended),
                                format_func=label, key="storage_migration_choice")
            st.caption(str(selected.path.parent.parent))
            st.caption(f"{selected.marks} saved verses · {selected.prayers} prayers · {selected.devotionals} devotionals · {selected.plans} personal plans · {selected.memory_cards} memory cards · {selected.notebook} study notes")
            if st.button("Keep this saved data", type="primary", width="stretch", key="storage_import"):
                if _import_one(selected):
                    st.rerun()
        if st.button("Retry detection", key="storage_rescan", width="stretch"):
            st.rerun()
        with st.expander("Start with a clean library instead"):
            st.caption("Your previous folders and files will remain untouched. This begins a new shared database without importing their contents.")
            if st.button("Start fresh", key="storage_fresh", width="stretch"):
                try:
                    migration.create_empty_database(target)
                    st.rerun()
                except OSError:
                    st.error("The permanent data folder could not be created.")
        return False


    def render_storage_info():
        is_guest = _modules['session_runtime'].is_guest
        with st.expander("Data storage"):
            if is_guest():
                st.caption("This public app uses a separate temporary database for each browser session. It is stored on the host, not permanently on your device. Download a backup under Saved → Backups before leaving.")
                return
            st.caption("All future versions use this same database automatically. Your data is local and unencrypted.")
            st.code(str(persistent_store.database_path().resolve()), language=None)
            st.caption("You do not need to copy your project folders when updating. Keep this database safe if you move to another computer.")

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BACKUP STORE
# ===========================================================================
def _section_backup_store(_modules, _asset_root):
    """Verified, local SQLite snapshots and conservative recovery for Bible Study."""

    from contextlib import closing
    from dataclasses import dataclass
    from datetime import datetime
    from pathlib import Path
    from tempfile import mkstemp
    import os
    import re
    import sqlite3
    import threading
    import time

    persistent_store = _modules['persistent_store']
    storage_migration = _modules['storage_migration']

    AUTO_INTERVAL = 15 * 60
    AUTO_KEEP = 14
    _NAME = re.compile(r"^(auto|recent|manual|pre-restore)-\d{8}-\d{6}-\d{6}\.sqlite3$")
    _LOCK = threading.RLock()


    @dataclass(frozen=True)
    class Backup:
        path: Path
        kind: str
        modified: float
        size: int


    def data_file(target=None):
        return Path(target or persistent_store.database_path()).resolve()


    def directory(target=None):
        target = data_file(target)
        return target.parent / (target.stem + "_backups")


    def list_backups(target=None):
        folder = directory(target)
        if not folder.is_dir():
            return []
        items = []
        for p in folder.iterdir():
            match = _NAME.fullmatch(p.name)
            if match and p.is_file() and not p.is_symlink():
                stat = p.stat()
                items.append(Backup(p, match.group(1), stat.st_mtime, stat.st_size))
        return sorted(items, key=lambda item: (item.modified, item.path.name), reverse=True)


    def _read_only(path):
        connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        connection.execute("PRAGMA trusted_schema=OFF")
        return connection


    def verify(path):
        """Recognize an app database and check SQLite integrity before use."""
        path = Path(path)
        if not path.is_file():
            raise ValueError("The backup is missing.")
        with closing(_read_only(path)) as conn:
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("The database failed its integrity check.")
            if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise sqlite3.DatabaseError("The database has invalid linked records.")
        return storage_migration.inspect_legacy(path)


    def _copy(source, destination):
        deadline = time.monotonic() + 20
        def progress(status, remaining, total):
            if time.monotonic() > deadline:
                raise TimeoutError("The database is busy. Close other Bible Study windows and retry.")
        with closing(_read_only(source)) as src, closing(sqlite3.connect(destination, timeout=5)) as dst:
            src.backup(dst, pages=128, progress=progress, sleep=0.05)


    def _clean_temp(path):
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(path) + suffix).unlink(missing_ok=True)


    def create_backup(kind="manual", target=None):
        """Use SQLite's online backup API so committed WAL data is included."""
        if kind not in {"auto", "recent", "manual", "pre-restore"}:
            raise ValueError("Unknown backup type.")
        target = data_file(target)
        if not target.is_file():
            raise ValueError("No saved Bible Study database exists yet.")
        with _LOCK:
            folder = directory(target)
            folder.mkdir(parents=True, exist_ok=True)
            name = kind + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sqlite3"
            output = folder / name
            fd, tmp = mkstemp(prefix=".snapshot-", suffix=".sqlite3", dir=folder)
            os.close(fd)
            tmp = Path(tmp)
            try:
                _copy(target, tmp)
                with closing(sqlite3.connect(tmp)) as conn:
                    conn.execute("PRAGMA journal_mode=DELETE")
                verify(tmp)
                # Flush the complete snapshot before publishing its final name.
                with tmp.open("r+b") as file:
                    os.fsync(file.fileno())
                os.replace(tmp, output)
            finally:
                _clean_temp(tmp)
            if kind in {"auto", "recent"}:
                # Only prune after publishing a verified new copy. Keep archive
                # history plus the newest rolling backup; never prune manual or
                # pre-recovery safety copies.
                snapshots = list_backups(target)
                obsolete = [i for i in snapshots if i.kind == "auto"][AUTO_KEEP:]
                obsolete += [i for i in snapshots if i.kind == "recent" and i.path != output]
                for old in obsolete:
                    try:
                        old.path.unlink()
                    except OSError:
                        pass
            return output


    def auto_backup(target=None, now=None):
        """Refresh the newest snapshot after changes and keep spaced-out history.

    The rolling copy protects edits even if the app closes immediately.
    Historical automatic snapshots are made at most once per 15 minutes;
    unchanged data does not cause another snapshot.
    """
        target = data_file(target)
        if not target.is_file():
            return None
        now = time.time() if now is None else now
        with _LOCK:
            snapshots = list_backups(target)
            latest = snapshots[0] if snapshots else None
            wal = Path(str(target) + "-wal")
            changed = max(target.stat().st_mtime, wal.stat().st_mtime if wal.exists() else 0)
            if latest and changed <= latest.modified:
                return None
            archive = next((item for item in snapshots if item.kind == "auto"), None)
            kind = "auto" if archive is None or now - archive.modified >= AUTO_INTERVAL else "recent"
            return create_backup(kind, target)


    def selected_backup(name, target=None):
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("Select an existing Bible Study backup.")
        for item in list_backups(target):
            if item.path.name == name:
                return item.path
        raise ValueError("The selected backup is no longer available.")


    def restore_backup(name, target=None):
        """Restore the full database only after a verified safety snapshot.

    SQLite's backup API updates the destination atomically rather than
    replacing the Windows file underneath a process.
    """
        target = data_file(target)
        with _LOCK:
            source = selected_backup(name, target)
            verify(source)
            safety = create_backup("pre-restore", target) if target.exists() else None
            # If the current database cannot be snapshotted, do not overwrite it.
            _copy(source, target)
            verify(target)
            return safety


    def backup_bytes(name, target=None):
        source = selected_backup(name, target)
        verify(source)
        return source.read_bytes()


    def restore_file_when_closed(source, target=None):
        """Offline recovery, including a damaged main database.

    Caller must have stopped every app process. For a damaged database,
    retain raw byte copies of the main file and its SQLite companions before
    publishing a verified replacement. Never use this path in a live app.
    """
        import shutil
        source, target = Path(source).expanduser().resolve(), data_file(target)
        if source == target:
            raise ValueError("Choose a separate backup file, not the current database.")
        verify(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        safety = None
        try:
            if target.exists():
                safety = create_backup("pre-restore", target)
            elif any(Path(str(target) + s).exists() for s in ("-wal", "-shm", "-journal")):
                raise sqlite3.DatabaseError("Stray SQLite companion files exist.")
        except (sqlite3.DatabaseError, ValueError):
            # Preserve even damaged bytes. Do not discard old data to make
            # recovery convenient; a later specialist may be able to salvage it.
            quarantine = directory(target) / ("damaged-original-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
            quarantine.mkdir(parents=True, exist_ok=False)
            originals = [Path(str(target) + suffix) for suffix in ("", "-wal", "-shm", "-journal")]
            for path in originals:
                if path.exists():
                    backup = quarantine / path.name
                    shutil.copyfile(path, backup)
                    with backup.open("r+b") as file:
                        os.fsync(file.fileno())
            fd, staged = mkstemp(prefix=".recovery-", suffix=".sqlite3", dir=target.parent)
            os.close(fd)
            staged = Path(staged)
            removed = []
            try:
                _copy(source, staged)
                with closing(sqlite3.connect(staged)) as conn:
                    conn.execute("PRAGMA journal_mode=DELETE")
                verify(staged)
                with staged.open("r+b") as file:
                    os.fsync(file.fileno())
                try:
                    for path in originals[1:]:
                        if path.exists():
                            path.unlink()
                            removed.append(path)
                    os.replace(staged, target)
                except OSError:
                    for path in removed:
                        shutil.copy2(quarantine / path.name, path)
                    raise
                return quarantine
            finally:
                _clean_temp(staged)
        _copy(source, target)
        verify(target)
        return safety


    def export_session_database(max_bytes=25 * 1024 * 1024):
        """Return a standalone SQLite snapshot without retaining a server backup."""
        target = data_file()
        if not target.is_file():
            raise ValueError("No session data to export yet.")
        fd, name = mkstemp(prefix=".export-", suffix=".sqlite3", dir=target.parent)
        os.close(fd)
        temp = Path(name)
        try:
            _copy(target, temp)
            with closing(sqlite3.connect(temp)) as conn:
                conn.execute("PRAGMA journal_mode=DELETE")
            verify(temp)
            if temp.stat().st_size > max_bytes:
                raise ValueError("This backup is too large to download.")
            return temp.read_bytes()
        finally:
            _clean_temp(temp)

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BACKUP UI
# ===========================================================================
def _section_backup_ui(_modules, _asset_root):
    """Tools for protecting the permanent personal database."""
    from datetime import datetime
    import sqlite3
    import streamlit as st
    store = _modules['backup_store']
    persistent_store = _modules['persistent_store']

    ERRORS = (OSError, sqlite3.Error, ValueError, TimeoutError)


    def _label(item):
        date = datetime.fromtimestamp(item.modified).strftime("%d %b %Y, %H:%M:%S")
        kinds = {"auto": "Automatic history", "recent": "Latest changes", "manual": "Manual", "pre-restore": "Before recovery"}
        return f"{date} · {kinds[item.kind]} · {item.size / 1024:,.0f} KB"


    def render_guest_backups():
        clear_guest_session = _modules['session_runtime'].clear_guest_session
        st.subheader("Guest data & backup")
        st.info("Your saved verses, notes, prayers and progress belong to this browser session only. This public app has no account-based storage. Closing, refreshing, or restarting the app can reset your session.")
        st.caption("Download a full SQLite snapshot before leaving. The file is unencrypted; keep it private. You can restore the file using the separate local edition's recovery tool. The public app does not accept database uploads.")
        if st.button("Prepare session backup", key="guest_export_prepare", type="primary", icon=":material/backup:", width="stretch"):
            try:
                st.session_state.guest_export_bytes = store.export_session_database()
            except ERRORS:
                st.error("The session backup could not be prepared. Try again.")
        if st.session_state.get("guest_export_bytes"):
            st.download_button("Download session backup", data=st.session_state.guest_export_bytes,
                               file_name="bible-study-session.sqlite3", mime="application/x-sqlite3",
                               icon=":material/download:", key="guest_export_download", width="stretch",
                               on_click="ignore")
            st.caption("To include newer changes, prepare another backup before downloading.")
        with st.expander("Clear this guest session"):
            st.warning("This removes your current guest-session data and starts over. Save a backup first if needed.")
            confirmed = st.checkbox("I want to clear my current guest session", key="guest_clear_confirm")
            if st.button("Clear session data", key="guest_clear", disabled=not confirmed, width="stretch"):
                try:
                    clear_guest_session()
                except (OSError, RuntimeError):
                    st.error("Could not clear the session. Please reconnect.")
                else:
                    st.rerun()


    def render_backup_manager():
        is_guest = _modules['session_runtime'].is_guest
        if is_guest():
            render_guest_backups()
            return
        st.subheader("Backups & recovery")
        st.caption("Protect your highlights, notes, prayers, reading progress, memory cards and study notebook.")
        if st.session_state.pop("backup_restored", False):
            st.success("Backup restored. Your previous current data was kept in a separate safety copy.")
        try:
            backups = store.list_backups()
        except ERRORS:
            st.error("The backup folder could not be read. Check local folder permissions.")
            return
        with st.container(border=True, key="backup_summary"):
            st.markdown("**Automatic protection**")
            if backups:
                st.caption(f"Latest backup: {_label(backups[0])}")
            else:
                st.info("Your first backup will be created after saving.")
            st.caption("Saved changes refresh the latest verified backup. Keep 14 automatic history copies spaced at least 15 minutes apart, plus manual and recovery copies.")
            if st.button("Create backup now", key="backup_create", icon=":material/backup:", type="primary", width="stretch"):
                try:
                    store.create_backup()
                    st.session_state.backup_created = True
                    st.rerun()
                except ERRORS:
                    st.error("Backup could not be created. Check disk space, permissions and that the database is readable.")
            if st.session_state.pop("backup_created", False):
                st.success("Verified backup created.")
        st.caption("Backups are local and unencrypted. Download a copy to another trusted drive for protection against device failure.")
        if backups:
            names = [item.path.name for item in backups]
            index = {item.path.name: item for item in backups}
            choice = st.selectbox("Choose a saved backup", names, format_func=lambda n: _label(index[n]), key="backup_choice")
            try:
                info = store.verify(index[choice].path)
                st.caption(f"{info.marks} saved verses · {info.prayers} prayers · {info.devotionals} devotionals · {info.plans} plans · {info.memory_cards} memory cards · {info.notebook} study notes")
                st.download_button("Download selected backup", file_name=choice, data=index[choice].path.read_bytes(),
                                   mime="application/x-sqlite3", key="backup_download", icon=":material/download:", width="stretch")
            except ERRORS:
                st.warning("This backup did not pass verification. Choose a different copy.")
                return
            with st.expander("Restore this backup"):
                st.warning("Recovery replaces the current saved database with the selected point in time. Close other Bible Study tabs and stop any older app versions before restoring. A verified safety copy of the current database is created first.")
                confirmed = st.checkbox("I have closed other app sessions and want to restore this backup", key=f"backup_confirm_{choice}")
                if st.button("Restore selected backup", type="primary", key="backup_restore", disabled=not confirmed, icon=":material/restore:", width="stretch"):
                    try:
                        store.restore_backup(choice)
                    except ERRORS:
                        st.error("Restore could not be completed. Your current data was not intentionally deleted. If the current database is damaged, use the offline recovery instructions in the README.")
                    else:
                        # Drop all old widget and data state before the next app save.
                        for key in list(st.session_state):
                            del st.session_state[key]
                        st.session_state.active_view = "🔖 Saved"
                        st.session_state.saved_mode_pending = "Backups"
                        st.session_state.backup_restored = True
                        st.rerun()
        with st.expander("Data and backup locations"):
            st.caption("Personal database")
            st.code(str(persistent_store.database_path().resolve()), language=None)
            st.caption("Local backup folder")
            st.code(str(store.directory()), language=None)
            st.caption("These folders are independent of the extracted app. You do not need to copy old project folders when upgrading.")

        with st.expander("Recover when the app will not open"):
            st.write("Stop all Bible Study processes first. Open the new project folder in your terminal and run:")
            st.code("py recover_data.py", language="powershell")
            st.caption("Choose a verified backup and confirm recovery. For a downloaded backup on another drive, pass its file path as an argument. The recovery tool preserves the previous database or damaged raw files before replacing it.")

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})


# ===========================================================================
# BIBLE APP STREAMLIT
# ===========================================================================
def _section_bible_app_streamlit(_modules, _asset_root):
    """Bible Study screen rendering and application state.

Public entrypoint: streamlit run app.py
The separate catalog and reference-logic modules contain static study material
and non-UI parsing functions.
"""
    import html
    import re
    import sqlite3

    import httpx
    import streamlit as st

    corpus = _modules['bible_content']
    prefs = _modules['reading_preferences']
    study_resources = _modules['study_resources']
    BOOKS = _modules['bible_catalog'].BOOKS
    CHAPTERS = _modules['bible_catalog'].CHAPTERS
    OT_COUNT = _modules['bible_catalog'].OT_COUNT
    GUIDES = _modules['bible_catalog'].GUIDES
    STUDY_PLANS = _modules['bible_catalog'].STUDY_PLANS
    VERSIONS = _modules['bible_catalog'].VERSIONS
    CODES = _modules['bible_catalog'].CODES
    BOOK_CONTEXT = _modules['book_context'].BOOK_CONTEXT
    load_state = _modules['persistent_store'].load_state
    save_state = _modules['persistent_store'].save_state
    parse_ref = _modules['reference_logic'].parse_ref
    choose_section = _modules['reference_logic'].choose_section
    find_guide = _modules['reference_logic'].find_guide


    HIGHLIGHTS = {
        "gold": "#D7B466",
        "sage": "#7FA88A",
        "rose": "#C4788A",
        "sky": "#6EA3D4",
    }
    THEME_PALETTES = {
        "dark": {
            "bg": "#171e1a", "surface": "#222d25", "paper": "#202922",
            "line": "#3c4c40", "ink": "#f0eee4", "muted": "#aab7aa",
            "accent": "#a6c8a4", "on_accent": "#19281d", "subtle": "#314638",
            "highlights": HIGHLIGHTS,
        },
        "light": {
            "bg": "#f4f1e9", "surface": "#fffdf7", "paper": "#fffdf9",
            "line": "#deded0", "ink": "#29382f", "muted": "#64736a",
            "accent": "#356449", "on_accent": "#ffffff", "subtle": "#e6eee2",
            "highlights": {
                "gold": "#D4B65F", "sage": "#91B293",
                "rose": "#D99AA6", "sky": "#8DB5D8",
            },
        },
    }
    THEME_PALETTES.update({
        "sepia": {
            "bg": "#eee1cb", "surface": "#f8ecd6", "paper": "#fff3dd",
            "line": "#d9c7a8", "ink": "#34291e", "muted": "#725e48",
            "accent": "#80502f", "on_accent": "#fff8eb", "subtle": "#eaddc2",
            "highlights": HIGHLIGHTS,
        },
        "contrast": {
            "bg": "#080c09", "surface": "#111914", "paper": "#080c09",
            "line": "#69786d", "ink": "#ffffff", "muted": "#d0dcd3",
            "accent": "#c4ffb1", "on_accent": "#081008", "subtle": "#233c29",
            "highlights": {"gold": "#ffe16a", "sage": "#92e692", "rose": "#ff9db5", "sky": "#8fd8ff"},
        },
    })
    READER_SIZES = prefs.SIZES


    def init_state():
        defaults = {
            "loc": {"book": 42, "chapter": 1},
            "marks": {},
            "planDone": {},
            "activePlan": "life",
            "theme": "light",
            **prefs.DEFAULTS,
            "version": "web",
            "section_keywords": None,
            "focus": None,
            "end": None,
            "full_chapter": False,
            "plan_day": None,
            "edit_verse": None,
            "active_view": "📖 Read",
            "study": {
                "query": "",
                "result": None,
                "passages": [],
                "error": "",
                "deeper": False,
                "by_verse": False,
            },
            "selected_versions": ["kjv", "web", "bbe"],
            "study_mode": "Guided",
            "search_result": None,
            "deep_result": None,
        }
        saved = load_state() if "loc" not in st.session_state else {}
        persistent_keys = {"loc", "marks", "planDone", "activePlan", "theme", "version", *prefs.DEFAULTS}
        for key, value in defaults.items():
            if key not in st.session_state:
                st.session_state[key] = saved.get(key, value) if key in persistent_keys else value
        if not isinstance(st.session_state.theme, str) or st.session_state.theme not in THEME_PALETTES:
            st.session_state.theme = "light"
        for key, value in prefs.validated(st.session_state).items():
            st.session_state[key] = value
        if st.session_state.version not in VERSIONS:
            st.session_state.version = "web"
        if not isinstance(st.session_state.marks, dict):
            st.session_state.marks = {}
        if not isinstance(st.session_state.planDone, dict):
            st.session_state.planDone = {}
        location = st.session_state.loc
        valid_book = isinstance(location, dict) and isinstance(location.get("book"), int) and 0 <= location["book"] < len(BOOKS)
        valid_chapter = valid_book and isinstance(location.get("chapter"), int) and 1 <= location["chapter"] <= CHAPTERS[BOOKS[location["book"]][0]]
        if not (valid_book and valid_chapter):
            st.session_state.loc = {"book": 42, "chapter": 1}
        if st.session_state.activePlan not in STUDY_PLANS:
            st.session_state.activePlan = "life"
        if not isinstance(st.session_state.planDone, dict):
            st.session_state.planDone = {}
        for plan_id, completed in list(st.session_state.planDone.items()):
            if plan_id not in STUDY_PLANS or not isinstance(completed, list):
                st.session_state.planDone.pop(plan_id, None)
            else:
                st.session_state.planDone[plan_id] = sorted({i for i in completed if type(i) is int and 0 <= i < len(STUDY_PLANS[plan_id]["readings"])})


    def persist_app_state():
        """Persist user-facing data and preferences between local app sessions."""
        payload = {
            "loc": st.session_state.loc,
            "marks": st.session_state.marks,
            "planDone": st.session_state.planDone,
            "activePlan": st.session_state.activePlan,
            "theme": st.session_state.theme,
            **{key: st.session_state[key] for key in prefs.DEFAULTS},
            "version": st.session_state.version,
        }
        try:
            save_state(payload)
        except (OSError, sqlite3.Error, ValueError, TypeError) as error:
            st.warning("Your latest changes could not be saved. Please try again.")
            return
        is_guest = _modules['session_runtime'].is_guest
        if is_guest():
            # Guest data is already isolated; rolling server backups are not
            # durable and would give visitors a false sense of protection.
            return
        auto_backup = _modules['backup_store'].auto_backup
        try:
            auto_backup()
            st.session_state.pop("backup_error_reported", None)
        except (OSError, sqlite3.Error, ValueError, TimeoutError):
            if not st.session_state.get("backup_error_reported"):
                st.warning("Your data was saved, but automatic backup could not be created. Check Saved → Backups.")
                st.session_state.backup_error_reported = True


    @st.cache_data(ttl=3600, show_spinner=False)
    def fetch_titles(book_index, chapter):
        try:
            headings = corpus.local_headings().get(CODES[book_index], {}).get(str(chapter), {})
            return {int(number): title for number, title in headings.items()}
        except corpus.CorpusUnavailable:
            pass
        url = f"https://bible.helloao.org/api/BSB/{CODES[book_index]}/{chapter}.json"
        try:
            response = httpx.get(url, timeout=10)
            response.raise_for_status()
            titles, waiting = {}, []
            for item in response.json()["chapter"]["content"]:
                if item["type"] == "heading":
                    waiting.append(" ".join(
                        part for part in item["content"] if isinstance(part, str)
                    ))
                elif item["type"] == "verse" and waiting:
                    titles[item["number"]] = " — ".join(waiting)
                    waiting = []
            return titles
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {}


    @st.cache_data(ttl=3600, show_spinner=False)
    def fetch_verses(reference, version):
        parsed = parse_ref(reference)
        if parsed is None:
            raise RuntimeError("Invalid reference. Use a chapter, verse or range such as John 3:16-18.")
        code = CODES[list(CHAPTERS).index(parsed["book"])]
        try:
            result = corpus.local_verses(version, code, parsed["chapter"], parsed["verse"], parsed["end"])
        except corpus.CorpusUnavailable:
            pass
        else:
            if not result:
                raise RuntimeError("Passage not found in this translation. Check the verse numbers.")
            return result
        try:
            response = httpx.get(
                f"https://bible-api.com/{reference}",
                params={"translation": version},
                timeout=20,
            )
            if response.status_code == 404:
                raise RuntimeError("Passage not found. Check the chapter and verse numbers.")
            if response.status_code == 429:
                raise RuntimeError("The Bible text service is busy. Try again in a moment.")
            response.raise_for_status()
            verses = response.json()["verses"]
            if not verses or not all(
                isinstance(verse["verse"], int) and isinstance(verse["text"], str)
                for verse in verses
            ):
                raise ValueError
            return [
                {"verse": verse["verse"], "text": " ".join(verse["text"].split())}
                for verse in verses
            ]
        except RuntimeError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise RuntimeError(
                "Couldn’t get the Bible text. Check your connection and try again."
            ) from error


    def mark_key(book, chapter, version, verse):
        return f"{book}|{chapter}|{version}|{verse}"


    def set_location(book, chapter, verse=None, end=None, section_keywords=None,
                     full_chapter=False, plan_day=None, version=None):
        st.session_state.loc = {
            "book": next(i for i, item in enumerate(BOOKS) if item[0] == book),
            "chapter": chapter,
        }
        if version is not None:
            st.session_state.version = version
            st.session_state.reader_version = version
        st.session_state.focus = verse
        st.session_state.end = end
        st.session_state.section_keywords = section_keywords
        st.session_state.full_chapter = full_chapter
        st.session_state.plan_day = plan_day
        st.session_state.pop("personal_reading", None)
        st.session_state.active_view = "📖 Read"
        st.session_state.edit_verse = None


    def passage_reference():
        book = BOOKS[st.session_state.loc["book"]][0]
        chapter = st.session_state.loc["chapter"]
        focus, end = st.session_state.focus, st.session_state.end
        if focus is None:
            return f"{book} {chapter}"
        return f"{book} {chapter}:{focus}" + (f"-{end}" if end else "")


    def chapter_data():
        book_index = st.session_state.loc["book"]
        book = BOOKS[book_index][0]
        chapter = st.session_state.loc["chapter"]
        verses = fetch_verses(f"{book} {chapter}", st.session_state.version)
        titles = fetch_titles(book_index, chapter)
        focus = st.session_state.focus
        end = st.session_state.end

        section_keywords = st.session_state.section_keywords
        if section_keywords and not st.session_state.full_chapter:
            section = choose_section(titles, verses, section_keywords)
            if section:
                focus, end, section_title = section
                st.session_state.focus, st.session_state.end = focus, end
            else:
                section_title = None
        else:
            section_title = None

        if focus is not None and not st.session_state.full_chapter:
            verses = [v for v in verses if focus <= v["verse"] <= (end or focus)]
            titles = {n: title for n, title in titles.items()
                      if focus <= n <= (end or focus)}
        return book, chapter, verses, titles, section_title


    def render_theme():
        palette = THEME_PALETTES[st.session_state.theme]
        tokens = {
            "canvas": palette["bg"], "surface": palette["surface"],
            "paper": palette["paper"], "line": palette["line"],
            "ink": palette["ink"], "muted": palette["muted"],
            "accent": palette["accent"], "on-accent": palette["on_accent"],
            "subtle": palette["subtle"],
            "reader-size": READER_SIZES[st.session_state.reader_size],
            "reader-font": prefs.FONTS[st.session_state.reader_font],
            "reader-line": prefs.SPACING[st.session_state.reader_spacing],
            "reader-width": prefs.WIDTHS[st.session_state.reader_width],
        }
        variables = ";".join(f"--{key}:{value}" for key, value in tokens.items())
        color_scheme = "dark" if st.session_state.theme in ("dark", "contrast") else "light"
        review_css = """/* Review update: Testament tabs, audio-mode controls and unobstructed mobile dock. */
.st-key-reader_testament [role="radiogroup"], .st-key-narration_mode [role="radiogroup"] {
  display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr));gap:.35rem!important;
}
.st-key-reader_testament {max-width:28rem;}
.st-key-reader_testament button[role="radio"], .st-key-narration_mode button[role="radio"] {
  color:var(--muted)!important;background:var(--paper)!important;border:1px solid var(--line)!important;
  min-height:44px;min-width:0!important;max-width:100%;font-size:.85rem!important;white-space:normal;border-radius:.7rem!important;
}
.st-key-reader_testament button[role="radio"][aria-checked="true"],
.st-key-narration_mode button[role="radio"][aria-checked="true"] {
  background:var(--subtle)!important;color:var(--accent)!important;border-color:var(--accent)!important;font-weight:650!important;
}
@media (max-width: 850px) {
  /* Streamlit Community Cloud places its own floating controls at the bottom
     of the hosting page, outside our app iframe. Leave a dedicated clear strip
     so those controls cannot intercept any of the six navigation buttons. */
  [data-testid="stBottomBlockContainer"] {
    padding-bottom:calc(64px + env(safe-area-inset-bottom, 0px))!important;
    padding-top:4px!important;
  }
  .st-key-bottom_navigation_bar {padding:.28rem .35rem!important;gap:.3rem!important;}
  .st-key-bottom_navigation_bar [data-testid="stBaseButton-secondary"] {min-height:44px!important;padding:.3rem!important;}
  .st-key-nav_widget button[role="radio"] {min-height:46px!important;padding:.15rem 0!important;}
  .st-key-nav_widget button[role="radio"] > div > span:first-child {gap:.07rem!important;}
  .st-key-reader_testament {max-width:100%;}
  .st-key-reader_testament button[role="radio"] {font-size:.83rem!important;}
}
@media (max-width: 360px) {
  .st-key-nav_widget button[role="radio"] > div,
  .st-key-nav_widget button[role="radio"] > div > span:first-child {
    padding:0!important;width:100%!important;min-width:0!important;overflow:visible!important;
  }
  .st-key-nav_widget button[role="radio"] p {
    font-size:.61rem!important;overflow:visible!important;text-overflow:clip!important;white-space:nowrap!important;
  }
}
"""
        desktop_css = """/* Center the actual reading container regardless of Streamlit's flex alignment. */
[data-testid="stMain"] .block-container {
  width:100%!important;max-width:50rem!important;margin-inline:auto!important;box-sizing:border-box;
}
[data-testid="stMain"] .block-container:has(.st-key-reader_body) {
  max-width:var(--reader-width,50rem)!important;
}
[data-testid="stBottomBlockContainer"] {width:100%!important;margin-inline:auto!important;box-sizing:border-box;}
/* Keep the Install action discoverable, with a compact icon on phones. */
.st-key-app_header [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(.st-key-header_install) {
  flex:0 0 7.45rem!important;min-width:0!important;
}
.st-key-header_install button {white-space:nowrap!important;}
.st-key-header_install button p {font-size:.81rem!important;}
.st-key-reader_toolbar [data-testid="stHorizontalBlock"]:has(.st-key-reader_sidebar_toggle) {gap:.5rem!important;}
.st-key-reader_toolbar [data-testid="stColumn"]:has(.st-key-reader_sidebar_toggle) {flex:0 0 9rem!important;min-width:0!important;}
.st-key-reader_toolbar [data-testid="stColumn"]:has(.st-key-reader_testament) {flex:1 1 0!important;min-width:0!important;}
.st-key-reader_sidebar_toggle button {min-height:44px!important;}
.st-key-reader_study_rail {
  background:var(--surface);border:1px solid var(--line);border-radius:1rem;padding:1.05rem;
  color:var(--ink);min-width:0;overflow-wrap:anywhere;
}
.rail-heading {font:600 1.25rem/1.25 var(--serif);color:var(--ink);margin:0;}
.rail-book {font:650 .74rem/1.4 var(--sans);color:var(--accent);letter-spacing:.025em;margin:0 0 .35rem;}
.rail-context h3 {font:500 1.3rem/1.25 var(--serif);color:var(--ink);margin:0 0 .55rem;}
.rail-context p {font:400 .88rem/1.6 var(--sans);color:var(--muted);margin:0;}
.rail-divider {height:1px;background:var(--line);margin:.25rem 0;}
.st-key-install_link a {overflow-wrap:anywhere;word-break:break-word;}
.st-key-reader_study_rail [data-testid^="stBaseButton"] {text-align:left;}
@media (min-width:1100px) {
  [data-testid="stMain"] .block-container:has(.st-key-reader_workspace) {
    max-width:min(calc(var(--reader-width,50rem) + 20rem),86rem)!important;
  }
  .st-key-reader_workspace [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-reader_study_rail) {
    gap:1.4rem!important;align-items:flex-start!important;
  }
  .st-key-reader_workspace [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-reader_study_rail) > [data-testid="stColumn"]:has(.st-key-reader_study_rail) {
    flex:0 0 18.4rem!important;min-width:0!important;position:sticky!important;top:.75rem;
    max-height:calc(100dvh - 10rem);overflow-y:auto;align-self:flex-start!important;
  }
  .st-key-reader_workspace [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-reader_study_rail) > [data-testid="stColumn"]:not(:has(.st-key-reader_study_rail)) {
    flex:1 1 0!important;min-width:0!important;
  }
}
@media (max-width:1099px) {
  /* A sidebar opened on desktop does not add clutter when resized to mobile. */
  .st-key-reader_toolbar [data-testid="stColumn"]:has(.st-key-reader_sidebar_toggle),
  .st-key-reader_workspace [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-reader_study_rail) > [data-testid="stColumn"]:has(.st-key-reader_study_rail) {display:none!important;}
  .st-key-reader_workspace [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-reader_study_rail) > [data-testid="stColumn"]:not(:has(.st-key-reader_study_rail)) {
    flex:1 1 100%!important;width:100%!important;min-width:0!important;
  }
}
@media (max-width:640px) {
  .st-key-app_header [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(.st-key-header_install) {flex:0 0 2.65rem!important;}
  .st-key-header_install button p {position:absolute!important;width:1px!important;height:1px!important;overflow:hidden!important;clip-path:inset(50%);white-space:nowrap!important;}
}
@media (max-width:360px) {
  .st-key-app_header [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(.st-key-header_install) {flex:0 0 2.5rem!important;}
  .brand {gap:.3rem;}
  .brand-name {font-size:.91rem;white-space:normal;}
}
"""
        st.html(f"<style>:root {{{variables}; color-scheme: {color_scheme};}}{prefs.stylesheet()}{review_css}{desktop_css}</style>")


    def page_heading(title, description=None, kicker=None):
        kicker_html = f'<div class="page-kicker">{html.escape(kicker)}</div>' if kicker else ""
        desc_html = f'<div class="page-description">{html.escape(description)}</div>' if description else ""
        st.html(f'{kicker_html}<h1 class="page-heading">{html.escape(title)}</h1>{desc_html}')


    @st.dialog("Reading preferences", width="medium")
    def reading_settings():
        is_guest = _modules['session_runtime'].is_guest
        st.caption("Preferences apply to this guest session. They reset when a new session starts."
                   if is_guest() else "These settings are saved on this device and follow you into future updates.")
        with st.form("reader_preferences", border=False):
            theme = st.selectbox("Reading theme", prefs.THEMES,
                                 index=prefs.THEMES.index(st.session_state.theme), format_func=prefs.THEME_NAMES.get, key="pref_theme")
            size = st.selectbox("Text size", list(prefs.SIZES), index=list(prefs.SIZES).index(st.session_state.reader_size), key="pref_size")
            font = st.selectbox("Scripture font", list(prefs.FONTS), index=list(prefs.FONTS).index(st.session_state.reader_font), key="pref_font")
            a,b = st.columns(2)
            spacing = a.selectbox("Line spacing", list(prefs.SPACING), index=list(prefs.SPACING).index(st.session_state.reader_spacing), key="pref_spacing")
            width = b.selectbox("Reading width", list(prefs.WIDTHS), index=list(prefs.WIDTHS).index(st.session_state.reader_width), key="pref_width")
            layout = st.selectbox("Reading layout", prefs.LAYOUTS, index=prefs.LAYOUTS.index(st.session_state.reader_layout), key="pref_layout",
                                  help="Automatic uses continuous reading for long chapters. Verse tools show a button beside each verse. Continuous uses a verse chooser above Scripture.")
            st.checkbox("Show section headings", value=st.session_state.reader_headings, key="pref_headings")
            st.checkbox("Show verse numbers", value=st.session_state.reader_numbers, key="pref_numbers")
            st.checkbox("Show personal notes below verses", value=st.session_state.reader_notes, key="pref_notes")
            apply = st.form_submit_button("Apply reading settings", type="primary", icon=":material/check:", width="stretch")
            reset = st.form_submit_button("Reset to defaults", width="stretch")
        if apply or reset:
            if reset:
                st.session_state.update(prefs.DEFAULTS)
                st.session_state.theme = "light"
            else:
                st.session_state.update({"theme":theme, "reader_size":size, "reader_font":font, "reader_spacing":spacing,
                    "reader_width":width, "reader_layout":layout, "reader_headings":st.session_state.pref_headings,
                    "reader_numbers":st.session_state.pref_numbers, "reader_notes":st.session_state.pref_notes})
            st.session_state.pop("reader_size_widget", None)
            persist_app_state()
            st.rerun()
        st.divider()
        st.caption("Guest data is temporary. Download a backup before leaving, and avoid sensitive personal information."
                   if is_guest() else "Protect your notes and progress with local backups.")
        if st.button("Backups & recovery", key="settings_backups", icon=":material/backup:", width="stretch"):
            st.session_state.active_view = "🔖 Saved"
            st.session_state.saved_mode_pending = "Backups"
            st.rerun()


    @st.dialog("Install Bible Study", width="small")
    def install_app():
        st.caption("Add a shortcut to your device. Bible Study still needs an internet connection.")
        platform = st.segmented_control("Device", ["Android", "iPhone", "Computer"],
            default="Android", key="install_device", required=True, width="stretch", wrap=False)
        if platform == "iPhone":
            st.markdown("1. Open Bible Study in **Safari**.\n"
                        "2. Tap **Share** (or open the page menu, then Share).\n"
                        "3. Choose **Add to Home Screen**.\n"
                        "4. Enable **Open as Web App**, if shown, and tap **Add**.")
        elif platform == "Computer":
            st.markdown("1. Open Bible Study in **Chrome**.\n"
                        "2. Open the browser's three-dot menu.\n"
                        "3. Choose **Cast, save, and share → Install page as app** (if available).\n"
                        "4. Confirm the installation, or bookmark the site if the option is unavailable.")
        else:
            st.markdown("1. Open Bible Study in **Chrome**.\n"
                        "2. Tap the browser's three-dot menu.\n"
                        "3. Choose **Add to Home screen** or **Install and create shortcut**.\n"
                        "4. Tap **Add** or **Install** and follow the prompts.")
        st.caption("Open this address in your browser if you are using an in-app browser:")
        with st.container(key="install_link"):
            st.markdown("[bible-study-by-theo.streamlit.app](https://bible-study-by-theo.streamlit.app/)")


    def render_header():
        with st.container(key="app_header"):
            left, install, search, settings, theme = st.columns([5,2,1,1,1], vertical_alignment="center", wrap=False, gap="small")
            left.html(
                '<div class="brand"><div class="brand-icon" aria-hidden="true">B</div>'
                '<div><div class="brand-name">Bible Study</div></div></div>'
            )
            if install.button("Install App", key="header_install", icon=":material/install_mobile:",
                              help="Add Bible Study to your home screen", width="stretch"):
                install_app()
            if search.button("", key="header_search", icon=":material/search:", help="Search Scripture", width="stretch"):
                st.session_state.active_view = "🔎 Study"
                st.session_state.study_mode_pending = "Search"
                st.rerun()
            if settings.button("", key="app_settings", icon=":material/settings:", help="Reading preferences and backups", width="stretch"):
                reading_settings()
            with theme:
                st.button(
                    "", key="theme_toggle",
                    icon=":material/light_mode:" if st.session_state.theme in ("dark", "contrast")
                    else ":material/dark_mode:",
                    help="Switch to light mode" if st.session_state.theme in ("dark", "contrast") else "Switch to dark mode",
                    on_click=toggle_theme, width="stretch",
                )


    @st.dialog("Choose a book and chapter", width="small")
    def book_picker():
        with st.form("quick_reference_form", border=False):
            reference = st.text_input("Jump to a reference", placeholder="John 3:16 or Psalm 23", max_chars=80, key="quick_reference")
            if st.form_submit_button("Open reference", icon=":material/arrow_forward:", width="stretch"):
                parsed = parse_ref(reference)
                if parsed:
                    set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"])
                    persist_app_state()
                    st.rerun()
                else:
                    st.warning("Enter a valid reference, such as John 3:16 or Romans 8:1-11.")
        st.divider()
        selected_book = st.selectbox(
            "Book",
            range(len(BOOKS)),
            format_func=lambda index: BOOKS[index][0],
            index=st.session_state.loc["book"],
            key="picker_book",
        )
        chapter_count = BOOKS[selected_book][1]
        current_chapter = (
            st.session_state.loc["chapter"]
            if selected_book == st.session_state.loc["book"] else 1
        )
        selected_chapter = st.selectbox(
            "Chapter",
            range(1, chapter_count + 1),
            index=min(current_chapter, chapter_count) - 1,
            key="picker_chapter",
        )
        if st.button("Open chapter", type="primary", use_container_width=True):
            st.session_state.loc = {
                "book": selected_book, "chapter": selected_chapter,
            }
            st.session_state.focus = None
            st.session_state.end = None
            st.session_state.section_keywords = None
            st.session_state.full_chapter = False
            st.session_state.plan_day = None
            st.session_state.pop("personal_reading", None)
            st.session_state.edit_verse = None
            st.rerun()


    def close_verse_editor():
        st.session_state.edit_verse = None


    @st.dialog("Verse tools", width="medium", on_dismiss=close_verse_editor)
    def verse_editor(number, verse_text, book, chapter, version):
        st.markdown(f"### {book} {chapter}:{number}")
        st.html(f'<div class="saved-verse">{html.escape(verse_text)}</div>')
        key = mark_key(book, chapter, version, number)
        mark = st.session_state.marks.get(key, {})
        palette = THEME_PALETTES[st.session_state.theme]
        st.caption("Highlight")
        cols = st.columns(4)
        for column, (name, color) in zip(cols, palette["highlights"].items()):
            label = f"{'✓ ' if mark.get('color') == name else ''}{name.title()}"
            if column.button(label, key=f"color_{key}_{name}", use_container_width=True):
                updated = dict(mark)
                updated["color"] = None if mark.get("color") == name else name
                updated["text"] = verse_text
                if updated.get("color") or updated.get("note"):
                    st.session_state.marks[key] = updated
                else:
                    st.session_state.marks.pop(key, None)
                persist_app_state()
                st.rerun()
            column.markdown(
                f"<div style='height:5px;border-radius:4px;background:{color};"
                "margin-top:-0.5rem'></div>",
                unsafe_allow_html=True,
            )

        note = st.text_area(
            "Personal note",
            value=mark.get("note") or "",
            help="Guest notes are temporary and stored on the app server. Avoid sensitive information."
                 if _modules['session_runtime'].is_guest() else None,
            placeholder="Write a note on this verse",
            key=f"note_{key}",
        )
        left, right = st.columns(2)
        if left.button("Save note", type="primary", use_container_width=True):
            updated = dict(st.session_state.marks.get(key, {}))
            updated["text"] = verse_text
            updated["note"] = note.strip() or None
            if updated.get("color") or updated.get("note"):
                st.session_state.marks[key] = updated
            else:
                st.session_state.marks.pop(key, None)
            st.session_state.edit_verse = None
            persist_app_state()
            st.rerun()
        if right.button("Remove highlight and note", use_container_width=True):
            st.session_state.marks.pop(key, None)
            st.session_state.edit_verse = None
            persist_app_state()
            st.rerun()

        if st.button("Explore this verse", key=f"deep_{key}", icon=":material/school:", width="stretch"):
            st.session_state.edit_verse = None
            open_deep_study(f"{book} {chapter}:{number}", version)
            st.rerun()
        if st.button("Memorize this verse", key=f"memory_add_{key}", icon=":material/psychology:", width="stretch"):
            st.session_state.edit_verse = None
            memorize_reference(f"{book} {chapter}:{number}", version)
        a, b = st.columns(2, wrap=False)
        if a.button("Word study", key=f"word_add_{key}", icon=":material/translate:", width="stretch"):
            open_words = _modules['scholar_ui'].open_words
            st.session_state.edit_verse = None
            open_words(f"{book} {chapter}:{number}")
            st.rerun()
        if b.button("Study note", key=f"notebook_add_{key}", icon=":material/edit_note:", width="stretch"):
            open_notebook = _modules['scholar_ui'].open_notebook
            st.session_state.edit_verse = None
            open_notebook(f"{book} {chapter}:{number}", version)
            st.rerun()
        st.caption("Use the copy icon to copy the reference and verse.")
        st.code(f"{book} {chapter}:{number} — {verse_text}", language=None)


    def change_chapter(delta):
        if st.session_state.get("personal_reading") is not None:
            current_personal_reading = _modules['growth_ui'].current_personal_reading
            open_plan_chapter = _modules['growth_ui'].open_plan_chapter
            try:
                current, rows = current_personal_reading()
                if current is not None:
                    index = current["position"] + delta
                    if 0 <= index < len(rows):
                        open_plan_chapter(rows[index], set_location)
                    return
            except (sqlite3.Error, OSError):
                st.session_state.pop("personal_reading", None)
        loc = st.session_state.loc
        if st.session_state.plan_day is not None:
            plan_id = st.session_state.activePlan
            readings = STUDY_PLANS[plan_id]["readings"]
            day = st.session_state.plan_day + delta
            if 0 <= day < len(readings):
                book, chapter = readings[day]
                st.session_state.plan_day = day
                set_location(book, chapter, section_keywords=st.session_state.section_keywords,
                             plan_day=day)
            return

        book_index, chapter = loc["book"], loc["chapter"] + delta
        if 1 <= chapter <= BOOKS[book_index][1]:
            loc["chapter"] = chapter
        elif chapter < 1 and book_index > 0:
            st.session_state.loc = {
                "book": book_index - 1, "chapter": BOOKS[book_index - 1][1],
            }
        elif chapter > BOOKS[book_index][1] and book_index < len(BOOKS) - 1:
            st.session_state.loc = {"book": book_index + 1, "chapter": 1}
        st.session_state.focus = None
        st.session_state.end = None
        st.session_state.full_chapter = False
        st.session_state.section_keywords = None
        st.session_state.edit_verse = None


    def switch_testament():
        target = st.session_state.reader_testament
        current = "Old Testament" if st.session_state.loc["book"] < OT_COUNT else "New Testament"
        if target == current:
            return
        # Return to the last chapter visited in each Testament during this
        # session. First visits begin at Genesis 1 or Matthew 1.
        positions = st.session_state.get("testament_positions", {})
        default_book = 0 if target == "Old Testament" else OT_COUNT
        location = positions.get(target, {"book": default_book, "chapter": 1})
        set_location(BOOKS[location["book"]][0], location["chapter"])


    def render_reader():
        book_index = st.session_state.loc["book"]
        book = BOOKS[book_index][0]
        chapter = st.session_state.loc["chapter"]
        testament = "Old Testament" if book_index < OT_COUNT else "New Testament"
        positions = st.session_state.get("testament_positions", {})
        positions[testament] = dict(st.session_state.loc)
        st.session_state.testament_positions = positions
        st.session_state.reader_testament = testament
        with st.container(key="reader_toolbar"):
            tabs, sidebar_toggle = st.columns([3, 1], wrap=False, vertical_alignment="center", gap="small")
            tabs.segmented_control("Testament", ["Old Testament", "New Testament"],
                key="reader_testament", on_change=switch_testament, required=True,
                label_visibility="collapsed", wrap=False, width="stretch")
            sidebar_open = st.session_state.get("reader_sidebar_open", False)
            if sidebar_toggle.button("Hide sidebar" if sidebar_open else "Study sidebar",
                    key="reader_sidebar_toggle", icon=":material/dock_to_right:", width="stretch"):
                st.session_state.reader_sidebar_open = not sidebar_open
                st.rerun()
        page_heading(f"{book} {chapter}", f"Chapter {chapter} of {CHAPTERS[book]}")

        reader_version = st.session_state.get("reader_version", st.session_state.version)
        if reader_version not in VERSIONS:
            reader_version = st.session_state.version
            st.session_state.reader_version = reader_version
        st.session_state.version = reader_version

        with st.container(key="reader_controls"):
            choose, settings = st.columns([3, 1], wrap=False, vertical_alignment="center")
            if choose.button(
                "Book & chapter", key="choose_passage", icon=":material/menu_book:",
                width="stretch", help="Choose a book and chapter",
            ):
                book_picker()
            with settings:
                with st.popover("Aa", help="Quick text size", width="stretch"):
                    st.markdown("**Reading text size**")
                    size = st.segmented_control(
                        "Text size", list(READER_SIZES),
                        default=st.session_state.reader_size, key="reader_size_widget",
                        required=True, label_visibility="collapsed", width="stretch", wrap=True,
                    )
                    if size and size != st.session_state.reader_size:
                        st.session_state.reader_size = size
                        persist_app_state()
                        st.rerun()
                    st.caption("Open the settings icon for fonts, themes, layout and spacing.")
            st.segmented_control(
                "Bible translation", options=list(VERSIONS),
                format_func=lambda code: code.upper(), default=reader_version,
                key="reader_version", required=True, label_visibility="collapsed",
                wrap=False, width="stretch",
            )
            st.caption(VERSIONS[reader_version])

        try:
            with st.spinner("Loading passage…"):
                book, chapter, verses, titles, section_title = chapter_data()
        except RuntimeError as error:
            st.error(str(error))
            if st.button("Retry", icon=":material/refresh:"):
                st.rerun()
            return

        if section_title:
            st.caption(f"Focused section: {section_title}")
        if section_title or st.session_state.focus is not None:
            label = "Show full chapter" if not st.session_state.full_chapter else "Show focused passage"
            if st.button(label, icon=":material/unfold_more:", width="stretch"):
                st.session_state.full_chapter = not st.session_state.full_chapter
                st.rerun()

        if not verses:
            st.warning("No verses were returned for this passage.")
        else:
            render_narration = _modules['narration_ui'].render_narration
            reference = f"{book} {chapter}"
            if st.session_state.focus is not None and not st.session_state.full_chapter:
                reference += f":{verses[0]['verse']}"
                if len(verses) > 1:
                    reference += f"-{verses[-1]['verse']}"
            render_narration(reference, reader_version, verses)
            a, b = st.columns(2, wrap=False)
            if a.button("Compare", key="reader_compare", icon=":material/compare_arrows:", width="stretch"):
                open_compare = _modules['scholar_ui'].open_compare
                open_compare(reference, reader_version)
                st.rerun()
            if b.button("Word study", key="reader_words", icon=":material/translate:", width="stretch"):
                open_words = _modules['scholar_ui'].open_words
                open_words(f"{book} {chapter}:{verses[0]['verse']}")
                st.rerun()

        palette = THEME_PALETTES[st.session_state.theme]
        use_continuous = prefs.continuous(st.session_state.reader_layout, len(verses))

        def verse_parts(verse):
            number = verse["verse"]
            key = mark_key(book, chapter, st.session_state.version, number)
            mark = st.session_state.marks.get(key, {})
            title = (f'<div class="section-title">{html.escape(titles[number])}</div>'
                     if st.session_state.reader_headings and number in titles else "")
            background = palette["highlights"].get(mark.get("color"))
            classes = "bible-verse" + (" is-highlighted" if background else "")
            if not st.session_state.reader_numbers:
                classes += " hide-verse-number"
            style = f'style="--mark:{background};--mark-bg:{background}29"' if background else ""
            number_html = f'<span class="verse-number">{number}</span>' if st.session_state.reader_numbers else ""
            text = f'<div class="{classes}" {style}>{number_html}<span>{html.escape(verse["text"].strip())}</span></div>'
            if mark.get("note") and st.session_state.reader_notes:
                text += f'<div class="verse-note">{html.escape(mark["note"])}</div>'
            return key, mark, title, text

        if use_continuous and verses:
            with st.container(key="continuous_tools"):
                pick, action = st.columns([3,2], vertical_alignment="bottom", wrap=False)
                number = pick.selectbox("Verse tools", [v["verse"] for v in verses], format_func=lambda n: f"Verse {n}",
                    key=f"continuous_verse_{book_index}_{chapter}_{reader_version}_{verses[0]['verse']}_{verses[-1]['verse']}")
                if action.button("Open verse tools", key="continuous_edit", icon=":material/edit:", width="stretch"):
                    st.session_state.edit_verse = number
                    st.rerun()
            with st.container(key="reader_body"):
                blocks = [verse_parts(v) for v in verses]
                st.html('<div class="continuous-passage">' + "".join(title + text for _,_,title,text in blocks) + '</div>')
        else:
            with st.container(key="reader_body"):
                for verse in verses:
                    number = verse["verse"]
                    key, mark, title, text = verse_parts(verse)
                    if title:
                        st.html(title)
                    left, right = st.columns([9, 1], vertical_alignment="center", wrap=False)
                    left.html(text)
                    if right.button(
                        "", key=f"edit_{key}", help=f"Highlight or add a note to verse {number}",
                        type="tertiary", icon=":material/bookmark_added:" if mark else ":material/edit:",
                        width="stretch",
                    ):
                        st.session_state.edit_verse = number
                        st.rerun()

        if st.session_state.get("personal_reading") is not None:
            render_plan_reader_controls = _modules['growth_ui'].render_plan_reader_controls
            render_plan_reader_controls(book, chapter, set_location)
        if st.session_state.edit_verse is not None:
            selected = next((v for v in verses if v["verse"] == st.session_state.edit_verse), None)
            if selected:
                verse_editor(selected["verse"], selected["text"].strip(),
                             book, chapter, st.session_state.version)
            else:
                st.session_state.edit_verse = None


    def render_reader_study_rail():
        """Context and next steps for the passage currently visible in the reader."""
        book_index = st.session_state.loc["book"]
        book = BOOKS[book_index][0]
        chapter = st.session_state.loc["chapter"]
        version = st.session_state.version
        context_title, context_body = BOOK_CONTEXT[CODES[book_index]]
        reference = f"{book} {chapter}" if st.session_state.full_chapter else passage_reference()
        with st.container(key="reader_study_rail", gap="small"):
            st.html('<h2 class="rail-heading">Study sidebar</h2>')
            st.html(f'<div class="rail-context"><div class="rail-book">About {html.escape(book)}</div>'
                    f'<h3>{html.escape(context_title)}</h3><p>{html.escape(context_body)}</p></div>')
            st.html('<div class="rail-divider" role="presentation"></div>')
            headings = fetch_titles(book_index, chapter)
            if headings:
                starts = sorted(headings)
                section = st.selectbox("Chapter outline", starts,
                    format_func=lambda n: f"{n} · {headings[n]}",
                    key=f"rail_section_{book_index}_{chapter}_{version}")
                if st.button("Read section", key="rail_read_section", icon=":material/menu_book:", width="stretch"):
                    # Use the actual translation's verse numbers at the end of
                    # the chapter, rather than assuming a fixed verse count.
                    try:
                        chapter_verses = fetch_verses(f"{book} {chapter}", version)
                        last = chapter_verses[-1]["verse"]
                        next_start = next((n for n in starts if n > section), last + 1)
                        matching = [v["verse"] for v in chapter_verses if section <= v["verse"] < next_start]
                    except (RuntimeError, IndexError):
                        matching = []
                    if matching:
                        set_location(book, chapter, matching[0], matching[-1])
                        st.rerun()
                    else:
                        st.info("This section is unavailable in the selected translation.")
                st.html('<div class="rail-divider" role="presentation"></div>')
            if st.button("Study this passage", key="rail_deep_study", icon=":material/school:", width="stretch"):
                open_deep_study(reference, version)
                st.rerun()
            if st.button("Write a study note", key="rail_study_note", icon=":material/edit_note:", width="stretch"):
                _modules['scholar_ui'].open_notebook(reference, version)
                st.rerun()


    def render_reader_workspace():
        if not st.session_state.get("reader_sidebar_open", False):
            render_reader()
            return
        with st.container(key="reader_workspace"):
            reader, rail = st.columns([3, 1.2], gap="large", wrap=False, vertical_alignment="top")
            with reader:
                render_reader()
            with rail:
                render_reader_study_rail()


    def render_guided_study():
        pending_query = st.session_state.pop("study_pending", None)
        if pending_query:
            st.session_state.study["query"] = pending_query
        with st.form("study_form", border=True):
            query = st.text_input(
                "Topic or passage",
                value=st.session_state.study["query"],
                placeholder="forgiveness, or Romans 8:1-11",
            )
            selected_versions = st.multiselect(
                "Translations to compare",
                options=list(VERSIONS),
                default=st.session_state.selected_versions,
                format_func=lambda code: code.upper(),
            )
            submitted = st.form_submit_button("Study this", type="primary", icon=":material/search:", width="stretch")
        st.session_state.selected_versions = selected_versions or ["web"]

        if submitted or pending_query:
            if pending_query:
                query = pending_query
            st.session_state.study.update(
                query=query.strip(), result=None, passages=[], error=""
            )
            ref = parse_ref(query.strip())
            guide = find_guide(query.strip(), ref)
            looks_like_ref = re.search(r"\d+\s*[:–-]|^.*[A-Za-z]\s*\d+$", query.strip())
            if not ref and not guide and looks_like_ref:
                st.session_state.study["error"] = (
                    "Check the reference and try a format like John 3:16-21."
                )
            else:
                passage = ref["reference"] if ref else guide["passage"] if guide else None
                st.session_state.study.update(result=guide, ref=passage)
                if passage:
                    with st.spinner("Loading study passages…"):
                        for version in st.session_state.selected_versions:
                            try:
                                verses = fetch_verses(passage, version)
                                st.session_state.study["passages"].append({
                                    "version": version,
                                    "name": VERSIONS[version],
                                    "verses": verses,
                                })
                            except RuntimeError as error:
                                st.session_state.study["error"] += (
                                    f"{version.upper()}: {error} "
                                )
                elif not guide:
                    st.session_state.study["error"] = (
                        "Try a guided topic below, or enter a passage to compare translations."
                    )

        study = st.session_state.study
        if study.get("error"):
            st.warning(study["error"])
        result = study.get("result")
        passages = study.get("passages", [])
        if result:
            st.html('<div class="page-kicker">Guided study</div>')
            st.subheader(result["title"])
            if st.button(f"Read {result['passage']}", icon=":material/menu_book:", width="stretch"):
                parsed = parse_ref(result["passage"])
                set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"])
                st.rerun()
            study["deeper"] = st.toggle(
                "Go deeper", value=study["deeper"], key="study_deeper"
            )
            st.markdown("#### What it means, in simple words")
            st.write(result["meaning"])
            if study["deeper"]:
                st.markdown("#### Study notes")
                for item in result["notes"]:
                    st.markdown(f"- {item}")
            st.markdown(f"#### Lesson: {result['lesson']['title']}")
            st.write(result["lesson"]["body"])
            for item in result["lesson"]["apply"]:
                st.markdown(f"- {item}")
            st.markdown("#### Related scriptures")
            for related in result["related"]:
                with st.container(border=True):
                    st.markdown(f"**{related['ref']}**")
                    st.write(related["why"])
                    if st.button(f"Read {related['ref']}", key=f"related_{related['ref']}"):
                        parsed = parse_ref(related["ref"])
                        if parsed:
                            set_location(
                                parsed["book"], parsed["chapter"],
                                parsed["verse"], parsed["end"],
                            )
                            st.rerun()

        if passages:
            st.markdown("#### The passage in each version")
            ref = study.get("ref")
            if ref and st.button(f"Read {ref} in context"):
                parsed = parse_ref(ref)
                if parsed:
                    set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"])
                    st.rerun()
            by_verse = st.toggle(
                "Compare verse by verse", value=study["by_verse"], key="by_verse_toggle"
            )
            study["by_verse"] = by_verse
            if by_verse and len(passages) > 1:
                numbers = sorted({
                    verse["verse"] for passage in passages for verse in passage["verses"]
                })
                for number in numbers:
                    with st.container(border=True):
                        st.markdown(f"**Verse {number}**")
                        for passage in passages:
                            verse_text = next(
                                (v["text"].strip() for v in passage["verses"]
                                 if v["verse"] == number),
                                "Verse unavailable",
                            )
                            st.caption(passage["name"])
                            st.write(verse_text)
            else:
                for passage in passages:
                    with st.container(border=True):
                        st.markdown(f"**{passage['name']}**")
                        st.write(" ".join(v["text"].strip() for v in passage["verses"]))
            st.markdown("#### Questions for comparing translations")
            st.markdown(
                "- Which words differ? Do the differences change the main idea?\n"
                "- What do the verses before and after this passage add?"
            )

        if not result and not passages:
            st.subheader("Explore guided topics")
            topic_filter = st.text_input(
                "Filter topics", placeholder="Search topics…", key="guide_filter",
                label_visibility="collapsed", on_change=lambda: st.session_state.pop("guide_page", None),
            ).strip().lower()
            matches = [g for g in GUIDES if not topic_filter or topic_filter in
                       " ".join([g["title"], g["passage"], *g["aliases"]]).lower()]
            st.caption(f"{len(matches)} topics")
            if not matches:
                st.info("No matching topics. Try a different word.")
            else:
                # Keep the directory compact rather than drawing all 94 cards at once.
                pages = (len(matches) + 7) // 8
                page = st.selectbox("Topic page", range(1, pages + 1),
                                    key="guide_page", format_func=lambda n: f"Page {n} of {pages}") if pages > 1 else 1
                visible = matches[(page - 1) * 8:page * 8]
                for i in range(0, len(visible), 2):
                    for column, guide in zip(st.columns(2), visible[i:i + 2]):
                        with column.container(border=True):
                            st.markdown(f"**{guide['title']}**")
                            st.html(f'<div class="guide-reference">{html.escape(guide["passage"])}</div>')
                            if st.button("Open study", key=f"guide_{guide['title']}", icon=":material/arrow_forward:", width="stretch"):
                                st.session_state.study_pending = guide["title"]
                                st.session_state.active_view = "🔎 Study"
                                st.rerun()


    def open_deep_study(reference, version):
        st.session_state.deep_pending = {"reference": reference, "version": version}
        st.session_state.study_mode = "Deep study"
        st.session_state.study_mode_pending = "Deep study"
        st.session_state.active_view = "🔎 Study"


    @st.cache_data(ttl=3600, show_spinner=False)
    def cached_commentary(author, code, chapter):
        return study_resources.get_commentary(author, code, chapter)


    @st.cache_data(ttl=3600, show_spinner=False)
    def cached_cross_references(code, chapter):
        return study_resources.get_cross_references(code, chapter)


    def render_study():
        page_heading("Study", "Search Scripture, explore a topic or study a passage in depth.")
        pending = st.session_state.pop("study_mode_pending", None)
        if pending:
            st.session_state.study_mode_selector = pending
        elif "study_mode_selector" not in st.session_state:
            st.session_state.study_mode_selector = st.session_state.study_mode
        mode = st.segmented_control(
            "Study tool", ["Guided", "Search", "Deep study", "Compare", "Word study", "Explore"],
            key="study_mode_selector",
            required=True, label_visibility="collapsed", width="stretch", wrap=True,
        )
        st.session_state.study_mode = mode or "Guided"
        if mode == "Search":
            render_bible_search()
        elif mode == "Deep study":
            render_deep_study()
        elif mode == "Compare":
            render_compare = _modules['scholar_ui'].render_compare
            render_compare(parse_ref, BOOKS, VERSIONS, set_location, passage_reference())
        elif mode == "Word study":
            render_word_study = _modules['word_ui'].render_word_study
            render_word_study(parse_ref, BOOKS, VERSIONS, set_location, passage_reference())
        elif mode == "Explore":
            render_explorer = _modules['exploration_ui'].render_explorer
            render_explorer(parse_ref, BOOKS, VERSIONS, set_location)
        else:
            render_guided_study()


    def result_reference(code, chapter, verse=None, end=None):
        book = BOOKS[CODES.index(code)][0]
        return f"{book} {chapter}" + (f":{verse}" if verse is not None else "") + (f"-{end}" if end and end != verse else "")


    def render_bible_search():
        st.subheader("Search the Bible")
        st.caption("Find words, phrases or a reference in any of your five translations.")
        previous = st.session_state.search_result or {}
        scope_labels = ["Whole Bible", "Old Testament", "New Testament"] + list(CHAPTERS)
        with st.form("bible_search_form", border=True):
            query = st.text_input("Search Scripture", value=previous.get("query", ""),
                                  placeholder="faith, love one another, John 3:16", max_chars=180, key="bible_search_query")
            translation_col, scope_col = st.columns(2)
            version = translation_col.selectbox("Translation", list(VERSIONS), format_func=lambda value: f"{value.upper()} · {VERSIONS[value]}",
                                   index=list(VERSIONS).index(previous.get("version", st.session_state.version)), key="bible_search_version")
            scope = scope_col.selectbox("Search in", scope_labels,
                                 index=scope_labels.index(previous.get("scope", "Whole Bible")), key="bible_search_scope")
            mode = st.segmented_control("Match", ["All words", "Exact phrase"],
                                        default=previous.get("mode", "All words"), required=True,
                                        width="stretch", key="bible_search_match") or "All words"
            submitted = st.form_submit_button("Search Scripture", type="primary", icon=":material/search:", width="stretch")

        if submitted:
            query = query.strip()
            state = {"query": query, "version": version, "scope": scope, "mode": mode, "matches": [], "error": "", "reference": None}
            st.session_state.pop("bible_search_page", None)
            try:
                parsed = parse_ref(query)
                if parsed:
                    # Direct references are independent of the word search scope.
                    code = CODES[list(CHAPTERS).index(parsed["book"])]
                    state["reference"] = parsed["reference"]
                    verses = corpus.local_verses(version, code, parsed["chapter"], parsed["verse"], parsed["end"])
                    state["matches"] = [{"code": code, "chapter": parsed["chapter"], **v} for v in verses]
                    if not verses:
                        state["error"] = "This passage is not present in the selected translation. Check the verse numbers."
                elif any(c.isdigit() for c in query) and (":" in query or re.search(r"[A-Za-z]\s*\d+$", query)):
                    state["error"] = "Check the Bible reference, for example John 3:16 or Romans 8:1-11."
                else:
                    codes = CODES[:OT_COUNT] if scope == "Old Testament" else CODES[OT_COUNT:] if scope == "New Testament" else CODES if scope == "Whole Bible" else [CODES[list(CHAPTERS).index(scope)]]
                    with st.spinner("Searching Scripture…"):
                        state["matches"] = corpus.search_verses(version, query, mode, codes)
            except (ValueError, corpus.CorpusUnavailable) as error:
                state["error"] = str(error)
            st.session_state.search_result = state

        result = st.session_state.search_result
        if not result:
            st.info("Try “faith”, an exact phrase such as “love one another”, or a reference like Romans 8:28.")
            return
        if result["error"]:
            st.warning(result["error"])
            return
        matches = result["matches"]
        version = result["version"]
        if not matches:
            st.info("No matching verses. Try a different word, translation or search scope.")
            return
        if result["reference"]:
            st.subheader(result["reference"])
            st.caption(f"{len(matches)} verses · {VERSIONS[version]}")
            if st.button("Study this passage", key="search_deep_passage", icon=":material/school:", width="stretch"):
                open_deep_study(result["reference"], version)
                st.rerun()
        else:
            st.subheader(f"{len(matches):,} matching verses")
            st.caption(f"{VERSIONS[version]} · {result['scope']} · {result['mode']}")
        page_size = 10
        pages = (len(matches) + page_size - 1) // page_size
        page = int(st.number_input("Results page", min_value=1, max_value=pages, step=1, key="bible_search_page")) if pages > 1 else 1
        start = (page - 1) * page_size
        st.caption(f"Showing {start+1}–{min(start+page_size,len(matches))} of {len(matches):,}")
        for row in matches[start:start+page_size]:
            reference = result_reference(row["code"], row["chapter"], row["verse"])
            text = html.escape(row["text"]) if result["reference"] else corpus.highlighted_text(row["text"], result["query"])
            key = f"{version}_{row['code']}_{row['chapter']}_{row['verse']}"
            with st.container(border=True):
                st.html(f'<div class="saved-meta">{html.escape(reference)} · {version.upper()}</div><div class="saved-verse search-verse">{text}</div>')
                a, b = st.columns(2)
                if a.button("Read", key=f"search_read_{key}", icon=":material/menu_book:", width="stretch"):
                    set_location(BOOKS[CODES.index(row["code"])][0], row["chapter"], row["verse"], version=version)
                    st.rerun()
                if b.button("Study", key=f"search_deep_{key}", icon=":material/school:", width="stretch"):
                    open_deep_study(reference, version)
                    st.rerun()


    def render_deep_study():
        st.subheader("Deep study")
        st.caption("Read a passage in context, compare historical commentary and explore related Scriptures.")
        pending = st.session_state.pop("deep_pending", None)
        current = st.session_state.deep_result or {}
        if pending:
            st.session_state.deep_reference = pending["reference"]
            st.session_state.deep_version = pending["version"]
        else:
            if "deep_reference" not in st.session_state:
                st.session_state.deep_reference = current.get("reference", passage_reference())
            if "deep_version" not in st.session_state:
                st.session_state.deep_version = current.get("version", st.session_state.version)
        with st.form("deep_study_form", border=True):
            reference = st.text_input("Bible reference",
                                      placeholder="John 3:16 or Romans 8:1-11", key="deep_reference", max_chars=100)
            version = st.selectbox("Translation", list(VERSIONS), format_func=lambda value: f"{value.upper()} · {VERSIONS[value]}",
                                   key="deep_version")
            submitted = st.form_submit_button("Explore passage", type="primary", icon=":material/school:", width="stretch")
        if submitted or pending:
            parsed = parse_ref(reference)
            state = {"reference": reference.strip(), "version": version, "error": "", "parsed": parsed, "verses": []}
            st.session_state.pop("deep_anchor", None)
            if not parsed:
                state["error"] = "Enter a valid chapter, verse or verse range, such as John 3:16."
            else:
                try:
                    state["verses"] = fetch_verses(parsed["reference"], version)
                except RuntimeError as error:
                    state["error"] = str(error)
            st.session_state.deep_result = state

        state = st.session_state.deep_result
        if not state:
            st.info("Choose a passage above. You can also open Deep study from a search result or the reader's verse tools.")
            return
        if state["error"]:
            st.warning(state["error"])
            return
        parsed, version, verses = state["parsed"], state["version"], state["verses"]
        code = CODES[list(CHAPTERS).index(parsed["book"])]
        chapter = parsed["chapter"]
        ref = parsed["reference"]
        st.subheader(ref)
        st.caption(VERSIONS[version])
        with st.container(border=True):
            for v in verses:
                st.html(f'<div class="deep-passage"><span class="verse-number">{v["verse"]}</span> {html.escape(v["text"])}</div>')
        if st.button("Read in context", key="deep_read", icon=":material/menu_book:", width="stretch"):
            set_location(parsed["book"], chapter, parsed["verse"], parsed["end"], full_chapter=True, version=version)
            st.rerun()

        options = [v["verse"] for v in verses]
        anchor = st.selectbox("Focus verse", options, format_func=lambda number: f"{parsed['book']} {chapter}:{number}", key="deep_anchor")
        if st.button("Memorize focus verse", key="deep_memorize", icon=":material/psychology:", width="stretch"):
            memorize_reference(f"{parsed['book']} {chapter}:{anchor}", version)
        a, b = st.columns(2, wrap=False)
        if a.button("Word study", key="deep_word_study", icon=":material/translate:", width="stretch"):
            open_words = _modules['scholar_ui'].open_words
            open_words(f"{parsed['book']} {chapter}:{anchor}")
            st.rerun()
        if b.button("Add study note", key="deep_notebook", icon=":material/edit_note:", width="stretch"):
            open_notebook = _modules['scholar_ui'].open_notebook
            open_notebook(ref, version)
            st.rerun()
        context_title, context_body = BOOK_CONTEXT[code]
        section = st.segmented_control("Study section", ["Context", "Commentary", "Cross-refs", "Reflect"],
                                       default="Context", key="deep_section", required=True, label_visibility="collapsed", width="stretch")
        if section == "Context":
            st.markdown("### Book and historical setting")
            with st.container(border=True):
                st.markdown(f"**{context_title}**")
                st.write(context_body)
            try:
                context_verses = fetch_verses(f"{parsed['book']} {chapter}", version)
                nearby = [v for v in context_verses if abs(v["verse"] - anchor) <= 2]
                st.markdown("### Surrounding verses")
                with st.container(border=True):
                    for v in nearby:
                        style = " focus-verse" if v["verse"] == anchor else ""
                        st.html(f'<div class="deep-passage{style}"><span class="verse-number">{v["verse"]}</span> {html.escape(v["text"])}</div>')
                titles = fetch_titles(CODES.index(code), chapter)
                if titles:
                    st.markdown("### Chapter outline")
                    for number, title in sorted(titles.items()):
                        st.write(f"{number} · {title}")
                    st.caption("Section headings: Berean Standard Bible. Headings are editorial aids, not Scripture.")
            except RuntimeError:
                st.info("Surrounding verses could not be loaded.")
            guide = find_guide(ref, parsed)
            if guide:
                st.markdown("### Guided reflection")
                st.write(guide["meaning"])
        elif section == "Commentary":
            render_deep_commentary(code, chapter, anchor)
        elif section == "Cross-refs":
            render_deep_crossrefs(code, chapter, anchor, version)
        else:
            st.markdown("### Observe · Interpret · Apply")
            st.write("These prompts are starting points for your own reflection, rather than a definitive interpretation.")
            st.markdown(
                "- **Observe:** Who is speaking, to whom, and what is happening? Which words or ideas repeat?\n"
                "- **Interpret:** How does this verse fit the surrounding passage and book? What was being communicated to its original audience?\n"
                "- **Apply:** What belief, choice or habit might this passage invite you to examine? What is one practical step you can take?\n"
                "- **Pray:** How could you respond to this passage in prayer?"
            )
            selected = next(v for v in verses if v["verse"] == anchor)
            key = mark_key(parsed["book"], chapter, version, anchor)
            mark = st.session_state.marks.get(key, {})
            note = st.text_area("My reflection", value=mark.get("note") or "",
                                key=f"deep_note_{key}", placeholder="Write your thoughts about this verse…")
            if st.button("Save reflection to verse notes", type="primary", key=f"deep_save_{key}", width="stretch"):
                updated = dict(mark)
                updated["text"] = selected["text"]
                updated["note"] = note.strip() or None
                if updated.get("note") or updated.get("color"):
                    st.session_state.marks[key] = updated
                else:
                    st.session_state.marks.pop(key, None)
                persist_app_state()
                st.success("Reflection saved to Saved verses.")


    def render_deep_commentary(code, chapter, anchor):
        st.markdown("### Historical Bible commentary")
        author = st.selectbox("Commentary source", list(study_resources.COMMENTARIES), format_func=lambda key: study_resources.COMMENTARIES[key], key="deep_commentary")
        st.caption("These historical Christian commentaries represent their authors' interpretations, not the Bible text or a neutral historical consensus.")
        try:
            with st.spinner("Loading commentary…"):
                resource = cached_commentary(author, code, chapter)
        except RuntimeError as error:
            st.warning(str(error))
            if st.button("Retry commentary", key="retry_commentary"):
                st.rerun()
            return
        name = study_resources.COMMENTARIES[author]
        if resource["intro"]:
            with st.expander("Chapter introduction", expanded=True):
                st.html(f'<div class="study-commentary">{html.escape(resource["intro"])}</div>')
        note, exact = study_resources.commentary_for_verse(resource["notes"], anchor)
        if note:
            label = f"Note on verse {anchor}" if exact else f"Nearest preceding commentary entry (starts at verse {note['verse']})"
            st.markdown(f"**{label}**")
            if not exact:
                st.caption("This source may group verses; the note may not discuss the selected verse directly.")
            st.html(f'<div class="study-commentary">{html.escape(note["text"])}</div>')
        elif not resource["intro"]:
            st.info("No commentary entry for this verse in this source. Try another commentary.")
        st.caption(f"Source: {name} · Free Use Bible API · Public domain")


    def render_deep_crossrefs(code, chapter, anchor, version):
        st.markdown("### Related Scriptures")
        st.caption(f"Cross-references for {result_reference(code, chapter, anchor)}. Compare each passage in its own context.")
        try:
            with st.spinner("Loading cross-references…"):
                refs = cached_cross_references(code, chapter).get(anchor, [])
        except RuntimeError as error:
            st.warning(str(error))
            if st.button("Retry cross-references", key="retry_crossrefs"):
                st.rerun()
            return
        valid, seen = [], set()
        for item in refs:
            target_code, target_chapter, target_verse = item["book"], item["chapter"], item["verse"]
            end = item.get("endVerse")
            if target_code not in CODES or target_chapter > BOOKS[CODES.index(target_code)][1]:
                continue
            if type(end) is not int or end < target_verse:
                end = None
            key = (target_code, target_chapter, target_verse, end)
            if key not in seen:
                seen.add(key)
                valid.append(key)
        if not valid:
            st.info("No cross-references were returned for this verse.")
        else:
            shown = st.selectbox("Display", [5, 10, 20], index=1, format_func=lambda v: f"Up to {v} references", key="crossref_limit")
            for c, ch, n, end in valid[:shown]:
                reference = result_reference(c, ch, n, end)
                with st.container(border=True):
                    st.markdown(f"**{reference}**")
                    try:
                        local = corpus.local_verses(version, c, ch, n, end)
                        preview = " ".join(v["text"] for v in local)
                        if preview:
                            st.html(f'<div class="saved-verse">{html.escape(preview)}</div>')
                    except corpus.CorpusUnavailable:
                        pass
                    a, b = st.columns(2)
                    suffix = f"{c}_{ch}_{n}_{end}"
                    if a.button("Read", key=f"cross_read_{suffix}", width="stretch", icon=":material/menu_book:"):
                        set_location(BOOKS[CODES.index(c)][0], ch, n, end, version=version)
                        st.rerun()
                    if b.button("Study", key=f"cross_deep_{suffix}", width="stretch", icon=":material/school:"):
                        open_deep_study(reference, version)
                        st.rerun()
        st.caption("Cross-reference data: [OpenBible.info](https://www.openbible.info/labs/cross-references/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · formatted by Free Use Bible API.")


    def render_saved():
        page_heading("Study library", "Revisit your highlights, personal notes and study notebook.")
        pending = st.session_state.pop("saved_mode_pending", None)
        if pending:
            st.session_state.saved_mode = pending
        elif "saved_mode" not in st.session_state:
            st.session_state.saved_mode = st.session_state.get("saved_mode_last", "Saved verses")
        mode = st.segmented_control("Library tools", ["Saved verses", "Notebook", "Backups"], key="saved_mode",
                                    required=True, label_visibility="collapsed", width="stretch")
        st.session_state.saved_mode_last = mode
        if mode == "Backups":
            render_backup_manager = _modules['backup_ui'].render_backup_manager
            render_backup_manager()
            return
        render_storage_info = _modules['storage_ui'].render_storage_info
        render_storage_info()
        if mode == "Notebook":
            render_notebook = _modules['scholar_ui'].render_notebook
            render_notebook(parse_ref, BOOKS, VERSIONS, set_location)
            return
        marks = st.session_state.marks
        if not marks:
            with st.container(border=True):
                st.markdown("### Your library is empty")
                st.write("Highlight a verse or write a note while reading Scripture.")
                if st.button("Return to Scripture", type="primary", icon=":material/menu_book:", width="stretch"):
                    st.session_state.active_view = "📖 Read"
                    st.rerun()
            return

        with st.container(key="saved_summary"):
            st.caption(f"{len(marks)} saved verses · {sum(bool(m.get('note')) for m in marks.values())} notes")
            query = st.text_input("Search saved verses", placeholder="Search a reference, verse or note…", key="saved_search").strip().lower()
            kind = st.segmented_control("Filter saved verses", ["All", "Highlights", "Notes"],
                                        default="All", required=True, key="saved_filter", width="stretch")

        def canonical_order(item):
            book, chapter, version, verse = item[0].split("|")
            return list(CHAPTERS).index(book), int(chapter), int(verse), version

        visible = [
            (key, mark) for key, mark in sorted(marks.items(), key=canonical_order)
            if (not query or query in " ".join([key.replace("|", " "), str(mark.get("text", "")), str(mark.get("note") or "")]).lower()
                or query in f"{key.split('|')[0]} {key.split('|')[1]}:{key.split('|')[3]}".lower())
            and (kind != "Highlights" or bool(mark.get("color")))
            and (kind != "Notes" or bool(mark.get("note")))
        ]
        if not visible:
            st.info("No saved verses match those filters.")
        for key, mark in visible:
            book, chapter, version, verse = key.split("|")
            with st.container(border=True):
                title = f"{book} {chapter}:{verse} · {VERSIONS.get(version, version)}"
                text = html.escape(mark.get("text", "") or "")
                color = THEME_PALETTES[st.session_state.theme]["highlights"].get(mark.get("color"))
                style = f' style="border-left:3px solid {color}; padding-left:.65rem"' if color else ""
                st.html(f'<div class="saved-meta">{html.escape(title)}</div><div class="saved-verse"{style}>{text}</div>')
                if mark.get("note"):
                    st.html(f'<div class="saved-note">{html.escape(mark["note"])}</div>')
                a, b = st.columns(2, wrap=False)
                if a.button("Open verse", key=f"saved_{key}", icon=":material/arrow_forward:", width="stretch"):
                    set_location(book, int(chapter), int(verse), version=version)
                    st.rerun()
                if b.button("Memorize", key=f"saved_memory_{key}", icon=":material/psychology:", width="stretch"):
                    memorize_reference(f"{book} {chapter}:{verse}", version)


    def render_plan():
        page_heading("Reading plans", "Build a steady rhythm of Scripture reading.")
        _mode = _modules['growth_ui']._mode
        render_personal_plans = _modules['growth_ui'].render_personal_plans
        mode = _mode("personal_plan_mode", "Reading plan type", ["Guided", "Personal"], "Guided")
        if mode == "Personal":
            render_personal_plans(BOOKS, set_location)
            return
        plan_ids = list(STUDY_PLANS)
        active = st.selectbox(
            "Choose a study plan",
            options=plan_ids,
            index=plan_ids.index(st.session_state.activePlan)
            if st.session_state.activePlan in plan_ids else 0,
            format_func=lambda plan_id: STUDY_PLANS[plan_id]["title"],
        )
        if active != st.session_state.activePlan:
            st.session_state.plan_day = None
            st.session_state.section_keywords = None
            st.session_state.focus = None
            st.session_state.end = None
            st.session_state.full_chapter = False
        st.session_state.activePlan = active
        plan = STUDY_PLANS[active]
        readings = plan["readings"]
        done = st.session_state.planDone.setdefault(active, [])
        # Keep the progress display below up-to-date as checkboxes change.
        with st.container(key="reading_plan_summary"):
            st.subheader(plan["title"])
            st.caption(plan["description"])
            progress_metric = st.empty()
            progress_bar = st.empty()
            next_day = next((i for i in range(len(readings)) if i not in done), None)
            if next_day is not None:
                resume = st.button(f"Continue · Day {next_day + 1}", type="primary",
                                   icon=":material/arrow_forward:", width="stretch")
            else:
                st.success("Plan complete!")
                resume = False
        st.caption("A matching heading opens a focused section; otherwise the whole chapter opens.")
        excluded = {"a", "an", "and", "as", "by", "day", "days", "for", "from",
                    "in", "of", "on", "the", "through", "to", "with"}
        focus_words = {
            re.sub(r"[^a-z0-9]", "", word)
            for word in re.findall(
                r"[a-z0-9]+",
                f"{active} {plan['title']} {plan['description']}".lower(),
            )
            if word not in excluded and len(word) > 2
        }
        if resume and next_day is not None:
            book, chapter = readings[next_day]
            set_location(book, chapter, section_keywords=sorted(focus_words), plan_day=next_day)
            persist_app_state()
            st.rerun()
        st.subheader("Daily readings")
        for day, (book, chapter) in enumerate(readings):
            with st.container(border=True):
                st.html(f'<div class="plan-day">Day {day + 1}</div>')
                left, right = st.columns([3, 2], vertical_alignment="center")
                checked = left.checkbox(
                    f"{book} {chapter}", value=day in done, key=f"plan_{active}_{day}",
                    on_change=update_plan_completion, args=(active, day),
                )
                if right.button("Read", key=f"read_plan_{active}_{day}", icon=":material/menu_book:", width="stretch"):
                    set_location(book, chapter, section_keywords=sorted(focus_words), plan_day=day)
                    persist_app_state()
                    st.rerun()
        progress_metric.html(f'<div class="progress-metric">{len(done)} of {len(readings)} days</div>')
        progress_bar.progress(len(done) / len(readings), text=f"{round(100 * len(done) / len(readings))}% complete")
        persist_app_state()


    def update_plan_completion(plan_id, day):
        done = st.session_state.planDone.setdefault(plan_id, [])
        checked = st.session_state[f"plan_{plan_id}_{day}"]
        if checked and day not in done:
            done.append(day)
        elif not checked and day in done:
            done.remove(day)
        persist_app_state()


    def chapter_navigation_disabled():
        if st.session_state.get("personal_reading") is not None:
            current_personal_reading = _modules['growth_ui'].current_personal_reading
            try:
                current, rows = current_personal_reading()
                if current is not None:
                    return current["position"] == 0, current["position"] >= len(rows)-1
            except (sqlite3.Error, OSError):
                st.session_state.pop("personal_reading", None)
        plan_day = st.session_state.plan_day
        if plan_day is not None:
            readings = STUDY_PLANS[st.session_state.activePlan]["readings"]
            return plan_day <= 0, plan_day >= len(readings) - 1

        book_index = st.session_state.loc["book"]
        chapter = st.session_state.loc["chapter"]
        return (
            book_index == 0 and chapter == 1,
            book_index == len(BOOKS) - 1 and chapter == BOOKS[book_index][1],
        )


    def render_bottom_navigation():
        nav_options = {
            "📖 Read": ":material/menu_book: Read",
            "🔎 Study": ":material/search: Study",
            "☀️ Daily": ":material/today: Daily",
            "🔖 Saved": ":material/bookmark: Saved",
            "✅ Plan": ":material/checklist: Plan",
            "🧠 Memory": ":material/psychology: Memory",
        }
        if st.session_state.nav_widget not in nav_options:
            st.session_state.nav_widget = "📖 Read"

        with st.bottom:
            with st.container(key="bottom_navigation_bar", gap="small"):
                if st.session_state.nav_widget == "📖 Read":
                    previous_disabled, next_disabled = chapter_navigation_disabled()
                    previous, next_chapter = st.columns(2, gap="small", wrap=False)
                    if previous.button(
                        "Previous",
                        icon=":material/chevron_left:",
                        key="bottom_previous",
                        width="stretch",
                        disabled=previous_disabled,
                    ):
                        change_chapter(-1)
                        st.rerun()
                    if next_chapter.button(
                        "Next",
                        icon=":material/chevron_right:",
                        key="bottom_next",
                        width="stretch",
                        disabled=next_disabled,
                    ):
                        change_chapter(1)
                        st.rerun()

                selected_view = st.segmented_control(
                    "Navigate",
                    options=list(nav_options),
                    format_func=lambda view: nav_options[view],
                    key="nav_widget",
                    required=True,
                    label_visibility="collapsed",
                    width="stretch",
                    wrap=False,
                )
        return selected_view or st.session_state.nav_widget


    def toggle_theme():
        st.session_state.theme = (
            "light" if st.session_state.theme in ("dark", "contrast") else "dark"
        )
        persist_app_state()


    def memorize_reference(reference, version):
        queue_memory_card = _modules['growth_ui'].queue_memory_card
        queue_memory_card(reference, version, parse_ref, BOOKS)


    def main(public=True):
        st.set_page_config(page_title="Bible Study", page_icon="📖", layout="wide", initial_sidebar_state="collapsed")
        if public:
            start_guest_session = _modules['session_runtime'].start_guest_session
            try:
                start_guest_session()
            except (OSError, RuntimeError):
                st.error("Could not create a private guest session. Please reconnect.")
                return
        else:
            ensure_storage_ready = _modules['storage_ui'].ensure_storage_ready
            if not ensure_storage_ready():
                return
        init_state()
        if st.session_state.active_view:
            st.session_state.nav_widget = st.session_state.active_view
            st.session_state.active_view = None
        render_theme()
        render_header()
        if st.session_state.pop("storage_migrated", False):
            st.success("Your existing Bible data was copied into permanent storage. Future updates will use it automatically.")
        nav = render_bottom_navigation()
        if nav == "📖 Read":
            render_reader_workspace()
        elif nav == "🔎 Study":
            render_study()
        elif nav == "☀️ Daily":
            # Import only on use so the standalone test harness can stub Streamlit.
            render_daily = _modules['daily_ui'].render_daily
            render_daily(page_heading, parse_ref, fetch_verses, set_location, open_deep_study,
                         mark_key, persist_app_state, VERSIONS, memorize_reference)
        elif nav == "🧠 Memory":
            render_memory = _modules['growth_ui'].render_memory
            render_memory(page_heading, parse_ref, BOOKS, VERSIONS, set_location)
        elif nav == "🔖 Saved":
            render_saved()
        else:
            render_plan()
        persist_app_state()

    return SimpleNamespace(**{k: v for k,v in locals().items() if k not in ('_modules', '_asset_root')})

# ---------------------------------------------------------------------------
# STARTUP — verify resources and build the sections once per server process.
# ---------------------------------------------------------------------------
def _build_runtime():
    archive = Path(__file__).resolve().with_name("bible_data.zip")
    if not archive.is_file():
        raise RuntimeError("The bundled bible_data.zip is missing. Upload it beside app.py.")
    with archive.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    if checksum != _BUNDLE_SHA256:
        raise RuntimeError("The Bible data package failed its integrity check. Restore the original bible_data.zip.")
    owner = TemporaryDirectory(prefix="bible_public_resources_")
    root = Path(owner.name)
    try:
        with zipfile.ZipFile(archive) as bundle:
            entries = bundle.infolist()
            if set(bundle.namelist()) != set(_BUNDLE_FILES) or len(entries) != len(_BUNDLE_FILES):
                raise RuntimeError("Unexpected Bible data archive entries.")
            if sum(item.file_size for item in entries) > 32 * 1024 * 1024:
                raise RuntimeError("The Bible data archive exceeds its expected size.")
            # Every member was checked against the fixed, trusted manifest.
            bundle.extractall(root)
        modules = {}
        modules['session_runtime'] = _section_session_runtime(modules, root)
        modules['persistent_store'] = _section_persistent_store(modules, root)
        modules['bible_content'] = _section_bible_content(modules, root)
        modules['bible_catalog'] = _section_bible_catalog(modules, root)
        modules['book_context'] = _section_book_context(modules, root)
        modules['reference_logic'] = _section_reference_logic(modules, root)
        modules['reading_preferences'] = _section_reading_preferences(modules, root)
        modules['study_resources'] = _section_study_resources(modules, root)
        modules['daily_devotions'] = _section_daily_devotions(modules, root)
        modules['daily_store'] = _section_daily_store(modules, root)
        modules['growth_logic'] = _section_growth_logic(modules, root)
        modules['growth_store'] = _section_growth_store(modules, root)
        modules['notebook_store'] = _section_notebook_store(modules, root)
        modules['scholar_logic'] = _section_scholar_logic(modules, root)
        modules['scholar_ui'] = _section_scholar_ui(modules, root)
        modules['daily_ui'] = _section_daily_ui(modules, root)
        modules['growth_ui'] = _section_growth_ui(modules, root)
        modules['word_study'] = _section_word_study(modules, root)
        modules['word_ui'] = _section_word_ui(modules, root)
        modules['build_exploration_data'] = _section_build_exploration_data(modules, root)
        modules['exploration_logic'] = _section_exploration_logic(modules, root)
        modules['exploration_ui'] = _section_exploration_ui(modules, root)
        modules['narration'] = _section_narration(modules, root)
        modules['narration_ui'] = _section_narration_ui(modules, root)
        modules['storage_migration'] = _section_storage_migration(modules, root)
        modules['storage_ui'] = _section_storage_ui(modules, root)
        modules['backup_store'] = _section_backup_store(modules, root)
        modules['backup_ui'] = _section_backup_ui(modules, root)
        modules['bible_app_streamlit'] = _section_bible_app_streamlit(modules, root)

        # The resource owner keeps the public files available for the lifetime
        # of the cached runtime. There is no cached personal or guest data.
        return SimpleNamespace(modules=modules, resources=owner)
    except BaseException:
        owner.cleanup()
        raise


@st.cache_resource(show_spinner="Preparing Bible study resources…", max_entries=1)
def _runtime(source_revision):
    return _build_runtime()


def run():
    try:
        with Path(__file__).open("rb") as source:
            source_revision = hashlib.file_digest(source, "sha256").hexdigest()
        runtime = _runtime(source_revision)
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile):
        st.error("Bible Study could not load its bundled resources. Verify that the original bible_data.zip is beside app.py.")
        return
    runtime.modules["bible_app_streamlit"].main(public=True)


if __name__ == "__main__":
    run()
