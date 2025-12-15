
import os
import time
import random
import requests
from urllib.parse import urlparse, urljoin
from collections import deque
from selenium import webdriver
from selenium.webdriver.common.by import By

# Selenium Grid (Hub) のURL
HUB_URL = os.getenv("SELENIUM_HUB_URL", "http://selenium-hub:4444/wd/hub")
TARGET_URL = os.getenv("TARGET_URL", "https://example.com")
PROXY_ADDRESS = os.getenv("PROXY_ADDRESS", "mitmproxy:8080")
SKIP_PROBABILITY = float(os.getenv("SKIP_PROBABILITY", "0.2")) # 20% skip chance
MAX_STEPS = int(os.getenv("MAX_STEPS", "100"))

def normalize_url(url):
    parsed = urlparse(url)
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    if parsed.query:
        clean += f"?{parsed.query}"
    return clean

def get_base_domain(url):
    return urlparse(url).netloc

def run_random_crawler():
    print(f"Connecting to Grid at {HUB_URL}...")

    options = webdriver.ChromeOptions()
    options.add_argument(f'--proxy-server={PROXY_ADDRESS}')
    options.add_argument('--ignore-certificate-errors')
    options.add_argument('--ignore-ssl-errors')
    options.add_argument('--allow-insecure-localhost')

    # Optimization settings
    options.add_argument('--blink-settings=imagesEnabled=false')
    options.add_argument('--disable-remote-fonts')

    driver = webdriver.Remote(
        command_executor=HUB_URL,
        options=options
    )

    visited = set()
    executed = set()
    queue = deque([TARGET_URL])
    base_domain = get_base_domain(TARGET_URL)

    steps = 0

    try:
        while queue and steps < MAX_STEPS:
            url = queue.popleft()
            normalized = normalize_url(url)

            if normalized in visited:
                continue

            steps += 1

            # === RANDOM SKIP LOGIC ===
            if random.random() < SKIP_PROBABILITY:
                print(f"🎲 Skipped (Random): {url}")
                # Mark as visited so we don't try again, imitating a "bad decision" or "miss"
                visited.add(normalized)
                continue
            # =========================

            print(f"Crawling ({steps}/{MAX_STEPS}): {url}")

            try:
                driver.get(url)
                visited.add(normalized)
                executed.add(normalized)

                # Check 404 from Sandbox
                if "404 Not Found" in driver.title or "Not in Sandbox" in driver.page_source:
                    print(" -> 404 Not Found in Sandbox (Out of bounds)")
                    continue

                links = driver.find_elements(By.TAG_NAME, "a")
                found_count = 0
                for link in links:
                    href = link.get_attribute('href')
                    if not href: continue

                    # Normalize and filter
                    next_url = normalize_url(href)

                    # Filter non-HTML/PDF files
                    parsed_next = urlparse(next_url)
                    path = parsed_next.path.lower()

                    # Simple extension check
                    # Allow if:
                    # 1. Ends with / (directory)
                    # 2. Has no dot in last segment (likely directory or clean URL)
                    # 3. Has allowed extension (.html, .htm, .pdf)

                    allowed = False
                    if path.endswith("/") or not path:
                        allowed = True
                    else:
                        segment = path.split("/")[-1]
                        if "." not in segment:
                            allowed = True
                        else:
                            if segment.endswith(".html") or segment.endswith(".htm") or segment.endswith(".pdf"):
                                allowed = True

                    if not allowed:
                        # print(f"Skipping non-target file: {next_url}")
                        continue

                    if (get_base_domain(next_url) == base_domain and
                        next_url not in visited and
                        next_url.startswith("http")):

                        queue.append(next_url)
                        found_count += 1

                print(f" -> Found {found_count} new candidate links")

            except Exception as e:
                print(f"Error visiting {url}: {e}")

    except Exception as e:
        print(f"Fatal Error: {e}")

    finally:
        driver.quit()
        print(f"🏁 Finished. Visited {len(executed)} pages (Total processed: {len(visited)}).")

        # Output visited list for verification
        with open("visited_urls.txt", "w") as f:
            for v in executed:
                f.write(v + "\n")

if __name__ == "__main__":
    time.sleep(5) # Wait for grid
    run_random_crawler()
