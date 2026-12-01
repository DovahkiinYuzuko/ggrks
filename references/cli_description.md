# cli_description

ソースのリンクが生きているかを確認するスクリプト。
要:Python 3 (標準lib)

## 実行方法

絶対パス
```bash
python PATH/to/<skill_directory>/scripts/fetch.py <URL> [<URL> ...]
python PATH/to/<skill_directory>/scripts/fetch.py -f <URLリストのファイル>
```

- URL は何本でも並べられる。
- `-f` を使うと、1行1URLのテキストファイルから読む。空行と `#` で始まる行は無視する。
- URL 引数と `-f` は一緒に使ってもいい。
- 同じ URL が複数あっても確認は1回だけ。

## オプション

| オプション | 既定値 | 意味 |
|---|---|---|
| `-f`, `--file` | なし | URLリストのファイル |
| `--timeout` | 10 | 1本あたりのタイムアウト(秒) |
| `--workers` | 8 | 同時に確認する本数 |

## 出力

標準出力に JSON 配列を出す。順番は入力した URL の順番と同じ。

```json
[
  {"url": "https://example.com", "status": "alive", "code": 200, "reason": "OK"},
  {"url": "https://example.com/old", "status": "dead", "code": 404, "reason": "Not Found"},
  {"url": "https://example.org", "status": "blocked", "code": 403, "reason": "Forbidden"},
  {"url": "https://slow.example.net", "status": "blocked", "code": null, "reason": "timeout"}
]
```

- `code` は HTTP ステータスコード。DNS 失敗やタイムアウトなど、サーバーから返事がなかったときは `null`。
- `reason` は理由の短い説明。

## status ごとの対応

| status | どんなとき | どうするか |
|---|---|---|
| `alive` | 2xx / 3xx | ソースに載せる |
| `dead` | 404 / 410 / ドメインが存在しない / URL の形がおかしい | **ソースからもまとめからも消す** |
| `blocked` | 403 / 429 / タイムアウト / 5xx / SSL エラー / DNS の一時的な失敗 / その他 | **消さない。**「アクセスを確認できなかった」とユーザーに伝えて、確認をお願いする |

`blocked` は「アクセス確認不能」という意味で、「死んでいる」という意味ではない。bot 避けで弾かれた場合だけでなく、サーバーの混雑や回線・DNS の一時的な不調も含む。ブラウザでは普通に開けることが多い。

DNS の失敗は2種類に分けている。

- 「そのドメインは存在しない」→ `dead`
- 「今ちょっと DNS が答えられない」(一時的な失敗)→ `blocked`

## 動作の流れ

```
URL を受け取る
  ↓
HEAD リクエスト(本文なしの軽い確認)
  ↓ 成功 → そのステータスで判定
  ↓ 429(アクセスしすぎ)→ 追い打ちせず、そのまま blocked
  ↓ それ以外の HTTP エラー → GET でもう一回(HEAD にだけ変な返事をするサイトがあるため)
  ↓
alive / dead / blocked のどれかに分類
```

## 注意

- ブラウザに近い User-Agent を送っているが、それでも bot 判定で `blocked` になるサイトはある。
- 実行する環境のネットワークが制限されていると(プロキシや許可リストなど)、全部 `blocked` になることがある。そのときはスクリプトではなく環境側の問題なので、ユーザーにそう伝える。
