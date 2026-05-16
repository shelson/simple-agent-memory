from pathlib import Path
from unittest.mock import MagicMock, patch

from agent_memory import graphify


def test_update_graph_calls_graphify_cli(tmp_path):
    with patch("agent_memory.graphify.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stderr="")
        graphify.update_graph(tmp_path)
        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert call_args[0] == "graphify"
        assert call_args[1] == "update"
        assert call_args[2] == str(tmp_path)


def test_update_graph_logs_warning_on_failure(tmp_path, caplog):
    import logging
    with patch("agent_memory.graphify.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stderr="some error")
        with caplog.at_level(logging.WARNING):
            graphify.update_graph(tmp_path)
        assert any("graphify" in r.message.lower() for r in caplog.records)


def test_update_graph_does_not_raise_on_exception(tmp_path):
    with patch("agent_memory.graphify.subprocess.run", side_effect=FileNotFoundError("not found")):
        graphify.update_graph(tmp_path)  # must not raise
