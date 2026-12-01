#!/usr/bin/env python3
"""
ggrks / fetch.py
リンクが生きてるかを確認するだけのスクリプト(Python標準ライブラリのみ)

使い方:
    python fetch.py https://example.com https://example.org/foo
    python fetch.py -f urls.txt          # 1行1URLのファイルから読む
    python fetch.py --timeout 15 URL...  # タイムアウト秒を変える(既定10秒)

出力(標準出力にJSON配列):
    [
      {"url": "...", "status": "alive",   "code": 200, "reason": "OK"},
      {"url": "...", "status": "dead",    "code": 404, "reason": "Not Found"},
      {"url": "...", "status": "blocked", "code": 403, "reason": "Forbidden"}
    ]

status の意味:
    alive   … 2xx / 3xx。生きてる
    dead    … 404 / 410 / ドメインが存在しない。明確に死んでる → ソースからもまとめからも消す
    blocked … アクセス確認不能。403 / 429 / タイムアウト / 5xx / DNSの一時的な失敗 / その他
              → 消さずにユーザーに確認をお願いする
              (名前はblockedだが、弾かれた場合だけでなく「確認できなかった」全般を含む)
"""

import argparse
import json
import socket
import ssl
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

DEAD_CODES = {404, 410}

# bot弾きを少しでも減らすため、普通のブラウザっぽいヘッダーにする
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en;q=0.8",
}


def classify_code(code):
    if 200 <= code < 400:
        return "alive"
    if code in DEAD_CODES:
        return "dead"
    return "blocked"


# 「そのドメインは存在しない」を表すDNSエラー番号(恒久的な失敗)
# EAI_AGAIN(今ちょっと答えられない)などの一時的な失敗はここに入れない
PERMANENT_DNS_ERRNOS = {
    getattr(socket, "EAI_NONAME", None),  # 名前が見つからない
    getattr(socket, "EAI_NODATA", None),  # 名前はあるがアドレスが無い(環境によっては無い定数)
    11001,  # Windows: WSAHOST_NOT_FOUND
    11004,  # Windows: WSANO_DATA
} - {None}


def dns_error_kind(err):
    """URLErrorの中身がDNS失敗なら "permanent" か "temporary" を返す。DNS失敗でなければ None"""
    reason = getattr(err, "reason", None)
    if not isinstance(reason, socket.gaierror):
        return None
    if reason.errno in PERMANENT_DNS_ERRNOS:
        return "permanent"
    return "temporary"


def is_timeout(err):
    reason = getattr(err, "reason", err)
    return isinstance(reason, (socket.timeout, TimeoutError))


def request(url, method, timeout):
    req = urllib.request.Request(url, headers=HEADERS, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.status, res.reason


def check(url, timeout):
    result = {"url": url}

    # まずHEADで軽く確認。HEADを嫌うサイトもあるので、ダメならGETでやり直す
    for method in ("HEAD", "GET"):
        try:
            code, reason = request(url, method, timeout)
            result.update(status=classify_code(code), code=code, reason=reason)
            return result

        except urllib.error.HTTPError as e:
            # HEADにだけ変なコード(405/403/404など)を返すサイトがあるので、GETでもう一回見る
            # ただし429(アクセスしすぎ)のときは追い打ちせず、そのまま判定不能にする
            if method == "HEAD" and e.code != 429:
                continue
            result.update(status=classify_code(e.code), code=e.code, reason=str(e.reason))
            return result

        except urllib.error.URLError as e:
            dns = dns_error_kind(e)
            if dns == "permanent":
                result.update(status="dead", code=None, reason="DNS: domain not found")
            elif dns == "temporary":
                result.update(status="blocked", code=None, reason=f"DNS: temporary failure ({e.reason})")
            elif is_timeout(e):
                result.update(status="blocked", code=None, reason="timeout")
            elif isinstance(e.reason, ssl.SSLError):
                result.update(status="blocked", code=None, reason=f"SSL error: {e.reason}")
            else:
                result.update(status="blocked", code=None, reason=str(e.reason))
            return result

        except (socket.timeout, TimeoutError):
            result.update(status="blocked", code=None, reason="timeout")
            return result

        except ValueError as e:
            # URLの形がおかしい(http:// が無いなど)
            result.update(status="dead", code=None, reason=f"invalid URL: {e}")
            return result

        except Exception as e:  # 想定外はとりあえず判定不能扱い
            result.update(status="blocked", code=None, reason=f"{type(e).__name__}: {e}")
            return result

    return result


def main():
    parser = argparse.ArgumentParser(description="リンクの生存確認(alive / dead / blocked)")
    parser.add_argument("urls", nargs="*", help="確認したいURL")
    parser.add_argument("-f", "--file", help="1行1URLのテキストファイル")
    parser.add_argument("--timeout", type=float, default=10.0, help="タイムアウト秒(既定10)")
    parser.add_argument("--workers", type=int, default=8, help="同時に確認する数(既定8)")
    args = parser.parse_args()

    urls = list(args.urls)
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            urls += [line.strip() for line in f if line.strip() and not line.startswith("#")]

    if not urls:
        parser.print_help()
        sys.exit(1)

    # 重複は1回だけ見る(順番は保つ)
    urls = list(dict.fromkeys(urls))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda u: check(u, args.timeout), urls))

    # Windowsのコンソールでも文字化けしないよう、UTF-8で出す
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
