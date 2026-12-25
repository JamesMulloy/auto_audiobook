"""Preview and reuse performances without copying book content or character identities."""

from collections import defaultdict

from . import audio, db, editing

_SETTINGS = ("voice", "rate", "direction")


def _cast(con, book):
    db.one(con, "SELECT id FROM books WHERE id=? AND archived=0", book)
    return {
        actor["id"]: actor
        for actor in db.rows(
            con,
            """SELECT id,name,aliases,voice,rate,direction FROM actors
               WHERE book=? AND name<>'Unknown' ORDER BY name='Narrator' DESC,name""",
            book,
        )
    }


def _names(actor):
    name = actor["name"].casefold()
    yield name
    if name != "narrator":
        for alias in actor["aliases"].split(","):
            key = alias.strip().casefold()
            if key not in {"", "unknown", "narrator"}:
                yield key


def _matches(cast, other):
    primary = defaultdict(set)
    identities = defaultdict(set)
    for actor_id, actor in other.items():
        primary[actor["name"].casefold()].add(actor_id)
        for key in _names(actor):
            identities[key].add(actor_id)

    matches = {}
    for actor_id, actor in cast.items():
        candidates = primary.get(actor["name"].casefold())
        if not candidates:
            candidates = {match for key in _names(actor) for match in identities[key]}
        if len(candidates) == 1:
            matches[actor_id] = next(iter(candidates))
    return matches


def plan_transfer(book: str, source: str) -> dict:
    if book == source:
        raise ValueError("Choose a different book to copy performances from.")
    with db.db() as con:
        con.execute("BEGIN")
        destination = _cast(con, book)
        original = _cast(con, source)
        solo = db.is_solo(con, book)
        takes = dict(
            con.execute(
                """SELECT a.id,count(*) FROM lines l JOIN chapters c ON c.id=l.chapter
                   JOIN actors a ON a.book=c.book AND a.name=CASE WHEN ? THEN 'Narrator' ELSE l.speaker END
                   WHERE c.book=? AND l.locked=0 AND l.audio<>'' GROUP BY a.id""",
                (solo, book),
            )
        )

    available = {voice["id"] for voice in audio.catalog() if voice["available"]}
    # Require agreement in both directions before filtering by availability or settings.
    reverse = _matches(original, destination)
    roles = []
    for actor_id, source_id in _matches(destination, original).items():
        actor, prior = destination[actor_id], original[source_id]
        if reverse.get(source_id) != actor_id or prior["voice"] not in available:
            continue
        settings = {key: prior[key] for key in _SETTINGS}
        if all(actor[key] == value for key, value in settings.items()):
            continue
        roles.append(
            dict(
                actor=actor_id,
                name=actor["name"],
                source_name=prior["name"],
                source_actor=source_id,
                affected=takes.get(actor_id, 0),
                current={key: actor[key] for key in _SETTINGS},
                **settings,
            )
        )
    return dict(roles=roles, skipped=len(destination) - len(roles))


def apply_transfer(
    book: str, source: str, actors: list[str], *, preview: list[dict] | None = None
) -> dict:
    if not isinstance(actors, list) or not actors or not all(isinstance(a, str) for a in actors):
        raise ValueError("Select at least one character to copy.")
    roles = {role["actor"]: role for role in plan_transfer(book, source)["roles"]}
    selected = set(actors)
    if len(selected) != len(actors) or not selected.issubset(roles):
        raise ValueError("The selection is no longer valid. Review the cast again.")
    if preview is not None and preview != [roles[a] for a in actors]:
        raise ValueError("The cast or recordings changed. Reload the preview before applying.")
    parts = [
        editing.Part(speaker=roles[a]["name"], **{key: roles[a][key] for key in _SETTINGS})
        for a in actors
    ]
    editing.performance(book, parts)
    return dict(changed=len(parts))
