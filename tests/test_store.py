import os
from pathlib import Path
import frontmatter
import pytest

from agent_memory import store


@pytest.fixture(autouse=True)
def memory_store(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path))
    return tmp_path


def test_write_memory_creates_md_file(memory_store):
    store.write_memory(
        id="jwt-decision",
        title="JWT auth approach",
        workspace="homelab",
        type="decision",
        tags=["auth", "jwt"],
        body="We chose JWT because of multi-machine deployment.",
    )
    md = memory_store / "homelab" / "jwt-decision.md"
    assert md.exists()


def test_write_memory_frontmatter_fields(memory_store):
    store.write_memory(
        id="jwt-decision",
        title="JWT auth approach",
        workspace="homelab",
        type="decision",
        tags=["auth", "jwt"],
        body="We chose JWT because of multi-machine deployment.",
        relates_to=["db-choice"],
        agent="claude-code",
        source="conversation",
    )
    post = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    assert post.metadata["id"] == "jwt-decision"
    assert post.metadata["title"] == "JWT auth approach"
    assert post.metadata["workspace"] == "homelab"
    assert post.metadata["type"] == "decision"
    assert post.metadata["tags"] == ["auth", "jwt"]
    assert post.metadata["status"] == "active"
    assert post.metadata["relates_to"] == ["db-choice"]
    assert post.metadata["agent"] == "claude-code"
    assert post.metadata["source"] == "conversation"
    assert post.metadata["date"] is not None
    assert post.metadata["updated"] is not None
    assert post.content.strip() == "We chose JWT because of multi-machine deployment."


def test_write_memory_preserves_original_date_on_update(memory_store):
    store.write_memory(
        id="jwt-decision", title="JWT", workspace="homelab",
        type="decision", tags=["auth"], body="v1",
    )
    post1 = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    original_date = post1.metadata["date"]

    store.write_memory(
        id="jwt-decision", title="JWT updated", workspace="homelab",
        type="decision", tags=["auth"], body="v2",
    )
    post2 = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    assert post2.metadata["date"] == original_date
    assert post2.content.strip() == "v2"


def test_write_memory_invalid_type_raises(memory_store):
    with pytest.raises(ValueError, match="type"):
        store.write_memory(
            id="x", title="x", workspace="homelab",
            type="invalid", tags=[], body="body",
        )


def test_write_memory_creates_workspace_dir(memory_store):
    store.write_memory(
        id="note-1", title="Note", workspace="new-workspace",
        type="note", tags=[], body="content",
    )
    assert (memory_store / "new-workspace").is_dir()
