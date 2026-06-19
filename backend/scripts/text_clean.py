"""
Limpieza de texto para NUBES de palabras y tokenización de BM25 (pipeline OpenJ9).

NO se usa para el embedding: el encoder (MiniLM) es robusto al ruido y la limpieza
agresiva degrada la representación (hallazgo del benchmark de triager-omega). Aquí
solo limpiamos lo que es frecuencia de tokens (nubes, c-TF-IDF) y lo que alimenta
BM25 (señal léxica de las aristas), donde el ruido sí estorba.

  tokens(text)     -> lista de términos limpios (sin stopwords genéricas+dominio,
                      sin stack traces/hashes/gibberish, plural→singular ligero).
  clean_join(text) -> tokens() unidos en string (para TfidfVectorizer).
"""
import re

try:
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    _ENGLISH = set(ENGLISH_STOP_WORDS)
except Exception:  # pragma: no cover
    _ENGLISH = set()

# Dominio OpenJ9 / GitHub / CI: ruido frecuente que no aporta tema.
DOMAIN_STOP = {
    # web / markup
    "http", "https", "www", "com", "org", "net", "html", "url", "href",
    "github", "eclipse", "ibm", "adoptium", "openjdk", "openj", "oracle",
    # genérico de bug trackers
    "bug", "bugs", "issue", "issues", "fix", "fixed", "fixes", "pr", "prs",
    "comment", "comments", "reply", "wrote", "report", "reported", "please",
    "thanks", "thank", "hello", "note", "noted", "via", "able", "want",
    # CI / build / test (lo que pidió el usuario)
    "test", "tests", "testing", "tested", "testcase", "testcases", "grinder",
    "jenkins", "build", "builds", "building", "rerun", "reran", "job",
    "jobs", "pipeline", "log", "logs", "output", "console", "run", "running",
    "pass", "passed", "passing", "fail", "failed", "failing", "failure",
    # plataforma / lenguaje (demasiado generales en este repo)
    "java", "jdk", "jvm", "jit", "openj9", "semeru", "class", "method",
    "code", "file", "files", "line", "lines", "version", "release", "releases",
    "use", "used", "using", "uses", "like", "also", "would", "could", "should",
    "need", "needs", "needed", "make", "makes", "made", "add", "added", "adds",
    "get", "got", "set", "new", "old", "one", "two", "way", "ways", "thing",
    "comp", "component", "components", "label", "labels", "move", "moved",
    # genéricas de bug reports (bajo aporte temático)
    "does", "done", "doesn", "didn", "info", "change", "changes", "changed",
    "following", "follow", "follows", "result", "results", "current", "currently",
    "expected", "actual", "found", "since", "support", "supported", "work",
    "works", "working", "captured", "capture", "optional", "rebuild", "internal",
    "target", "link", "links", "case", "cases", "value", "values", "name", "names",
    "happen", "happens", "happening", "still", "even", "much", "many", "must",
}
STOP = _ENGLISH | DOMAIN_STOP

_VOWELS = set("aeiou")

# --- patrones de ruido ------------------------------------------------------
_URL = re.compile(r"https?://\S+|www\.\S+")
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_PATH = re.compile(r"\S*[/\\]\S+|\b\S+\.(?:java|cpp|c|h|hpp|js|jsx|ts|py|xml|html|json|log|rs|cc|mm|so|dll|class|jar)\b")
_HEX = re.compile(r"\b(?:0x)?[0-9a-fA-F]{5,}\b")
_QUALIFIED = re.compile(r"\b(?:[A-Za-z_][A-Za-z0-9_]*\.){2,}[A-Za-z_][A-Za-z0-9_$]*")  # com.ibm.x.Y
_CODEFENCE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`]*`")

# líneas que son stack trace / log / dump / código / cita
_LINE_NOISE = re.compile(
    r"^\s*("
    r">"                                  # cita
    r"|at\s+\S+\("                        # at com.x.Y.method(
    r"|caused by:"                        # cadena de excepción
    r"|\.\.\.\s*\d+\s+more"               # ... 12 more
    r"|exception in thread"
    r"|[\w.$]+(exception|error)\b"        # java.lang.NullPointerException: ...
    r"|#\d+\s"                            # #0 frame nativo
    r"|0x[0-9a-f]+"                       # direcciones
    r"|[a-z]+\.[a-z]+:\d+"               # file.ext:123
    r"|\d{2}:\d{2}:\d{2}"               # timestamps
    r"|(debug|info|warn|warning|error|trace|fatal)\b"
    r"|[-=|+*]{3,}"                       # separadores ascii / tablas
    r")",
    re.IGNORECASE,
)


def _line_is_noise(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if _LINE_NOISE.match(s):
        return True
    nonalpha = sum(1 for c in s if not (c.isalpha() or c.isspace()))
    return nonalpha / max(len(s), 1) > 0.40  # línea "no-prosa" (volcados, json, tablas)


def strip_noise(text: str) -> str:
    """Quita stack traces/código/logs/URLs/paths/hex; conserva la prosa."""
    if not isinstance(text, str) or not text:
        return ""
    text = _CODEFENCE.sub(" ", text)
    text = _INLINE_CODE.sub(" ", text)
    text = "\n".join(ln for ln in text.splitlines() if not _line_is_noise(ln))
    text = _URL.sub(" ", text)
    text = _EMAIL.sub(" ", text)
    text = _QUALIFIED.sub(" ", text)
    text = _PATH.sub(" ", text)
    text = _HEX.sub(" ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _depluralize(t: str) -> str:
    """Plural→singular muy ligero (test/tests, thread/threads)."""
    if len(t) >= 5 and t.endswith("s") and not t.endswith(("ss", "us", "is", "as")):
        return t[:-1]
    return t


def tokens(text: str) -> list[str]:
    """Términos limpios para nubes / c-TF-IDF / BM25 (sin stopwords ni gibberish)."""
    text = strip_noise(text).lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    out = []
    for t in text.split():
        if len(t) < 4 or len(t) > 18:          # cortas o identificadores larguísimos
            continue
        if not (set(t) & _VOWELS):             # gibberish/hex sin vocales
            continue
        t = _depluralize(t)
        if len(t) < 4 or t in STOP:
            continue
        out.append(t)
    return out


def clean_join(text: str) -> str:
    return " ".join(tokens(text))
