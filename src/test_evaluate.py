import json
import pytest
import os
import sys
from unittest.mock import patch
from evaluate import calculate_metrics

@pytest.fixture
def mock_url_map():
    return {
        "http://example.com/1": "path/1.html",
        "http://example.com/2": "path/2.html",
        "http://example.com/3": "path/3.html"
    }

@pytest.fixture
def mock_important_urls():
    return [
        "http://example.com/1",
        "http://example.com/2"
    ]

@pytest.fixture
def mock_actions_log():
    # Mix of visit and bandwidth logs
    return [
        {"ts": 1000, "type": "visit", "url": "http://example.com/1", "method": "GET"},
        {"ts": 1000, "type": "bandwidth", "bytes": 500, "url": "http://example.com/1"},
        {"ts": 1001, "type": "visit", "url": "http://example.com/2", "method": "GET"},
        # 2 distinct bandwidth events in same second (1001) for aggregation test
        {"ts": 1001.1, "type": "bandwidth", "bytes": 300, "url": "http://example.com/2"},
        {"ts": 1001.5, "type": "bandwidth", "bytes": 200, "url": "http://example.com/2"},
        # Visit to unknown URL
        {"ts": 1002, "type": "visit", "url": "http://example.com/unknown", "method": "GET"}
    ]

class TestEvaluate:

    def test_正常系_Recall計算が正しいこと(self, tmp_path, mock_url_map, mock_actions_log):
        # Setup files
        map_file = tmp_path / "url_map.json"
        map_file.write_text(json.dumps(mock_url_map))

        log_file = tmp_path / "actions.log"
        with open(log_file, "w") as f:
            for entry in mock_actions_log:
                f.write(json.dumps(entry) + "\n")

        # Capture stdout
        with patch("sys.stdout") as mock_stdout:
            calculate_metrics(str(log_file), str(map_file))

            # Verify Output
            # Recall: Target=3 (1,2,3). Visited=3 (1,2,unknown). Hits=2 (1,2).
            # Recall = 2/3 = 66.67%
            output = "".join(call.args[0] for call in mock_stdout.write.call_args_list if call.args)

            assert "Global Recall:      66.67%" in output
            assert "Hits:         2" in output

    def test_正常系_重要URLのRecall計算が正しいこと(self, tmp_path, mock_url_map, mock_actions_log, mock_important_urls):
        map_file = tmp_path / "url_map.json"
        map_file.write_text(json.dumps(mock_url_map))

        important_file = tmp_path / "important.txt"
        important_file.write_text("\n".join(mock_important_urls))

        log_file = tmp_path / "actions.log"
        with open(log_file, "w") as f:
            for entry in mock_actions_log:
                f.write(json.dumps(entry) + "\n")

        with patch("sys.stdout") as mock_stdout:
            calculate_metrics(str(log_file), str(map_file), str(important_file))

            output = "".join(call.args[0] for call in mock_stdout.write.call_args_list if call.args)

            # Important: Target=2 (1,2). Visited=All. Hits=2. Recall=100%
            assert "Important URL Recall:      100.00%" in output

    def test_正常系_帯域幅の集計が正しいこと(self, tmp_path, mock_url_map, mock_actions_log):
        map_file = tmp_path / "url_map.json"
        map_file.write_text(json.dumps(mock_url_map))

        log_file = tmp_path / "actions.log"
        with open(log_file, "w") as f:
            for entry in mock_actions_log:
                f.write(json.dumps(entry) + "\n")

        with patch("sys.stdout") as mock_stdout:
            calculate_metrics(str(log_file), str(map_file))
            output = "".join(call.args[0] for call in mock_stdout.write.call_args_list if call.args)

            # Total Bytes: 500 + 300 + 200 = 1000 bytes
            # 1000 / 1024 / 1024 = 0.00 MB

            # Time series:
            # 0s (1000): 500 bytes -> 0.5KB
            # 1s (1001): 300+200=500 bytes -> 0.5KB

            assert "Total Data:    0.00 MB" in output
            assert "0s:    0.5 KB" in output
            assert "1s:    0.5 KB" in output

    def test_異常系_ログファイルが存在しない場合(self, tmp_path):
        map_file = tmp_path / "url_map.json"
        map_file.write_text("{}")

        with patch("sys.stdout") as mock_stdout:
            calculate_metrics("non_existent.log", str(map_file))
            output = "".join(call.args[0] for call in mock_stdout.write.call_args_list if call.args)

            assert "Log file not found" in output

    def test_異常系_JSONデコードエラーを含む場合(self, tmp_path, mock_url_map):
        map_file = tmp_path / "url_map.json"
        map_file.write_text(json.dumps(mock_url_map))

        log_file = tmp_path / "corrupt.log"
        log_file.write_text('{"valid": "json"}\nBROKEN_JSON_LINE\n{"type": "visit", "url": "http://example.com/1"}')

        with patch("sys.stdout") as mock_stdout:
            calculate_metrics(str(log_file), str(map_file))
            output = "".join(call.args[0] for call in mock_stdout.write.call_args_list if call.args)

            # Should not crash and should process valid lines
            assert "Global Recall" in output
            assert "Hits:         1" in output

    def test_正常系_ディレクトリ指定で実行できること(self, tmp_path, mock_url_map, mock_actions_log):
        import subprocess

        # Create directory and files
        log_dir = tmp_path / "logs_20251215"
        log_dir.mkdir()

        map_file = log_dir / "url_map.json"
        map_file.write_text(json.dumps(mock_url_map))

        log_file = log_dir / "actions.log"
        with open(log_file, "w") as f:
            for entry in mock_actions_log:
                f.write(json.dumps(entry) + "\n")

        # Run evaluate.py via subprocess
        # Assuming we are running from project root where src/evaluate.py exists.
        # But during tests, CWD might be root.
        script_path = os.path.join("src", "evaluate.py")
        if not os.path.exists(script_path):
            # Fallback if running from src
            script_path = "evaluate.py"

        result = subprocess.run(
            [sys.executable, script_path, str(log_dir)],
            capture_output=True,
            text=True
        )

        assert result.returncode == 0
        assert f"Evaluating directory: {str(log_dir)}" in result.stdout
        assert "Global Recall" in result.stdout
        assert "Hits:         2" in result.stdout
