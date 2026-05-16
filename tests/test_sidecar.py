from pathlib import Path
import frontmatter
import pytest

from agent_memory import sidecar, store


@pytest.fixture(autouse=True)
def memory_store(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path))
    return tmp_path


def _write_and_get_md(memory_store, **kwargs) -> Path:
    defaults = dict(
        id="jwt-decision", title="JWT auth", workspace="homelab",
        type="decision", tags=["auth", "jwt"], body="JWT approach."
    )
    defaults.update(kwargs)
    store.write_memory(**defaults)
    return memory_store / defaults["workspace"] / f"{defaults['id']}.md"


def test_sidecar_creates_py_file(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    assert py_path.exists()
    assert py_path.suffix == ".py"


def test_sidecar_is_valid_python(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    compile(source, str(py_path), "exec")  # raises SyntaxError if invalid


def test_sidecar_contains_body_as_docstring(memory_store):
    md_path = _write_and_get_md(memory_store, body="JWT chosen for multi-machine.")
    py_path = sidecar.generate_sidecar(md_path)
    assert "JWT chosen for multi-machine." in py_path.read_text()


def test_sidecar_contains_metadata_constants(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    assert 'workspace = "homelab"' in source
    assert 'memory_type = "decision"' in source
    assert "auth" in source  # tags


def test_sidecar_generates_imports_for_relates_to(memory_store):
    md_path = _write_and_get_md(memory_store, relates_to=["db-choice", "infra-setup"])
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    assert "db_choice" in source
    assert "infra_setup" in source
    assert "import" in source


def test_sidecar_no_imports_when_no_relates_to(memory_store):
    md_path = _write_and_get_md(memory_store, relates_to=[])
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    assert "import" not in source


def test_sidecar_has_auto_generated_header(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    assert "auto-generated" in py_path.read_text()
