# Crawler Sandbox

Webクローラー/AIエージェントの性能検証のための「箱庭（Sandbox）」環境です。
ターゲットサイトのデータをローカルにアーカイブし、プロキシ経由で提供することで、サーバー負荷をかけずに再現率や効率性を定量評価できます。

## 1. ディレクトリ構造

```
project_root/
├── README.md               # 本ドキュメント
├── pyproject.toml
├── src/
│   ├── archives/           # 取得したHTML/PDFファイル（ハッシュ分散保存）
│   ├── url_map.json        # URLとファイルパスの対応表
│   ├── recorder/           # データ収集ツール
│   ├── mitmproxy/          # 箱庭プロキシ
│   └── batch_app/          # 評価対象のクライアント（Selenium）
└── src/evaluate.py         # 評価指標計算スクリプト
```

## 2. データ収集 (Recorder)

Playwrightを使用してサイトを巡回し、箱庭データを作成します。

### 実行方法

```bash
# 依存パッケージのインストール
uv sync

# レコーダーの実行
export TARGET_URL="https://www.pref.kanagawa.jp/index.html"
export MAX_PAGES=100    # 保存する最大ページ数
export MAX_DEPTH=3      # 最大探索深度
export CONCURRENCY=5    # 並列数

uv run src/recorder/recorder.py
```

### 仕様
- **保存対象**: HTMLファイルおよびPDFファイルのみ。
- **保存形式**: URLのMD5ハッシュに基づき `archives/ab/cd/hash.html` のように分散保存されます。
- **マッピング**: `src/url_map.json` に `{"Original URL": "Relative Path"}` の形式で保存されます。

## 3. 箱庭環境の起動

Docker Composeを使用して、プロキシとSelenium Gridを起動します。

```bash
cd src
docker-compose up --build --force-recreate
```

- **Mitmproxy**: ポート 8080 で待受。`url_map.json` にあるURLはローカルファイルを返し、それ以外は 404 を返します。
- **Selenium Hub**: http://localhost:4444/wd/hub

## 4. Seleniumクライアントの設定

箱庭環境に対してスクレイピングを行う場合、以下の設定が必要です。

### Python (Selenium) の設定例

```python
from selenium import webdriver

# 1. Selenium Grid (Hub) への接続
HUB_URL = "http://localhost:4444/wd/hub"

options = webdriver.ChromeOptions()

# 2. プロキシの設定 (コンテナ内のmitmproxyを指定)
options.add_argument('--proxy-server=mitmproxy:8080')

# 3. SSLエラーの無視 (mitmproxyの証明書対策)
options.add_argument('--ignore-certificate-errors')
options.add_argument('--ignore-ssl-errors')

driver = webdriver.Remote(
    command_executor=HUB_URL,
    options=options
)

driver.get("https://www.pref.kanagawa.jp/index.html")
```

## 5. 評価と指標計算

評価実行後、以下の手順で「再現率（Recall）」と「帯域幅（Bandwidth）」を計算できます。

### 実行手順

1. **評価の実行**:
   `random_crawler.py` などのエージェントをDocker内で実行します。
   （`src/batch_app` にコードを配置し、`docker-compose` で実行）

   ```bash
   # ログ保存用ディレクトリの作成（日時）
   LOG_DIR="logs/$(date +%Y%m%d_%H%M%S)"
   mkdir -p "$LOG_DIR"
   
   # 1. 統合ログの回収 (mitmproxy)
   docker exec mitmproxy cat /tmp/actions.log > "$LOG_DIR/actions.log"
   
   # 2. URLマップのコピー (評価用)
   cp src/url_map.json "$LOG_DIR/"
   
   # 3. 重要URLリストのコピー (あれば)
   if [ -f "src/important_urls.txt" ]; then
       cp src/important_urls.txt "$LOG_DIR/"
   fi
   ```

3. **指標の計算**:
   ディレクトリパスを指定して `src/evaluate.py` を実行します。

   ```bash
   uv run src/evaluate.py "$LOG_DIR"
   ```
   ※ `$LOG_DIR` 内の `actions.log`, `url_map.json` 等が自動的に読み込まれます。

## 6. ログファイル仕様

システムが出力する主要なファイルの説明です。

| ファイル名 | 生成元 | 説明 | 形式 |
| :--- | :--- | :--- | :--- |
| **`src/url_map.json`** | Recorder | アーカイブされたURLとファイルパスの対応表。<br>正解データ（Ground Truth）として使用します。 | JSON<br>`{"http://...": "archives/a1/..."}` |
| **`actions.log`** | Mitmproxy | クローラーの全行動ログ（時系列）。<br>これを元にRecallとBandwidthを計算します。 | JSONL<br>`{"ts": 123.4, "type": "visit", "url": "..."}`<br>`{"ts": 123.5, "type": "bandwidth", "bytes": 1024, ...}` |
| **`src/important_urls.txt`** | User | 特に収集を確認したい重要URLのリスト（任意）。<br>評価スクリプトに渡すと個別Recallを計算します。 | Plain Text<br>（1行1URL） |

## 7. テストの実行

評価ロジックなどの単体テストを実行するには以下のコマンドを使用します。

```bash
# 依存パッケージ（pytest-covなど）のインストール
uv sync

# テスト実行（カバレッジ表示付き）
PYTHONPATH=src uv run pytest src/test_evaluate.py --cov=evaluate --cov-report=term-missing
```

### 評価指標の定義

*   **Recall (再現率)**:
    *   計算式: `(アーカイブ済みURL ∩ 実際にアクセスしたURL) / アーカイブ済みURL総数`
    *   意味: クローラーが箱庭内の「正解データ」をどれだけ網羅できたか。
*   **Bandwidth (帯域幅)**:
    *   Mitmproxyがクライアントに返したレスポンス（ヘッダ＋ボディ）の総バイト数。
    *   意味: クローリングの効率性（無駄な通信をしていないか）。
