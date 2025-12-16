
import os
import json
import time
import asyncio
import hashlib
import mimetypes
from urllib.parse import urlparse, urljoin
from collections import deque
from playwright.async_api import async_playwright

# === Configurations ===
TARGET_URL = os.getenv("TARGET_URL", "https://example.com")
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "../archives")
MAP_FILE = os.path.join(os.path.dirname(__file__), "../url_map.json")

# Limits
MAX_PAGES = int(os.getenv("MAX_PAGES", "100"))
MAX_DEPTH = int(os.getenv("MAX_DEPTH", "3"))
CONCURRENCY = int(os.getenv("CONCURRENCY", "5"))
SLEEP_BETWEEN_PAGES = float(os.getenv("SLEEP_SECONDS", "1.0"))

# Filtering
ALLOWED_EXTENSIONS = {'.html', '.htm', '.pdf'}
ALLOWED_CONTENT_TYPES = {'text/html', 'application/pdf'}

def normalize_url(url):
    """
    URL Normalization:
    - Lowercase scheme/netloc
    - Remove fragment
    - Remove trailing slash (standardize to no slash)
    """
    try:
        parsed = urlparse(url)
        # Normalize basics
        clean = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path}"
        if parsed.query:
            clean += f"?{parsed.query}"
        return clean.rstrip("/")
    except:
        return url

def get_base_domain(url):
    try:
        return urlparse(url).netloc.lower()
    except:
        return ""

def get_file_path(url, output_dir, force_extension=None):
    """
    Generate sharded file path based on URL hash.
    Format: output_dir/ab/cd/md5hash.ext
    """
    normalized = normalize_url(url)
    hash_obj = hashlib.md5(normalized.encode('utf-8'))
    hash_hex = hash_obj.hexdigest()

    # Sharding: 2 levels deep
    shard1 = hash_hex[:2]
    shard2 = hash_hex[2:4]

    # Determine extension
    if force_extension:
        ext = force_extension
        if not ext.startswith("."):
            ext = "." + ext
    else:
        parsed = urlparse(normalized)
        path = parsed.path
        root, ext = os.path.splitext(path)
        if not ext or ext not in ALLOWED_EXTENSIONS:
            ext = ".html"

    filename = f"{hash_hex}{ext}"
    relative_path = os.path.join(shard1, shard2, filename)
    absolute_path = os.path.join(output_dir, relative_path)

    return relative_path, absolute_path

def is_allowed_content(response):
    """Check Content-Type and URL extension."""
    if not response:
        return False

    url = response.url
    ct = response.headers.get("content-type", "").lower().split(";")[0].strip()

    # 1. Check Content-Type
    if ct in ALLOWED_CONTENT_TYPES:
        return True

    # 2. Check Extension (fallback if content-type is generic but URL implies pdf/html)
    path = urlparse(url).path
    ext = os.path.splitext(path)[1].lower()
    if ext in ALLOWED_EXTENSIONS:
        return True

    return False

