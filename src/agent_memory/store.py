import os
from datetime import date
from pathlib import Path

import frontmatter

VALID_TYPES = {"decision", "fact", "preference", "project", "note"}


def get_store_path() -> Path:
    env = os.environ.get("MEMORY_STORE_PATH")
    if env:
        return Path(env)
    # Default: {project_root}/store/ when installed in dev mode
    return Path(__file__).parent.parent.parent / "store"


def write_memory(
    id: str,
    title: str,
    workspace: str,
    type: str,
    tags: list[str],
    body: str,
    relates_to: list[str] | None = None,
    agent: str | None = None,
    source: str = "conversation",
) -> dict[str, str]:
    if type not in VALID_TYPES:
        raise ValueError(f"type must be one of {VALID_TYPES}, got {type!r}")

    if relates_to is None:
        relates_to = []

    store = get_store_path()
    ws_dir = store / workspace
    ws_dir.mkdir(parents=True, exist_ok=True)

    md_path = ws_dir / f"{id}.md"
    today = date.today().isoformat()

    created = today
    if md_path.exists():
        existing = frontmatter.load(str(md_path))
        created = existing.metadata.get("date", today)

    post = frontmatter.Post(
        body,
        id=id,
        title=title,
        date=created,
        updated=today,
        workspace=workspace,
        type=type,
        tags=tags,
        status="active",
        relates_to=relates_to,
        agent=agent,
        source=source,
    )

    md_path.write_text(frontmatter.dumps(post))
    return {"path": str(md_path)}


def search_memory(
    workspace: str,
    tags: list[str] | None = None,
    keywords: list[str] | None = None,
    limit: int = 10,
) -> list[dict]:
    if tags is None:
        tags = []
    if keywords is None:
        keywords = []

    ws_dir = get_store_path() / workspace
    if not ws_dir.exists():
        return []

    results = []
    for md_file in ws_dir.glob("*.md"):
        post = frontmatter.load(str(md_file))
        if post.metadata.get("status") == "archived":
            continue

        mem_tags = post.metadata.get("tags", [])
        score = len(set(tags) & set(mem_tags))

        text = (post.metadata.get("title", "") + " " + post.content).lower()
        for kw in keywords:
            if kw.lower() in text:
                score += 1

        if score == 0 and (tags or keywords):
            continue

        results.append({
            "id": post.metadata.get("id"),
            "title": post.metadata.get("title"),
            "score": score,
            "body_snippet": post.content[:200].strip(),
            "tags": mem_tags,
            "relates_to": post.metadata.get("relates_to", []),
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def list_memories(
    workspace: str,
    type: str | None = None,
    status: str = "active",
) -> list[dict]:
    ws_dir = get_store_path() / workspace
    if not ws_dir.exists():
        return []

    results = []
    for md_file in ws_dir.glob("*.md"):
        post = frontmatter.load(str(md_file))
        if post.metadata.get("status") != status:
            continue
        if type and post.metadata.get("type") != type:
            continue
        results.append({
            "id": post.metadata.get("id"),
            "title": post.metadata.get("title"),
            "type": post.metadata.get("type"),
            "tags": post.metadata.get("tags", []),
            "updated": post.metadata.get("updated"),
        })

    return sorted(results, key=lambda x: x.get("updated") or "", reverse=True)


def archive_memory(id: str, workspace: str) -> dict[str, str]:
    md_path = get_store_path() / workspace / f"{id}.md"
    if not md_path.exists():
        raise ValueError(f"Memory {id!r} not found in workspace {workspace!r}")

    post = frontmatter.load(str(md_path))
    post.metadata["status"] = "archived"
    post.metadata["updated"] = date.today().isoformat()
    md_path.write_text(frontmatter.dumps(post))

    return {"id": id, "workspace": workspace, "status": "archived"}
