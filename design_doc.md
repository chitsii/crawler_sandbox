# インテリジェントクローラー精度評価システム（Bounded Sandbox）設計書

## 1. プロジェクト概要

### 1.1 目的
インテリジェントクローラー（AIエージェント）の品質評価において、単なるロジックの単体テストではなく、サイト全体に対する「探索能力」と「判断精度」を定量的に計測する。

具体的には以下の指標を計測可能とすることを目標とする：
- **再現率（Recall）**: サイト内に存在するターゲット情報（正解データ）のうち、AIがいかに漏れなく発見できたか。
- **効率性（Efficiency）**: ゴール到達までに要したステップ数や、無駄な遷移の少なさ。
- **堅牢性（Robustness）**: 未知のURLや予期せぬエラー（404等）に対するハンドリング能力。

### 1.2 アプローチ：Bounded Sandbox（広範囲アーカイブ）
本番サーバーに対する負荷や、コンテンツの動的な変化（在庫切れ等）によるノイズを排除するため、ターゲットサイトの状態をある一時点「スナップショット」としてローカルに保存し、その「箱庭」の中でAIを動作させる。

## 2. アーキテクチャ

既存のSelenium資産およびバッチ運用環境との親和性を考慮し、**Dockerコンテナとプロキシサーバー**を用いた構成を採用する。これにより、テスト実行コード（クライアント）側の大幅な改修を避けることができる。

### 2.1 システム構成図 (Docker on EC2/Local)

すべてのコンポーネントをDocker Composeで管理し、ポータブルなテスト環境を実現する。

```mermaid
graph LR
    subgraph Docker Network [sandbox-net]
        Client[Batch App<br>(Client Logic)] -- 1. WebDriver Command --> Hub[Selenium Hub]
        Hub -- 2. Control --> Node[Selenium Node<br>(Chrome/Firefox)]
        Node -- 3. HTTP Request (via Proxy) --> Proxy[mitmproxy<br>(箱庭サーバー)]
        Proxy -- 4. Read File --> Storage[(Archives<br>HTML Files)]
    end
```

### 2.2 コンポーネント詳細

#### (1) Recorder（アーカイブ作成ツール）
事前に実行し、テストデータを作成する機能。
*   **技術**: Python + Playwright
*   **役割**:
    *   ターゲットサイトを深さ優先/幅優先で巡回（Spidering）。
    *   SPA等の動的コンテンツに対応するため、JS実行後の**Computed DOM**（`page.content()`）を保存。
    *   URLと保存ファイルパスの対応表（`url_map.json`）を生成。
    *   URLの**正規化**（フラグメント除去、末尾スラッシュ統一）を行い、重複を排除。

#### (2) Mitmproxy（箱庭プロキシ）
テスト実行時に稼働し、インターネットの代わりとなるサーバー。
*   **技術**: mitigate (Python Scripting)
*   **役割**:
    *   ブラウザからの全トラフィックをインターセプト。
    *   リクエストURLを正規化し、`url_map.json` と照合。
    *   **Hit**: ローカルのHTMLファイルをレスポンスとして返却（ステータス 200）。
    *   **Miss**: 外部通信をブロックし、**404 Not Found** を返却。これによってAIのエラー耐性をテストする。

#### (3) Selenium Grid（実行環境）
*   **技術**: Selenium Hub / Node
*   **設定**:
    *   ブラウザ起動オプションにて `--proxy-server` を mitmproxy に向ける。
    *   SSL証明書エラーを無視する設定 (`ignore-certificate-errors`) を適用。

#### (4) Batch App（AIエージェント）
*   **技術**: 既存のPythonアプリケーション
*   **変更点**: プロキシ経由でアクセスするためのドライバー設定のみ変更。ロジック本体は本番用コードをそのまま利用可能。

## 3. 実装仕様

### 3.1 ディレクトリ構成案

```text
/project_root/
├── docker-compose.yml       # 全体の構成定義
├── archives/                # [成果物] HTMLファイル群
├── url_map.json             # [成果物] URLマップ
├── mitmproxy/
│   └── sandbox_addon.py     # プロキシの挙動制御スクリプト
└── batch_app/
    └── main.py              # AIエージェント（Selenium利用）
```

### 3.2 URL正規化ルール (Normalization)
RecorderとMitmproxyで共通の正規化ロジックを使用すること。

*   **Scheme**: `http` / `https` の区別を吸収（あるいは統一）。
*   **Fragment**: `#section` などのフラグメントは除去（サーバーリクエストに関係ないため）。
*   **Slash**: 末尾の `/` の有無を統一（例: 常に削除）。
*   **Query**: ソート順など、コンテンツの実質的な変化に関わらないパラメータは除外ルールを設ける（無限クロール防止）。

## 4. 開発・運用フロー

1.  **Recording Phase**:
    *   開発者がローカル環境等で `Recorder` スクリプトを実行。
    *   ターゲットドメインを巡回し、`archives/` と `url_map.json` を生成。
2.  **Deployment Phase**:
    *   生成されたアーカイブデータをDocker環境（EC2等）のボリュームマウントパスに配置。
3.  **Testing Phase**:
    *   `docker-compose up` で環境を立ち上げ。
    *   Batch Appを実行し、AIの探索ログを収集。
    *   収集したログと `url_map.json`（正解データ）を比較し、再現率を算出。

## 5. 考慮事項

*   **HTTPS/SSL**: mitmproxyは自己署名証明書を使用するため、Selenium側でセキュリティ警告を無視する設定が必須。
*   **動的API**: 現在の設計は「HTMLのスナップショット」のみを対象としている。API（JSON）や画像の動的生成が必要な場合は、Recorderの保存ロジック拡張が必要。
*   **リソース**: ブラウザとプロキシを複数コンテナで動かすため、Dockerホストには十分なメモリ（4GB以上推奨）を割り当てること。
