import sqlite3
from datetime import datetime
from math import exp
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/report", tags=["bugs"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]

# Recomendación de triaje (Interaction-Based Ranker, versión demo)
NOBODY = {"nobody@mozilla.org", "nobody", ""}
DECAY_LAMBDA = 0.5  # decaimiento temporal por año (e^-λt)


def _parse_day(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _has_col(db: sqlite3.Connection, table: str, col: str) -> bool:
    return any(r["name"] == col for r in db.execute(f"PRAGMA table_info({table})").fetchall())


class BugDetail(BaseModel):
    bug_id: int
    summary: str
    product: str | None
    component: str | None
    priority: str | None
    severity: str | None
    status: str | None
    resolution: str | None
    cluster_id: int
    x: float
    y: float
    version: str | None = None
    creation_time: str | None = None
    last_change_time: str | None = None
    type: str | None = None
    keywords: str | None = None
    comment_count: int | None = None
    creator: str | None = None
    assigned_to: str | None = None
    description: str | None = None
    # Señales de GitHub (tabla bug_extra; None en datasets sin ellas, p.ej. Mozilla)
    author_assoc: str | None = None   # rol del reporter: MEMBER / CONTRIBUTOR / NONE
    closer: str | None = None         # quién cerró el issue (ground truth)
    state_reason: str | None = None   # completed / not_planned / reopened / duplicate
    ttr_days: float | None = None     # tiempo de resolución (días)
    reactions: int | None = None      # reacciones al issue
    milestone: str | None = None
    assignees: list[str] = []         # asignados múltiples (issue_assignees)


class BugNeighbor(BaseModel):
    bug_id: int
    summary: str
    similarity: float


class BugComment(BaseModel):
    id: int
    creator: str | None
    time: str | None
    text: str | None
    role: str | None = None       # author_assoc en GitHub: MEMBER / CONTRIBUTOR / NONE...
    reactions: int | None = None  # nº de reacciones (👍 etc.) al comentario


class TimelineEvent(BaseModel):
    ts: str
    kind: str               # opened/assigned/unassigned/reopened/closed/labeled/unlabeled
    actor: str | None       # quién ejecutó la acción
    subject: str | None     # a quién se (des)asignó (assigned/unassigned)
    detail: str | None      # label_name (labeled/unlabeled) o commit (closed)


class TfidfTerm(BaseModel):
    term: str
    weight: float


class RecEvidence(BaseModel):
    bug_id: int
    summary: str
    similarity: float
    last_change_time: str | None


class RecommendedDev(BaseModel):
    developer: str
    score: float       # normalizado 0..1 (para las barras)
    raw_score: float   # score crudo (Σ similitud · decaimiento)
    fixed_count: int   # nº de bugs similares FIXED que resolvió
    evidence: list[RecEvidence]


class ActualCloser(BaseModel):
    """Cerrador real de una incidencia ya cerrada, para el contraste retrospectivo.

    Es un dato de auditoría, NO una recomendación: va aparte de `candidates`
    (que es el ranking s_d puro) para no mezclar la predicción con el ground truth.
    """
    developer: str
    rank: int | None       # posición 1-based en el ranking s_d completo; None si sin evidencia
    in_top_k: bool         # ¿aparece entre los k candidatos recomendados?
    cluster_share: float   # cuota de cierres del cerrador en el cluster (capacidad en el tópico)
    cluster_closed: int    # nº de cierres del cerrador en el cluster


class BaselineDev(BaseModel):
    """Un nombre de la línea base fija: frecuencia de cierres, sin leer el texto."""
    developer: str
    closed: int          # nº de cierres en todo el corpus
    share: float         # cuota sobre los cierres con cerrador conocido
    also_in_model: bool  # ¿aparece también en el top-k del modelo?


class BaselineContrast(BaseModel):
    """Ranking que propondría la sola concentración del trabajo.

    Es FIJO: idéntico para cualquier incidencia, porque ignora su contenido. Se
    reporta junto al ranking s_d para que el analista vea cuánto del acierto del
    modelo es señal semántica y cuánto es el reparto del trabajo que el corpus ya
    traía. Es el resultado de D4 llevado al caso concreto.
    """
    developers: list[BaselineDev]
    total_closes: int  # cierres con cerrador conocido en todo el corpus
    overlap: int       # cuántos nombres comparten la línea base y el modelo en el top-k
    closer_rank: int | None = None  # posición del cerrador real en la línea base


class TriageRecommendation(BaseModel):
    bug_id: int
    considered: int    # nº de bugs similares FIXED con assignee
    candidates: list[RecommendedDev]
    actual_closer: ActualCloser | None = None  # contraste (solo incidencias cerradas)
    baseline: BaselineContrast | None = None   # línea base fija (D4)


@router.get("/{bug_id}", response_model=BugDetail)
def get_bug(bug_id: int, db: DB):
    row = db.execute(
        "SELECT bug_id, summary, product, component, priority, severity, status, resolution, "
        "cluster_id, x, y, version, creation_time, last_change_time, type, keywords, "
        "comment_count, creator, assigned_to, description "
        "FROM bugs WHERE bug_id = ?",
        (bug_id,),
    ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Bug not found")

    result = dict(row)
    # Enriquecer con las señales de GitHub si el dataset las trae (aditivo)
    if _has_table(db, "bug_extra"):
        er = db.execute(
            "SELECT author_assoc, closer, state_reason, ttr_days, reactions, milestone "
            "FROM bug_extra WHERE bug_id = ?",
            (bug_id,),
        ).fetchone()
        if er is not None:
            result.update(dict(er))
    if _has_table(db, "issue_assignees"):
        result["assignees"] = [
            r["login"]
            for r in db.execute(
                "SELECT login FROM issue_assignees WHERE bug_id = ?", (bug_id,)
            ).fetchall()
        ]
    return result


@router.get("/{bug_id}/comments", response_model=list[BugComment])
def get_comments(bug_id: int, db: DB):
    # Datasets sin tabla de comentarios → lista vacía
    if not _has_table(db, "comments"):
        return []
    # role/reactions solo existen en el export de GitHub (no en Mozilla) → defensivo
    role = "author_assoc AS role" if _has_col(db, "comments", "author_assoc") else "NULL AS role"
    react = "reactions" if _has_col(db, "comments", "reactions") else "NULL AS reactions"
    rows = db.execute(
        f"SELECT id, creator, time, text, {role}, {react} "
        "FROM comments WHERE bug_id = ? ORDER BY time ASC",
        (bug_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/{bug_id}/timeline", response_model=list[TimelineEvent])
def get_timeline(bug_id: int, db: DB):
    """El "issue tale": eventos del ciclo de vida del bug en orden cronológico
    (apertura, cadena de (re)asignaciones = bug tossing, reaperturas, cierre, y
    cambios de etiqueta). Vacío si el dataset no trae la tabla bug_timeline."""
    if not _has_table(db, "bug_timeline"):
        return []
    rows = db.execute(
        "SELECT ts, kind, actor, subject, detail FROM bug_timeline "
        "WHERE bug_id = ? ORDER BY ts ASC",
        (bug_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/{bug_id}/features", response_model=list[TfidfTerm])
def get_features(bug_id: int, db: DB):
    """Términos TF-IDF más fuertes del bug — representación legible del vector de características."""
    if _has_table(db, "tfidf_terms"):
        rows = db.execute(
            "SELECT term, weight FROM tfidf_terms WHERE bug_id = ? ORDER BY weight DESC",
            (bug_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    # Fallback (OpenJ9): no hay tfidf_terms; usa los conteos de palabras del bug como peso
    if _has_table(db, "wordcounts"):
        rows = db.execute(
            "SELECT word AS term, count AS weight FROM wordcounts WHERE bug_id = ? "
            "ORDER BY count DESC LIMIT 30",
            (bug_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    return []


def _frequency_baseline(db: sqlite3.Connection) -> tuple[list[dict], int]:
    """Los k cerradores más frecuentes del corpus, con su cuota.

    No mira la incidencia consultada: es la misma lista para todas. Sirve de
    referencia contra la que juzgar el ranking s_d, porque un método que solo
    reprodujera el reparto del trabajo daría exactamente esto.
    """
    if not _has_table(db, "bug_extra"):
        return [], 0
    rows = db.execute(
        "SELECT closer, COUNT(*) AS n FROM bug_extra "
        "WHERE closer IS NOT NULL AND TRIM(closer) <> '' "
        "GROUP BY closer ORDER BY n DESC"
    ).fetchall()
    ranked = [
        (r["closer"].strip(), r["n"])
        for r in rows
        if r["closer"].strip().lower() not in NOBODY and "[bot]" not in r["closer"].lower()
    ]
    total = sum(n for _, n in ranked)
    if not total:
        return [], 0
    return [{"developer": d, "closed": n, "share": round(n / total, 3)} for d, n in ranked], total


@router.get("/{bug_id}/recommend", response_model=TriageRecommendation)
def recommend(bug_id: int, db: DB, k: int = 8, max_similar: int = 60):
    """Triaje explicable (demo): de los bugs similares ya RESUELTOS (FIXED),
    rankea a quién los resolvió, ponderando por similitud y recencia (e^-λt).

    Devuelve además la línea base fija por frecuencia de cierres, que ignora el
    texto, para que el contraste entre ambas quede a la vista y no solo agregado.
    """
    baseline_all, baseline_total = _frequency_baseline(db)

    def _baseline(model_devs: set[str], closer: str | None) -> dict | None:
        if not baseline_all:
            return None
        head = baseline_all[:k]
        rank = None
        if closer:
            for i, b in enumerate(baseline_all):
                if b["developer"] == closer:
                    rank = i + 1
                    break
        return {
            "developers": [{**b, "also_in_model": b["developer"] in model_devs} for b in head],
            "total_closes": baseline_total,
            "overlap": sum(1 for b in head if b["developer"] in model_devs),
            "closer_rank": rank,
        }

    def _real_closer() -> str | None:
        if not _has_table(db, "bug_extra"):
            return None
        row = db.execute("SELECT closer FROM bug_extra WHERE bug_id = ?", (bug_id,)).fetchone()
        c = (row["closer"] or "").strip() if row else ""
        return c if c and c.lower() not in NOBODY and "[bot]" not in c.lower() else None

    # Vecinos por similitud coseno (en ambas direcciones de la arista)
    rows = db.execute(
        """
        SELECT CASE WHEN bug_id_a = ? THEN bug_id_b ELSE bug_id_a END AS nbr, similarity
        FROM edges
        WHERE bug_id_a = ? OR bug_id_b = ?
        ORDER BY similarity DESC
        LIMIT ?
        """,
        (bug_id, bug_id, bug_id, max_similar),
    ).fetchall()
    if not rows:
        return {"bug_id": bug_id, "considered": 0, "candidates": [],
                "baseline": _baseline(set(), _real_closer())}

    sim_by_id = {r["nbr"]: r["similarity"] for r in rows}
    ids = list(sim_by_id)
    placeholders = ",".join("?" * len(ids))
    # Resolutor = closer (ground truth de quién CERRÓ el issue; cobertura 3837 vs
    # 1084 del assignee y robusto al bug tossing). Si no hay bug_extra (p.ej.
    # Mozilla) cae al assignee. graph.py/recommend antes agregaba por assignee →
    # recomendaciones que no cuadraban con el issue en openj9.
    has_extra = _has_table(db, "bug_extra")
    closer_sel = "x.closer AS closer" if has_extra else "NULL AS closer"
    join = "LEFT JOIN bug_extra x ON x.bug_id = b.bug_id" if has_extra else ""
    bugs = db.execute(
        f"SELECT b.bug_id, b.summary, b.assigned_to, b.resolution, b.last_change_time, {closer_sel} "
        f"FROM bugs b {join} WHERE b.bug_id IN ({placeholders})",
        ids,
    ).fetchall()

    # Bugzilla: solo FIXED. OpenJ9 (sin resolution): cualquier vecino resuelto cuenta.
    has_resolution = any((b["resolution"] or "").strip() for b in bugs)
    supporting = []
    for b in bugs:
        if has_resolution and (b["resolution"] or "").upper() != "FIXED":
            continue
        # Preferir el closer (quién resolvió de verdad); fallback al assignee
        dev = (b["closer"] or b["assigned_to"] or "").strip()
        if not dev or dev.lower() in NOBODY or "[bot]" in dev.lower():
            continue
        supporting.append((dev, b["bug_id"], b["summary"], sim_by_id[b["bug_id"]], b["last_change_time"]))

    if not supporting:
        return {"bug_id": bug_id, "considered": 0, "candidates": [],
                "baseline": _baseline(set(), _real_closer())}

    # Referencia para el decaimiento: la actividad más reciente del conjunto
    days = [d for d in (_parse_day(s[4]) for s in supporting) if d]
    reference = max(days) if days else None

    agg: dict[str, dict] = {}
    for dev, bid, summary, sim, t in supporting:
        day = _parse_day(t)
        if reference and day:
            age_years = max(0.0, (reference - day).days / 365.25)
            weight = sim * exp(-DECAY_LAMBDA * age_years)
        else:
            weight = sim
        a = agg.setdefault(dev, {"score": 0.0, "count": 0, "evidence": []})
        a["score"] += weight
        a["count"] += 1
        a["evidence"].append(
            {"bug_id": bid, "summary": summary, "similarity": round(float(sim), 3), "last_change_time": t}
        )

    full_ranked = sorted(agg.items(), key=lambda kv: kv[1]["score"], reverse=True)
    ranked = full_ranked[:k]
    top_score = ranked[0][1]["score"] or 1.0
    candidates = [
        {
            "developer": dev,
            "score": round(a["score"] / top_score, 3),
            "raw_score": round(a["score"], 4),
            "fixed_count": a["count"],
            "evidence": sorted(a["evidence"], key=lambda e: e["similarity"], reverse=True)[:5],
        }
        for dev, a in ranked
    ]

    # Contraste retrospectivo: el cerrador REAL (ground truth), aparte del ranking.
    # NO se inyecta en `candidates` (eso mezclaría la predicción con la verdad y
    # sería incoherente con la evaluación); se reporta su posición en el ranking
    # s_d y su capacidad en el tópico. Solo aplica a incidencias ya cerradas.
    actual_closer = None
    if has_extra:
        cl = db.execute("SELECT closer FROM bug_extra WHERE bug_id = ?", (bug_id,)).fetchone()
        closer = (cl["closer"] or "").strip() if cl else ""
        if closer and closer.lower() not in NOBODY and "[bot]" not in closer.lower():
            order = [dev for dev, _ in full_ranked]
            rank = order.index(closer) + 1 if closer in agg else None
            crow = db.execute("SELECT cluster_id FROM bugs WHERE bug_id = ?", (bug_id,)).fetchone()
            cid = crow["cluster_id"] if crow else None
            n_closed, share = 0, 0.0
            if cid is not None:
                n_closed = db.execute(
                    "SELECT COUNT(*) FROM bug_extra e JOIN bugs b ON b.bug_id = e.bug_id "
                    "WHERE b.cluster_id = ? AND e.closer = ?",
                    (cid, closer),
                ).fetchone()[0]
                total = db.execute(
                    "SELECT COUNT(*) FROM bug_extra e JOIN bugs b ON b.bug_id = e.bug_id "
                    "WHERE b.cluster_id = ? AND e.closer IS NOT NULL AND e.closer <> ''",
                    (cid,),
                ).fetchone()[0]
                share = round(n_closed / total, 3) if total else 0.0
            actual_closer = {
                "developer": closer,
                "rank": rank,
                "in_top_k": rank is not None and rank <= k,
                "cluster_share": share,
                "cluster_closed": n_closed,
            }

    return {"bug_id": bug_id, "considered": len(supporting),
            "candidates": candidates, "actual_closer": actual_closer,
            "baseline": _baseline({c["developer"] for c in candidates}, _real_closer())}


@router.get("/{bug_id}/neighbors", response_model=list[BugNeighbor])
def get_neighbors(bug_id: int, db: DB):
    rows = db.execute(
        """
        SELECT b.bug_id, b.summary, e.similarity
        FROM edges e
        JOIN bugs b ON b.bug_id = e.bug_id_b
        WHERE e.bug_id_a = ?
        ORDER BY e.similarity DESC
        """,
        (bug_id,),
    ).fetchall()

    return [dict(r) for r in rows]
