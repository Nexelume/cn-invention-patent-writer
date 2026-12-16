"""Download one public HTTPS document into a caller-owned temporary directory."""
import ipaddress
import re
import socket
import ssl
import tempfile
import time
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit
from urllib.request import getproxies, proxy_bypass


_LIMIT = 32 * 1024 * 1024
_HTML = {"text/html", "application/xhtml+xml"}
_TUNNEL_SITES = frozenset({
    "aes.org", "arxiv.org", "doi.org", "papers.nips.cc", "patentimages.storage.googleapis.com",
    "patents.google.com", "pmc.ncbi.nlm.nih.gov", "proceedings.mlr.press", "riunet.upv.es",
    "web.eecs.umich.edu", "www.cnipa.gov.cn", "www.cs.cmu.edu", "www.isca-archive.org",
    "www.jstage.jst.go.jp",
})


def _url(value):
    if not isinstance(value, str) or not value or len(value) > 8192 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        raise ValueError("原文链接无效")
    u = urlsplit(value)
    if (u.scheme != "https" or not u.hostname or u.port not in (None, 443)
            or ("." + u.hostname.rstrip(".")).endswith((".localhost", ".local", ".internal"))
            or u.username is not None or "%" in u.hostname
            or any(re.search(r"token|password|api[_-]?key|signature|credential|sessionid|authorization",
                             key, re.I) for key, _ in parse_qsl(u.query, keep_blank_values=True))):
        raise ValueError("只允许无需凭据的公开 HTTPS 链接")
    return u


class _PublicConnection(HTTPSConnection):
    def connect(self):
        # Resolve once, then connect to the exact checked sockaddr. The original
        # hostname remains the TLS identity. No proxy, cookie jar or netrc.
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        for *_, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                    or ip.is_link_local or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))):
                raise ValueError("拒绝非公网地址")
        error = OSError("域名无可用地址")
        for family, kind, proto, _, address in addresses[:4]:
            try:
                with socket.socket(family, kind, proto) as raw:
                    raw.settimeout(self.timeout)
                    raw.connect(address)
                    self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError as exc:
                error = exc
        raise error


def _connection(host):
    # Only a system-configured local CONNECT relay may resolve these exact
    # publication hosts. TLS still authenticates the destination, not the relay.
    context = ssl.create_default_context()
    if host in _TUNNEL_SITES and not proxy_bypass(host):
        proxy = urlsplit(getproxies().get("https", ""))
        if (proxy.scheme == "http" and proxy.hostname in {"localhost", "127.0.0.1", "::1"}
                and proxy.username is None and proxy.port and proxy.path in {"", "/"}
                and not proxy.query and not proxy.fragment):
            conn = HTTPSConnection(proxy.hostname, port=proxy.port, timeout=10, context=context)
            conn.set_tunnel(host, 443)
            return conn
    return _PublicConnection(host.encode("idna").decode("ascii"), port=443,
                             timeout=10, context=context)


