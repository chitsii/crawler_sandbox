import json
import os
import sys

def calculate_metrics(actions_log_file, url_map_file, important_urls_file=None):
    print("=== Evaluation Metrics ===\n")

    visited = set()
    bandwidth_events = []
    total_bytes = 0

    # 1. Parse unified log
    try:
        if os.path.exists(actions_log_file):
            with open(actions_log_file, "r") as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        type_ = entry.get("type")

                        if type_ == "visit":
                            visited.add(entry.get("url"))

                        elif type_ == "bandwidth":
                            b = entry.get("bytes", 0)
                            ts = entry.get("ts", 0)
                            bandwidth_events.append((ts, b))
                            total_bytes += b

                    except json.JSONDecodeError:
                        continue
        else:
            print(f"⚠️ Log file not found: {actions_log_file}")

    except Exception as e:
        print(f"⚠️ Error processing logs: {e}")

    # 2. Bandwidth Analysis
    if bandwidth_events:
        start_time = min(t[0] for t in bandwidth_events)
        end_time = max(t[0] for t in bandwidth_events)
        duration = end_time - start_time
        request_count = len(bandwidth_events)

        # Throughput aggregation
        throughput = {}
        for ts, b in bandwidth_events:
            sec = int(ts - start_time)
            throughput[sec] = throughput.get(sec, 0) + b

        print(f"📡 Bandwidth Usage (Time Series):")
        print(f"  - Request Count: {request_count}")
        print(f"  - Total Data:    {total_bytes / (1024*1024):.2f} MB")
        print(f"  - Duration:      {duration:.1f} sec")

        print(f"  - Throughput (KB/s):")
        max_sec = max(throughput.keys()) if throughput else 0
        for sec in range(max_sec + 1):
            kb = throughput.get(sec, 0) / 1024
            bar = "#" * int(kb // 100)
            print(f"    {sec:3d}s: {kb:6.1f} KB [{bar}]")
    else:
        print("📡 Bandwidth Usage: No data recorded.")

    print("-" * 30)

    # 3. Recall Calculation
    try:
        # Load Ground Truth
        with open(url_map_file, "r") as f:
            gt_map = json.load(f)
        gt_urls = set(gt_map.keys())

        def calc_recall(target_set, visited_set, label="Recall"):
            hits = 0
            for v in visited_set:
                if v in target_set:
                    hits += 1

            target_list = list(target_set)
            misses = [u for u in target_list if u not in visited_set]

            recall = (hits / len(target_set)) * 100 if target_set else 0

            print(f"🎯 {label}:")
            print(f"  - Target Size:  {len(target_set)} pages")
            print(f"  - Hits:         {hits}")
            print(f"  - {label}:      {recall:.2f}%")
            if misses:
                 print(f"  - Missed Examples: {misses[:3]} ...")

        # Global Recall
        calc_recall(gt_urls, visited, label="Global Recall")

        # Important URL Recall
        if important_urls_file and os.path.exists(important_urls_file):
            print("-" * 15)
            important_urls = set()
            with open(important_urls_file, "r") as f:
                for line in f:
                    u = line.strip()
                    if u: important_urls.add(u)

            calc_recall(important_urls, visited, label="Important URL Recall")

    except Exception as e:
        print(f"⚠️ Error calculating recall: {e}")

if __name__ == "__main__":

    BASE_DIR = os.getcwd()

    # Parse CLI args if provided
    if len(sys.argv) >= 2:
        arg1 = sys.argv[1]

        # Check if first arg is a directory
        if os.path.isdir(arg1):
            target_dir = arg1
            ACTIONS_LOG = os.path.join(target_dir, "actions.log")
            MAP_FILE = os.path.join(target_dir, "url_map.json")
            IMPORTANT_FILE = os.path.join(target_dir, "important_urls.txt")

            print(f"📂 Evaluating directory: {target_dir}")
            calculate_metrics(ACTIONS_LOG, MAP_FILE, IMPORTANT_FILE)

        elif len(sys.argv) >= 3:
            # Legacy/Explicit Mode: file1 file2 [file3]
            ACTIONS_LOG = sys.argv[1]
            MAP_FILE = sys.argv[2]
            IMPORTANT_FILE = sys.argv[3] if len(sys.argv) >= 4 else None

            calculate_metrics(ACTIONS_LOG, MAP_FILE, IMPORTANT_FILE)
        else:
             print("Usage: python evaluate.py [log_dir] OR [actions_log] [url_map] [important_urls]")
    else:
        # Defaults
        ACTIONS_LOG = os.path.join(BASE_DIR, "actions.log")
        MAP_FILE = os.path.join(BASE_DIR, "src/url_map.json")
        IMPORTANT_FILE = os.path.join(BASE_DIR, "important_urls.txt")

        print("Usage: python evaluate.py [log_dir] OR [actions_log] [url_map] [important_urls]")
        print(f"Using defaults: {ACTIONS_LOG}...")
        calculate_metrics(ACTIONS_LOG, MAP_FILE, IMPORTANT_FILE)
