
import os
import time
from selenium import webdriver
from selenium.webdriver.common.by import By

# Selenium Grid (Hub) のURL
HUB_URL = os.getenv("SELENIUM_HUB_URL", "http://selenium-hub:4444/wd/hub")
TARGET_URL = os.getenv("TARGET_URL", "https://example.com")
PROXY_ADDRESS = os.getenv("PROXY_ADDRESS", "mitmproxy:8080")

def run_crawler():
    print(f"Connecting to Grid at {HUB_URL}...")

    options = webdriver.ChromeOptions()

    # プロキシ設定
    options.add_argument(f'--proxy-server={PROXY_ADDRESS}')

    # SSL証明書エラー無視
    options.add_argument('--ignore-certificate-errors')
    options.add_argument('--ignore-ssl-errors')
    options.add_argument('--allow-insecure-localhost')

    driver = webdriver.Remote(
        command_executor=HUB_URL,
        options=options
    )

    try:
        print(f"Navigating to {TARGET_URL}...")
        driver.get(TARGET_URL)

        print(f"Title: {driver.title}")
        print("Page Source Head (first 500 chars):")
        print(driver.page_source[:500])

        # リンク探索のデモ
        links = driver.find_elements(By.TAG_NAME, "a")
        print(f"Found {len(links)} links.")
        for link in links[:5]:
            print(f" - {link.get_attribute('href')}")

    except Exception as e:
        print(f"Error: {e}")

    finally:
        driver.quit()
        print("Browser session closed.")

if __name__ == "__main__":
    # Gridの立ち上がり待ちなどが必要かもしれないので少し待つ
    time.sleep(5)
    run_crawler()
