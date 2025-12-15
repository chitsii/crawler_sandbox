import json
import os
import sys
import time
from mitmproxy import http
from urllib.parse import urlparse

# Default paths in Docker
MAP_FILE = os.getenv("MAP_FILE", "/data/url_map.json")
ARCHIVE_ROOT = os.getenv("ARCHIVE_ROOT", "/data")

def normalize_url(url):
    try:
        parsed = urlparse(url)
        clean = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path}"
        if parsed.query:
            clean += f"?{parsed.query}"
        return clean.rstrip("/")
    except:
        return url

class SandboxAddon:
    def __init__(self):
        self.LOG_FILE = "/tmp/actions.log"

        # Ensure log file exists or is empty
        with open(self.LOG_FILE, "w") as f:
            f.write("")

        self.url_map = {}
        self.normalized_map = {}
        self.total_bytes = 0
        self.request_count = 0
        self.load_map()

    def load_map(self):
        if os.path.exists(MAP_FILE):
            try:
                with open(MAP_FILE, "r") as f:
                    self.url_map = json.load(f)
                # Optimize lookup
                self.normalized_map = {normalize_url(k): v for k, v in self.url_map.items()}
                print(f"✅ Sandbox Addon Loaded. {len(self.url_map)} entries.")
            except Exception as e:
                print(f"⚠️ Failed to load map: {e}")
        else:
            print(f"⚠️ Map file not found at {MAP_FILE}")

    def request(self, flow: http.HTTPFlow):
        # Intercept Request
        request_url = flow.request.pretty_url
        normalized_url = normalize_url(request_url)

        # Log visit event (only if it's a request we care about? or all?)
        # Log everything for now, duplicate filtering happens in evaluate.py
        entry = {
            "ts": time.time(),
            "type": "visit",
            "url": normalized_url,
            "method": flow.request.method
        }
        self._log_action(entry)

        if normalized_url in self.normalized_map:
            # Hit
            file_rel_path = self.normalized_map[normalized_url]
            # Archives are now potentially sharded, but map contains full relative path
            # e.g., archives/a1/b2/hash.html or just a1/b2/hash.html depending on recorder output.
            # Recorder code: `get_file_path` returns `shard1/shard2/filename.html`
            # `OUTPUT_DIR` is `archives`.
            # So `url_map` likely contains `shard1/shard2/filename.html` if we saved relative to OUTPUT_DIR.
            # Wait, `recorder.py` saves map as `relative_path` which is constructed in `get_file_path` but not relative to what?
            # In `recorder.py`: `relative_path` = `shard1/shard2/filename.html`.
            # And `OUTPUT_DIR` is used to write file.
            # But where is `OUTPUT_DIR` in Docker?
            # In docker-compose, `./archives:/data/archives:ro`.
            # So if `recorder` saves to local `src/archives`, the map will have `a1/b2/xxx`.
            # In Docker, we see `/data/archives/a1/b2/xxx`.
            # So we need to join `ARCHIVE_ROOT` and `archives` and `file_rel_path`.

            # Let's assume ARCHIVE_ROOT is /data (which contains url_map.json and archives/)
            # We should check if map values start with 'archives/' or not.
            # Based on my recorder implementation:
            # `relative_path` (map value) = `a1/b2/hash.html`.
            # `absolute_path` (local write) = `src/archives/a1/b2/hash.html`.
            # Docker mount: src/archives -> /data/archives.
            # So full path in Docker is `/data/archives/a1/b2/hash.html`.

            # Construct path:
            file_abs_path = os.path.join(ARCHIVE_ROOT, "archives", file_rel_path)

            if os.path.exists(file_abs_path):
                with open(file_abs_path, "rb") as f:
                    content = f.read()

                # Determine Content-Type
                ct = "text/html"
                if file_abs_path.endswith(".pdf"):
                    ct = "application/pdf"

                flow.response = http.Response.make(
                    200,
                    content,
                    {"Content-Type": ct}
                )
                print(f"✅ Served: {request_url} ({len(content)} bytes)")
            else:
                print(f"⚠️ File missing for {request_url}: {file_abs_path}")
                flow.response = http.Response.make(404, b"File not found on disk")
        else:
            # Miss
            print(f"❌ Blocked: {request_url}")
            flow.response = http.Response.make(404, b"Not in Sandbox")

    def response(self, flow: http.HTTPFlow):
        """Handle response: measure bandwidth and log."""
        # Bandwidth Calculation (Headers + Body)
        # Note: request headers also consume bandwidth but usually we care about download size
        # Mitmproxy 'response' hook happens after response headers are read.

        # Approximate size: Status line + Headers + Content
        header_size = 0
        if flow.response:
            for k, v in flow.response.headers.items():
                header_size += len(k) + len(v) + 4 # ": " + "\r\n"
            total_size = len(flow.response.content) + header_size
        else:
            total_size = 0

        self.total_bytes += total_size
        self.request_count += 1

        # Log bandwidth event
        entry = {
            "ts": time.time(),
            "type": "bandwidth",
            "bytes": total_size,
            "url": normalize_url(flow.request.pretty_url)
        }
        self._log_action(entry)

        if self.request_count % 10 == 0:
            print(f"📊 Stats: {self.request_count} requests, {self.total_bytes / 1024 / 1024:.2f} MB total.")

    def _log_action(self, entry):
        """Helper to append log entry to JSONL."""
        try:
            with open(self.LOG_FILE, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            print(f"⚠️ Failed to write log: {e}")

addons = [
    SandboxAddon()
]