def _fetch(url):
    deadline = time.monotonic() + 45
    for _ in range(6):
        u = _url(url)
        conn = _connection(u.hostname)
        target = quote(u.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if u.query:
            target += "?" + quote(u.query, safe="/?%:@!$&'()*+,;=-._~")
        try:
            if time.monotonic() > deadline:
                raise ValueError("下载超时")
            conn.request("GET", target, headers={"User-Agent": "PatentLibrary/1.0",
                                                 "Accept-Encoding": "identity"})
            with conn.getresponse() as r:
                if r.status in {301, 302, 303, 307, 308} and r.getheader("Location"):
                    url = urljoin(url, r.getheader("Location"))
                    continue
                if r.status != 200 or r.getheader("Content-Range"):
                    raise ValueError(f"未取得完整原文，HTTP {r.status}")
                if r.getheader("Content-Encoding", "identity").lower() != "identity":
                    raise ValueError("不接受压缩响应")
                mime = r.headers.get_content_type()
                if not r.getheader("Content-Type") or mime not in _HTML | {
                        "application/pdf", "application/octet-stream", "text/plain"}:
                    raise ValueError("只支持 PDF、网页和纯文本")
                limit = _LIMIT if mime.startswith("application/") and mime not in _HTML else _LIMIT // 4
                if r.length is not None and r.length > limit:
                    raise ValueError("响应超过大小限制")
                data = bytearray()
                while chunk := r.read1(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("响应超过大小限制")
                    if time.monotonic() > deadline:
                        raise ValueError("下载超时")
                if r.length:
                    raise ValueError("响应不完整")
                return url, mime, r.headers.get_content_charset(), bytes(data)
        finally:
            conn.close()
    raise ValueError("跳转次数超过限制")


class _Page(HTMLParser):
    skip = {"script", "style", "template", "svg", "iframe", "noscript", "object"}
    blocks = set("title p div h1 h2 h3 h4 h5 h6 br li tr section article pre".split())

    def __init__(self, base):
        super().__init__()
        self.base, self.parts, self.pdf, self.hidden = base, [], {}, 0

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.hidden += 1
        if self.hidden:
            return
        if tag in self.blocks:
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append(" ")
        a = dict(attrs)
        href = a.get("href") or a.get("content")
        if href and len(self.pdf) < 24:
            try:
                link = urljoin(self.base, href)
                u = _url(link)
                if (unquote(u.path).lower().endswith(".pdf") or a.get("name") == "citation_pdf_url"
                        or a.get("type") == "application/pdf"):
                    self.pdf[link] = None
            except ValueError:
                pass

    def handle_endtag(self, tag):
        if tag in self.skip:
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def _document(url, mime, charset, data, want_pdf):
    if mime in {"application/pdf", "application/octet-stream"}:
        if not re.match(rb"%PDF-[12]\.\d", data) or b"%%EOF" not in data[-2048:]:
            raise ValueError("PDF 文件头或结束标记无效")
        return ".pdf", data
    if want_pdf or unquote(urlsplit(url).path).lower().endswith(".pdf"):
        raise ValueError("原文 PDF 链接返回了网页或文本")
    meta = re.search(rb"""charset\s*=\s*['"]?([\w.-]+)""", data[:2048], re.I)
    encoding = (charset or (meta[1].decode("ascii") if meta else "utf-8-sig")).lower()
    if encoding not in {"utf-8", "utf-8-sig", "utf8", "us-ascii", "gbk", "gb2312", "gb18030",
                        "big5", "iso-8859-1", "windows-1252"}:
        raise ValueError("不支持该文本编码")
    text = data.decode(encoding)
    links = ""
    if mime in _HTML or re.match(r"\s*<(?:!doctype html|html|head|body)\b", text, re.I):
        page = _Page(url)
        page.feed(text)
        page.close()
        text = "\n".join(x.strip() for x in "".join(page.parts).splitlines() if x.strip())
        if page.pdf:
            links = "\n\nPDF 链接（未下载）\n" + "\n".join(page.pdf)
    if not text.strip() or "\0" in text or re.search(
            r"access denied|just a moment|verify (?:that )?you are human|captcha|enable javascript"
            r"|unusual traffic|robot check|request blocked|sign in to continue|安全验证|访问被拒绝|请输入验证码",
            text[:600], re.I):
        raise ValueError("内容为空、无法读取或遇到访问验证")
    return ".txt", (text.strip() + links + "\n").encode("utf-8")


def download(url: str, directory: Path) -> Path:
    """Return a temporary PDF or UTF-8 text. Raise ValueError on remote failure."""
    try:
        want_pdf = unquote(_url(url).path).lower().endswith(".pdf")
        suffix, data = _document(*_fetch(url), want_pdf)
    except (OSError, HTTPException, UnicodeError) as exc:
        raise ValueError(f"无法安全取得原文（{type(exc).__name__}）") from exc
    with tempfile.NamedTemporaryFile(dir=directory, suffix=suffix, delete=False) as stream:
        stream.write(data)
    return Path(stream.name)