async def crawl_worker(id, queue, visited, url_map, context, base_domain, semaphore):
    while True:
        # Check overall limits
        if len(url_map) >= MAX_PAGES:
            return

        try:
            # Get next URL with depth
            # Queue item: (url, depth)
            url, depth = queue.get_nowait()
        except asyncio.QueueEmpty:
            return

        async with semaphore:
            if normalize_url(url) in visited:
                queue.task_done()
                continue

            visited.add(normalize_url(url))

            if depth > MAX_DEPTH:
                print(f"Worker {id}: Depth limit reached for {url}")
                queue.task_done()
                continue

            # Filtering check (Pre-request)
            if "translate.html" in url:
                print(f"Worker {id}: Skipping translate page {url}")
                queue.task_done()
                continue

            try:
                print(f"Worker {id}: Crawling (Depth {depth}) {url}")
                page = await context.new_page()

                try:
                    # Setup download handler
                    download_future = asyncio.get_running_loop().create_future()
                    def handle_download(download):
                         if not download_future.done():
                             download_future.set_result(download)
                    page.on("download", handle_download)

                    response = None
                    try:
                        response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    except Exception as goto_error:
                         # Catch download-triggered errors
                         if "Download is starting" in str(goto_error) or "net::ERR_ABORTED" in str(goto_error):
                             pass
                         else:
                             print(f"Worker {id}: Goto error {url}: {goto_error}")
                             # Proceed to check if download happened anyway, or continue loop
                             # If real error and no download, we continue loop
                             pass

                             # If real error and no download, we continue loop
                             pass

                    # Only wait for download if goto failed (likely due to download)
                    if not download_future.done() and response is None:
                        try:
                            # Short wait to allow event to fire after navigation error
                            await asyncio.wait_for(asyncio.shield(download_future), timeout=5.0)
                        except asyncio.TimeoutError:
                            pass

                    if download_future.done():
                         try:
                            download = download_future.result()
                            temp_path = await download.path()

                            # Determine extension from download
                            suggested_filename = download.suggested_filename
                            ext = os.path.splitext(suggested_filename)[1] if suggested_filename else ".pdf"
                            if not ext: ext = ".pdf"

                            relative_path, absolute_path = get_file_path(url, OUTPUT_DIR, force_extension=ext)
                            os.makedirs(os.path.dirname(absolute_path), exist_ok=True)

                            with open(temp_path, "rb") as fsrc:
                                content = fsrc.read()
                            with open(absolute_path, "wb") as fdst:
                                fdst.write(content)

                            url_map[normalize_url(url)] = relative_path.replace("\\", "/")
                            print(f"Worker {id}: ✅ Saved Downloaded File {url} ({len(content)} bytes)")
                         except Exception as e:
                            print(f"Worker {id}: Failed to save download {url}: {e}")

                    elif not response:
                        print(f"Worker {id}: No response for {url}")
                    elif response.status >= 400:
                        print(f"Worker {id}: Error status {response.status} for {url}")
                    elif not is_allowed_content(response):
                         print(f"Worker {id}: Skipped content-type {response.headers.get('content-type')} for {url}")
                    else:
                        # === SAVE CONTENT (HTML) ===
                        # For HTML, we get computed content (SPA support)
                        # For PDF that loaded inline (rare if goto worked?), we get body buffer
                        content_type = response.headers.get("content-type", "").lower()

                        relative_path, absolute_path = get_file_path(url, OUTPUT_DIR)
                        os.makedirs(os.path.dirname(absolute_path), exist_ok=True)

                        if "application/pdf" in content_type or url.lower().endswith(".pdf"):
                            content = await response.body()
                            with open(absolute_path, "wb") as f:
                                f.write(content)
                        else:
                            # Wait network idle for HTML to capture dynamic content
                            try:
                                await page.wait_for_load_state("networkidle", timeout=5000)
                            except:
                                pass # Proceed if timeout, might be complete enough
                            content = await page.content()
                            with open(absolute_path, "w", encoding="utf-8") as f:
                                f.write(content)

                        # Update Map (Thread-safe in asyncio single event loop)
                        url_map[normalize_url(url)] = relative_path.replace("\\", "/")

                        # Stop if max pages reached
                        if len(url_map) >= MAX_PAGES:
                            print(f"🛑 limit reached in worker {id}")
                            # Empty the queue to stop other workers gracefully?
                            # For simplicity, we just rely on the len(url_map) check in loop
                            pass

                        # === EXTRACT LINKS ===
                        if depth < MAX_DEPTH and "text/html" in content_type:
                            hrefs = await page.eval_on_selector_all("a[href]", "elements => elements.map(e => e.href)")
                            for href in hrefs:
                                full_url = urljoin(url, href)
                                norm_next = normalize_url(full_url)

                                if (get_base_domain(norm_next) == base_domain and
                                    norm_next not in visited and
                                    norm_next.startswith("http")):

                                    await queue.put((full_url, depth + 1))

                except Exception as e:
                    print(f"Worker {id}: Error processing {url}: {e}")
                finally:
                    await page.close()

            except Exception as e:
                print(f"Worker {id}: Fatal error on {url}: {e}")
            finally:
                queue.task_done()
                await asyncio.sleep(SLEEP_BETWEEN_PAGES)


async def run():
    print(f"🚀 Async Recorder Started.")
    print(f"Target: {TARGET_URL}")
    print(f"Max Pages: {MAX_PAGES}, Max Depth: {MAX_DEPTH}, Concurrency: {CONCURRENCY}")

    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

    # Initialize
    queue = asyncio.Queue()
    queue.put_nowait((TARGET_URL, 0)) # url, depth

    visited = set()
    url_map = {}

    base_domain = get_base_domain(TARGET_URL)
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        # Create a shared context (cookies, etc shared) or separate?
        # Separate context per worker is safer for isolation, but shared context behaves more like one session.
        # Let's use one context for the session.
        context = await browser.new_context()

        # Create workers
        workers = []
        for i in range(CONCURRENCY):
            workers.append(
                asyncio.create_task(
                    crawl_worker(i, queue, visited, url_map, context, base_domain, semaphore)
                )
            )

        # Wait until workers finish (limit reached or queue empty)
        await asyncio.gather(*workers)

        await browser.close()

    # Save map
    with open(MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(url_map, f, indent=2)

    print(f"✅ Finished. Saved {len(url_map)} pages.")
    print(f"Map saved to {MAP_FILE}")

if __name__ == "__main__":
    asyncio.run(run())
