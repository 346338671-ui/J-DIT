#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
J-DIT Workbench — 数据完整性校验后端
====================================
独立 HTTP 服务，提供文件系统扫描、xxHash3/MD5 哈希、MHL 解析、比对功能。

校验策略（三层）:
  第一层：文件数量 + 字节数比对（秒级~分钟级）
  第二层：xxHash3 哈希（比 MD5 快 10-15 倍，碰撞率 2^-64）
  第三层：MHL 读取（Silverstack/ShotPut Pro 已生成的 MD5，零计算）

端点:
  GET  /                         → 静态 HTML（注入本次启动的访问令牌）
  GET  /ping                     → 健康检查（不含敏感信息）
  POST /api/select_folder        → 原生文件夹选择对话框（需令牌）
  POST /api/scan                 → 递归扫描文件夹（需令牌）
  POST /api/compare              → 比对源与目标（需令牌；async=true 时后台运行）
  GET  /api/compare/status       → 查询比对进度（需令牌）
  GET  /api/compare/result       → 取比对结果（需令牌）
  POST /api/compare/cancel       → 取消比对（需令牌）
  POST /api/hash/start           → 启动哈希计算任务（需令牌）
  GET  /api/hash/status          → 查询哈希进度（需令牌）
  POST /api/mhl/parse            → 解析 MHL 文件（需令牌）
  POST /api/mhl/create           → 生成 ASC MHL v2.0 历史清单（需令牌）

安全说明（v2.4 起）:
  服务只绑 127.0.0.1，且 /api/* 必须携带启动时随机生成的令牌
  （X-JDIT-Token 头，令牌只注入本服务自己发出的页面），同时校验
  Host 与 Origin。任意第三方网页无法再调用本地接口扫描文件系统。

作者: Jamie
J-DIT Workbench - data-integrity verification backend. Standalone HTTP service for filesystem
scanning, xxHash3/MD5 hashing, MHL parsing and comparison. Three layers: (1) file count + byte
size, (2) xxHash3 (10-15x faster than MD5), (3) MHL reading (existing Silverstack/ShotPut Pro
MD5, zero compute). Endpoints: GET / static HTML (token injected), GET /ping health check, POST
/api/select_folder, /api/scan, /api/compare (+status/result/cancel), /api/hash/start (+status),
/api/mhl/parse, /api/mhl/create (all /api/* need the token). Security (v2.4+): binds 127.0.0.1
only, /api/* requires the per-launch random token (X-JDIT-Token, injected only into pages this
service serves), Host and Origin checked; third-party pages can no longer call the local API to
scan the filesystem. Author: Jamie.
"""
import os
import sys
import json
import time
import hmac
import secrets
import hashlib
import threading
import subprocess
import socket
from datetime import datetime, timezone
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

VERSION = "2.5"

# ============================================================
# 哈希引擎：优先 xxHash3（快 10-15 倍），fallback MD5
# Hash engine: prefer xxHash3 (10-15x faster), fall back to MD5.
# ============================================================
try:
    import xxhash
    _HAS_XXHASH = True
except ImportError:
    xxhash = None
    _HAS_XXHASH = False

# 无 xxhash 库时纯 Python 兜底（见下方 pure_xxhash），哈希引擎不再降级 MD5
# Without the xxhash library the pure-Python fallback below keeps the engine on
# xxHash3-128 instead of downgrading to MD5.
_HASH_NAME = "xxHash3-128"
_HASH_ALGO = "xxh3_128"

# MHL 里可能出现的哈希算法名 → 内部键
# Hash algorithm names seen in MHL -> internal keys.
_HASH_ALIASES = {
    "md5": "md5",
    "sha1": "sha1",
    "sha256": "sha256",
    "xxh64": "xxh64", "xxhash64": "xxh64", "xxh64be": "xxh64",
    "xxh3": "xxh3_64", "xxh3_64": "xxh3_64",
    "xxh128": "xxh3_128", "xxhash128": "xxh3_128",
    "xxh3_128": "xxh3_128", "xxh3-128": "xxh3_128",
}


def normalize_hash_algo(name):
    if not name:
        return None
    return _HASH_ALIASES.get(str(name).strip().lower().replace(" ", ""))



# 纯 Python xxHash 兜底（XXH64 / XXH3-64 / XXH3-128，seed 0、默认 secret）：本机没装
# xxhash 库时也能验别人（tuu/Silverstack 等）默认写的 xxh3 清单，不再降级 md5；
# 有库时仍走原生库（快得多，纯 Python 约 4MB/s 只作兜底）。按 xxHash 规格
# doc/xxhash_spec.md v0.2.0 实现，已用 tuu 官方示例三文件哈希核对一致。
# Pure-Python xxHash fallback (XXH64 / XXH3-64 / XXH3-128, seed 0, default secret): without
# the xxhash library, xxh3 manifests written by other tools (tuu/Silverstack etc.) still
# verify instead of downgrading to md5; the native library stays preferred when present
# (far faster; pure Python runs ~4MB/s and is only a fallback). Implemented from the
# xxHash specification doc/xxhash_spec.md v0.2.0, checked against tuu's example hashes.
# Implemented from the xxHash specification (doc/xxhash_spec.md v0.2.0).
_MASK = (1 << 64) - 1
_P32_1, _P32_2, _P32_3 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D
_P64_1 = 0x9E3779B185EBCA87
_P64_2 = 0xC2B2AE3D27D4EB4F
_P64_3 = 0x165667B19E3779F9
_P64_4 = 0x85EBCA77C2B2AE63
_P64_5 = 0x27D4EB2F165667C5
_PMX1 = 0x165667919E3779F9
_PMX2 = 0x9FB21C651E98DF25
_SECRET = bytes([
    0xb8,0xfe,0x6c,0x39,0x23,0xa4,0x4b,0xbe,0x7c,0x01,0x81,0x2c,0xf7,0x21,0xad,0x1c,
    0xde,0xd4,0x6d,0xe9,0x83,0x90,0x97,0xdb,0x72,0x40,0xa4,0xa4,0xb7,0xb3,0x67,0x1f,
    0xcb,0x79,0xe6,0x4e,0xcc,0xc0,0xe5,0x78,0x82,0x5a,0xd0,0x7d,0xcc,0xff,0x72,0x21,
    0xb8,0x08,0x46,0x74,0xf7,0x43,0x24,0x8e,0xe0,0x35,0x90,0xe6,0x81,0x3a,0x26,0x4c,
    0x3c,0x28,0x52,0xbb,0x91,0xc3,0x00,0xcb,0x88,0xd0,0x65,0x8b,0x1b,0x53,0x2e,0xa3,
    0x71,0x64,0x48,0x97,0xa2,0x0d,0xf9,0x4e,0x38,0x19,0xef,0x46,0xa9,0xde,0xac,0xd8,
    0xa8,0xfa,0x76,0x3f,0xe3,0x9c,0x34,0x3f,0xf9,0xdc,0xbb,0xc7,0xc7,0x0b,0x4f,0x1d,
    0x8a,0x51,0xe0,0x4b,0xcd,0xb4,0x59,0x31,0xc8,0x9f,0x7e,0xc9,0xd9,0x78,0x73,0x64,
    0xea,0xc5,0xac,0x83,0x34,0xd3,0xeb,0xc3,0xc5,0x81,0xa0,0xff,0xfa,0x13,0x63,0xeb,
    0x17,0x0d,0xdd,0x51,0xb7,0xf0,0xda,0x49,0xd3,0x16,0x55,0x26,0x29,0xd4,0x68,0x9e,
    0x2b,0x16,0xbe,0x58,0x7d,0x47,0xa1,0xfc,0x8f,0xf8,0xb8,0xd1,0x7a,0xd0,0x31,0xce,
    0x45,0xcb,0x3a,0x8f,0x95,0x16,0x04,0x28,0xaf,0xd7,0xfb,0xca,0xbb,0x4b,0x40,0x7e,
])

def _u64(b, o=0):
    return int.from_bytes(b[o:o+8], "little")
def _u32(b, o=0):
    return int.from_bytes(b[o:o+4], "little")
def _rot(x, r):
    return ((x << r) | (x >> (64 - r))) & _MASK
def _avalanche(x):
    x ^= x >> 37; x = x * _PMX1 & _MASK; x ^= x >> 32
    return x
def _avalanche64(x):
    x ^= x >> 33; x = x * _P64_2 & _MASK
    x ^= x >> 29; x = x * _P64_3 & _MASK
    x ^= x >> 32
    return x
def _bswap32(x):
    return int.from_bytes(x.to_bytes(4, "little"), "big")
def _bswap64(x):
    return int.from_bytes(x.to_bytes(8, "little"), "big")

class _Xxh64:
    def __init__(self):
        self.acc = [(_P64_1 + _P64_2) & _MASK, _P64_2, 0, (-_P64_1) & _MASK]
        self.buf = b""; self.total = 0
    def update(self, data):
        self.total += len(data)
        data = self.buf + data
        n = len(data) // 32 * 32
        for o in range(0, n, 32):
            for i in range(4):
                a = (self.acc[i] + _u64(data, o + i * 8) * _P64_2) & _MASK
                self.acc[i] = _rot(a, 31) * _P64_1 & _MASK
        self.buf = data[n:]
    def _merge(self, acc, val):
        val = _rot(val * _P64_2 & _MASK, 31) * _P64_1 & _MASK
        acc ^= val
        return (acc * _P64_1 + _P64_4) & _MASK
    def hexdigest(self):
        if self.total >= 32:
            acc = (_rot(self.acc[0], 1) + _rot(self.acc[1], 7) +
                   _rot(self.acc[2], 12) + _rot(self.acc[3], 18)) & _MASK
            for a in self.acc:
                acc = self._merge(acc, a)
        else:
            acc = _P64_5
        acc = (acc + self.total) & _MASK
        rest = self.buf; o = 0
        while len(rest) - o >= 8:
            k = _rot(_u64(rest, o) * _P64_2 & _MASK, 31) * _P64_1 & _MASK
            acc ^= k
            acc = (_rot(acc, 27) * _P64_1 + _P64_4) & _MASK
            o += 8
        if len(rest) - o >= 4:
            acc ^= _u32(rest, o) * _P64_1 & _MASK
            acc = (_rot(acc, 23) * _P64_2 + _P64_3) & _MASK
            o += 4
        while o < len(rest):
            acc ^= rest[o] * _P64_5 & _MASK
            acc = _rot(acc, 11) * _P64_1 & _MASK
            o += 1
        return "%016x" % _avalanche64(acc)

def _mix16(data, off, secret_off):
    m = (_u64(data, off) ^ _u64(_SECRET, secret_off)) * \
        (_u64(data, off + 8) ^ _u64(_SECRET, secret_off + 8))
    return (m & _MASK) ^ (m >> 64)

def _xxh3_small_medium(data, bits):
    n = len(data); s = _SECRET
    if n == 0:
        if bits == 64:
            return _avalanche64(_u64(s, 56) ^ _u64(s, 64))
        return (_avalanche64(_u64(s, 64) ^ _u64(s, 72)),
                _avalanche64(_u64(s, 80) ^ _u64(s, 88)))
    if n <= 3:
        combined = data[-1] | (n << 8) | (data[0] << 16) | (data[n >> 1] << 24)
        low = ((_u32(s, 0) ^ _u32(s, 4)) & _MASK) ^ combined
        if bits == 64:
            return _avalanche64(low)
        c = _bswap32(combined)
        high = ((_u32(s, 8) ^ _u32(s, 12)) & _MASK) ^ (((c << 13) | (c >> 19)) & 0xFFFFFFFF)
        return (_avalanche64(low), _avalanche64(high & _MASK))
    if n <= 8:
        first, last = _u32(data, 0), _u32(data, n - 4)
        if bits == 64:
            combined = last | (first << 32)
            v = ((_u64(s, 8) ^ _u64(s, 16)) & _MASK) ^ combined
            v ^= _rot(v, 49) ^ _rot(v, 24)
            v = v * _PMX2 & _MASK
            v ^= (v >> 35) + n
            v = v * _PMX2 & _MASK
            v ^= v >> 28
            return v & _MASK
        combined = first | (last << 32)
        v = ((_u64(s, 16) ^ _u64(s, 24)) & _MASK) ^ combined
        m = v * ((_P64_1 + (n << 2)) & _MASK)
        low, high = m & _MASK, m >> 64
        high = (high + ((low << 1) & _MASK)) & _MASK
        low ^= high >> 3
        low ^= low >> 35
        low = low * _PMX2 & _MASK
        low ^= low >> 28
        return (low & _MASK, _avalanche(high))
    if n <= 16:
        first, last = _u64(data, 0), _u64(data, n - 8)
        if bits == 64:
            low = ((_u64(s, 24) ^ _u64(s, 32)) & _MASK) ^ first
            high = ((_u64(s, 40) ^ _u64(s, 48)) & _MASK) ^ last
            m = low * high
            v = (n + _bswap64(low) + high + ((m & _MASK) ^ (m >> 64))) & _MASK
            return _avalanche(v)
        val1 = ((_u64(s, 32) ^ _u64(s, 40)) & _MASK) ^ first ^ last
        val2 = ((_u64(s, 48) ^ _u64(s, 56)) & _MASK) ^ last
        m = val1 * _P64_1
        low = (m & _MASK) + ((n - 1) << 54)
        high = (m >> 64) + ((val2 >> 32) << 32) + (val2 & 0xFFFFFFFF) * _P32_2
        low &= _MASK; high &= _MASK
        low ^= _bswap64(high)
        m2 = low * _P64_2
        low = m2 & _MASK
        high = ((m2 >> 64) + high * _P64_2) & _MASK
        return (_avalanche(low), _avalanche(high))
    # 17..240
    if bits == 64:
        acc = n * _P64_1 & _MASK
        if n <= 128:
            rounds = ((n - 1) >> 5) + 1
            for i in range(rounds - 1, -1, -1):
                acc = (acc + _mix16(data, i * 16, i * 32)) & _MASK
                acc = (acc + _mix16(data, n - i * 16 - 16, i * 32 + 16)) & _MASK
        else:
            chunks = n >> 4
            for i in range(8):
                acc = (acc + _mix16(data, i * 16, i * 16)) & _MASK
            acc = _avalanche(acc)
            for i in range(8, chunks):
                acc = (acc + _mix16(data, i * 16, (i - 8) * 16 + 3)) & _MASK
            acc = (acc + _mix16(data, n - 16, 119)) & _MASK
        return _avalanche(acc)
    acc = [n * _P64_1 & _MASK, 0]
    def mix_two(o1, o2, soff):
        acc[0] = (acc[0] + _mix16(data, o1, soff)) & _MASK
        acc[1] = (acc[1] + _mix16(data, o2, soff + 16)) & _MASK
        acc[0] ^= (_u64(data, o2) + _u64(data, o2 + 8)) & _MASK
        acc[1] ^= (_u64(data, o1) + _u64(data, o1 + 8)) & _MASK
    if n <= 128:
        rounds = ((n - 1) >> 5) + 1
        for i in range(rounds - 1, -1, -1):
            mix_two(i * 16, n - i * 16 - 16, i * 32)
    else:
        chunks = n >> 5
        for i in range(4):
            mix_two(i * 32, i * 32 + 16, i * 32)
        acc[0] = _avalanche(acc[0]); acc[1] = _avalanche(acc[1])
        for i in range(4, chunks):
            mix_two(i * 32, i * 32 + 16, (i - 4) * 32 + 3)
        mix_two(n - 16, n - 32, 103)
    low = (acc[0] + acc[1]) & _MASK
    high = (acc[0] * _P64_1 + acc[1] * _P64_4 + n * _P64_2) & _MASK
    return (_avalanche(low), (-_avalanche(high)) & _MASK)

class _Xxh3:
    def __init__(self, bits):
        self.bits = bits
        self.buf = b""; self.total = 0; self.tail = b""
        self.acc = None
    def _accumulate(self, stripe, secret_off):
        for i in range(8):
            lane = _u64(stripe, i * 8)
            v = lane ^ _u64(_SECRET, secret_off + i * 8)
            self.acc[i ^ 1] = (self.acc[i ^ 1] + lane) & _MASK
            self.acc[i] = (self.acc[i] + (v & 0xFFFFFFFF) * (v >> 32)) & _MASK
    def _scramble(self):
        for i in range(8):
            a = self.acc[i]
            a ^= a >> 47
            a ^= _u64(_SECRET, 128 + i * 8)
            self.acc[i] = a * _P32_1 & _MASK
    def update(self, data):
        self.total += len(data)
        self.tail = (self.tail + data)[-64:]
        data = self.buf + data
        if self.acc is None:
            if len(data) <= 240:
                self.buf = data; return
            self.acc = [_P32_3, _P64_1, _P64_2, _P64_3,
                        _P64_4, _P32_2, _P64_5, _P32_1]
        while len(data) > 1024:
            for n in range(16):
                self._accumulate(data[n*64:(n+1)*64], n * 8)
            self._scramble()
            data = data[1024:]
        self.buf = data
    def _merge(self, init, secret_off):
        result = init
        for i in range(4):
            m = (self.acc[i*2] ^ _u64(_SECRET, secret_off + i * 16)) * \
                (self.acc[i*2+1] ^ _u64(_SECRET, secret_off + i * 16 + 8))
            result = (result + ((m & _MASK) ^ (m >> 64))) & _MASK
        return _avalanche(result)
    def hexdigest(self):
        if self.acc is None:
            r = _xxh3_small_medium(self.buf, self.bits)
            if self.bits == 64:
                return "%016x" % r
            return "%016x%016x" % (r[1], r[0])
        # last block (1..1024 bytes in buf) + last 64 bytes of whole input
        saved = list(self.acc)
        block = self.buf
        for n in range((len(block) - 1) // 64):
            self._accumulate(block[n*64:(n+1)*64], n * 8)
        self._accumulate(self.tail, 192 - 71)
        low = self._merge(self.total * _P64_1 & _MASK, 11)
        if self.bits == 64:
            self.acc = saved
            return "%016x" % low
        high = self._merge((~(self.total * _P64_2 & _MASK)) & _MASK, 192 - 75)
        self.acc = saved
        return "%016x%016x" % (high, low)

def pure_xxhash(algo):
    if algo == "xxh64":
        return _Xxh64()
    if algo == "xxh3":
        return _Xxh3(64)
    if algo == "xxh128":
        return _Xxh3(128)
    raise ValueError(algo)

def compute_hash_algo(filepath, algorithm=None, block_size=8 * 1024 * 1024):
    """按指定算法分块算哈希。xxhash 不可用时 xxh* 走纯 Python 兜底。
    Chunked hash with the given algorithm. Without xxhash, xxh* uses the pure-Python
    fallback.
    """
    algo = normalize_hash_algo(algorithm) or _HASH_ALGO
    if algo in ("xxh3_128", "xxh3_64", "xxh64"):
        pure_algo = {"xxh3_128": "xxh128", "xxh3_64": "xxh3"}.get(algo, algo)
        if _HAS_XXHASH:
            h = {"xxh3_128": xxhash.xxh3_128, "xxh3_64": xxhash.xxh3_64,
                 "xxh64": xxhash.xxh64}[algo]()
        else:
            h = pure_xxhash(pure_algo)
    elif algo in ("md5", "sha1", "sha256"):
        h = hashlib.new(algo)
    else:
        raise ValueError(f"不支持的哈希算法: {algorithm}")
    with open(filepath, "rb") as f:
        while True:
            block = f.read(block_size)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def compute_hash(filepath, block_size=8 * 1024 * 1024):
    return compute_hash_algo(filepath, _HASH_ALGO, block_size)

# ============================================================
# 配置
# Configuration
# ============================================================
PORT = 8765
# 本次启动的访问令牌：只注入本服务发出的页面，第三方网页拿不到
# Per-launch access token: injected only into pages this service serves; third-party pages cannot
# get it.
API_TOKEN = os.environ.get("J_DIT_TOKEN") or secrets.token_urlsafe(32)
_ALLOWED_HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}", f"[::1]:{PORT}"}
_ALLOWED_ORIGINS = {f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}",
                    f"http://[::1]:{PORT}"}
_MAX_BODY_BYTES = 1024 * 1024
_MAX_BACKUP_BYTES = 16 * 1024 * 1024
# 前端库本地化：libs/ 与 HTML 同目录，断网可用，不再依赖 CDN
# Frontend libs localized: libs/ beside the HTML, works offline, no CDN.
_LIB_WHITELIST = {
    'xlsx.full.min.js', 'pdf.min.js', 'pdf.worker.min.js',
    'jspdf.umd.min.js', 'jspdf.plugin.autotable.min.js', 'html2canvas.min.js',
}
# 项目数据自动备份目录（浏览器清缓存后可恢复）
# Project-data auto-backup directory (recoverable after browser cache clears).
if sys.platform == 'darwin':
    BACKUP_DIR = os.environ.get('J_DIT_BACKUP_DIR') or os.path.expanduser(
        '~/Library/Application Support/J-DIT Workbench/backups')
else:
    BACKUP_DIR = os.environ.get('J_DIT_BACKUP_DIR') or os.path.expanduser(
        '~/.local/share/j-dit-workbench/backups')
HTML_FILE = os.environ.get("J_DIT_HTML_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "J-DIT_Workbench.html")
LIBS_DIR = os.path.join(os.path.dirname(os.path.abspath(HTML_FILE)), 'libs')

# 排除的文件名/目录名（macOS 隐藏文件 + 系统目录）
# Excluded file/dir names (macOS hidden files + system dirs).
EXCLUDE_NAMES = {
    ".DS_Store",
    ".Spotlight-V100",
    ".Trashes",
    ".fseventsd",
    "Thumbs.db",
    "@__thumb",
    ".SYNOLOGY_JOURNAL_DATA",
}

EXCLUDE_PREFIXES = (
    "._",
    "._.",
)

FOLDER_PICKER_SCRIPT = '''
set chosenFolder to choose folder with prompt "选择要校验的文件夹"
return POSIX path of chosenFolder
'''

# ============================================================
# 文件系统扫描
# Filesystem scanning
# ============================================================
def scan_folder(root_path):
    """
    递归扫描文件夹，返回文件清单。
    
    返回: {
        "root": "/Volumes/CARD_A",
        "files": {
            "relative/path/to/file.mxf": {
                "size": 12345678,
                "mtime": 1700000000.0,
            },
            ...
        },
        "total_count": 1247,
        "total_size": 485632418816,
        "scan_time": 2.34
    }
    Recursively scan a folder; return {root, files: {relpath: {size, mtime}}, total_count,
    total_size, scan_time}.
    """
    start = time.time()
    files = {}
    total_count = 0
    total_size = 0
    errors = []          # 不可读/不可访问项：必须上报，不能静默跳过后仍判 pass / Unreadable/inaccessible entries must be reported, never silently skipped into a pass.
    root = os.path.abspath(root_path)

    def _on_walk_error(err):
        errors.append({"path": getattr(err, "filename", "") or root,
                       "error": str(err)})

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False,
                                                onerror=_on_walk_error):
        # 过滤排除目录（原地修改 dirnames 阻止 os.walk 递归进去）
        # Filter excluded dirs (mutate dirnames in place to stop os.walk descending).
        dirnames[:] = [d for d in dirnames
                       if d not in EXCLUDE_NAMES
                       and not any(d.startswith(p) for p in EXCLUDE_PREFIXES)]
        
        for fname in filenames:
            # MHL 是校验元数据而非素材本身：不参与文件比对（单独解析报告），
            # 否则两边 MHL 内容不同会被误报为数据差异
            # MHL is verification metadata, not material: excluded from file comparison
            # (parsed/reported separately), else differing MHL contents would be misreported as
            # data differences.
            if fname.lower().endswith('.mhl'):
                continue
            # 排除隐藏文件
            # Exclude hidden files.
            if fname in EXCLUDE_NAMES:
                continue
            if any(fname.startswith(p) for p in EXCLUDE_PREFIXES):
                continue
            
            fullpath = os.path.join(dirpath, fname)
            relpath = os.path.relpath(fullpath, root)
            
            try:
                stat = os.stat(fullpath, follow_symlinks=False)
                size = stat.st_size
                mtime = stat.st_mtime
            except (OSError, PermissionError) as e:
                errors.append({"path": relpath, "error": str(e)})
                continue

            # 跳过设备文件、管道等非常规文件（符号链接不跟随，单独记录）
            # Skip device files, pipes and other non-regular files (symlinks not followed,
            # recorded separately).
            if os.path.islink(fullpath):
                errors.append({"path": relpath, "error": "符号链接，未跟随校验"})
                continue
            if not os.path.isfile(fullpath):
                errors.append({"path": relpath, "error": "非常规文件，未校验"})
                continue
            
            files[relpath] = {"size": size, "mtime": mtime}
            total_count += 1
            total_size += size
    
    elapsed = time.time() - start
    return {
        "root": root,
        "files": files,
        "total_count": total_count,
        "total_size": total_size,
        "scan_time": round(elapsed, 3),
        "errors": errors[:500],
        "error_count": len(errors),
    }


# ============================================================
# 比对逻辑
# Comparison logic
# ============================================================
def build_tree(src_files, tgt_files, smart_match=False):
    """
    构建源 vs 目标的合并树形结构（单目标，保留兼容）。
    Build the merged source-vs-target tree (single target, compatibility kept).
    """
    return build_multi_tree(src_files, [tgt_files], smart_match)


def build_multi_tree(src_files, tgt_files_list, smart_match=False):
    """
    构建源 vs 多个目标的合并树形结构，用于前端左右并排对比。

    src_files: {relpath: {size, ...}}
    tgt_files_list: [{relpath: {size, ...}}, ...]  # 多个目标

    返回: [{name, type, src_size, targets: [{size, status, name}, ...], children?}]

    status: "match" | "mismatch" | "missing_tgt" | "missing_src"

    说明：
    - 文件按 basename 精确匹配（同名文件比大小）。
    - 文件夹先按 basename 精确匹配；若 basename 不同但内部文件签名完全一致，
      则按内容签名配对，target.name 记录目标实际文件夹名，并在前端显示为「⚠️名称不同」。
    - 文件夹的 status 由其子节点综合决定，不再因文件夹自身名称不同直接标记为 mismatch。
    Build the merged source-vs-multiple-targets tree for side-by-side frontend comparison.
    src_files: {relpath: {size,...}}; tgt_files_list: [{relpath: {size,...}}, ...]. Returns
    [{name, type, src_size, targets: [{size, status, name}], children?}], status in
    match|mismatch|missing_tgt|missing_src. Files match by exact basename (same name, compare
    size). Folders match by basename first; if basenames differ but inner file signatures are
    identical, pair by content signature, record the target's real folder name and show it as
    name-different in the frontend. Folder status derives from children, not from its own name
    difference.
    """
    n_targets = len(tgt_files_list)

    def _nested(files):
        """把 flat 的相对路径映射转成嵌套 dict
        Turn a flat relative-path map into a nested dict.
        """
        root = {}
        for relpath, info in files.items():
            parts = relpath.split("/")
            node = root
            for i, part in enumerate(parts):
                if part not in node:
                    node[part] = {"__children__": {}}
                if i == len(parts) - 1:
                    node[part]["__is_file__"] = True
                    node[part]["__size__"] = info["size"]
                    node[part]["__hash__"] = info.get("hash")
                    node[part]["__hash_algo__"] = info.get("hash_function")
                    node[part]["__hash_error__"] = info.get("hash_error")
                node = node[part]["__children__"]
        return root

    def _folder_sig(node):
        """文件夹内容签名：所有后代文件 basename 的 frozenset
        Folder content signature: frozenset of all descendant file basenames.
        """
        sig = set()
        for name, info in node.items():
            if info.get("__is_file__"):
                sig.add(name)
            else:
                sig.update(_folder_sig(info.get("__children__", {})))
        return frozenset(sig)

    def _status(src_info, tgt_info):
        src_sz = src_info["__size__"] if src_info else None
        tgt_sz = tgt_info["__size__"] if tgt_info else None
        if src_sz is not None and tgt_sz is not None:
            if src_sz != tgt_sz:
                return "mismatch"
            if src_info.get("__hash_error__") or tgt_info.get("__hash_error__"):
                return "hash_error"
            sh, th = src_info.get("__hash__"), tgt_info.get("__hash__")
            if sh and th and sh.lower() != th.lower():
                return "hash_mismatch"
            return "match"
        elif src_sz is not None:
            return "missing_tgt"
        else:
            return "missing_src"

    def _merge(src_dict, tgt_dicts):
        """递归合并 src_dict 与 n_targets 个目标 dict。
        Recursively merge src_dict with n_targets target dicts.
        """
        all_names = set(src_dict.keys())
        for td in tgt_dicts:
            all_names |= set(td.keys())

        file_names = {n for n in all_names
                      if (n in src_dict and src_dict[n].get("__is_file__"))
                      or any(n in td and td[n].get("__is_file__") for td in tgt_dicts)}
        folder_names = all_names - file_names

        items = []

        # === 文件：按 basename 精确匹配 ===
        # Files: exact basename match
        for name in sorted(file_names):
            src_info = src_dict.get(name)
            tgt_infos = [td.get(name) for td in tgt_dicts]
            src_size = src_info["__size__"] if src_info else None
            tgt_sizes = [ti["__size__"] if ti else None for ti in tgt_infos]
            tgt_statuses = [_status(src_info, ti) for ti in tgt_infos]
            items.append({
                "name": name,
                "type": "file",
                "src_size": src_size,
                "targets": [{"size": ts, "status": st, "name": name} for ts, st in zip(tgt_sizes, tgt_statuses)],
                "status": "match" if all(s == "match" for s in tgt_statuses) else "mismatch",
            })

        # === 文件夹：按 basename 优先匹配，签名兜底匹配 ===
        # 先建立每个目标文件夹的签名映射
        # Folders: basename match first, signature fallback. Build each target folder's signature
        # map first.
        tgt_sig_maps = []
        for ti in range(n_targets):
            sig_map = {}
            for name, node in tgt_dicts[ti].items():
                if name in file_names:
                    continue
                sig = _folder_sig(node.get("__children__", {}))
                sig_map.setdefault(sig, []).append(name)
            tgt_sig_maps.append(sig_map)

        # 记录每个目标中哪些文件夹已经被配对
        # Record which folders in each target are already paired.
        tgt_used = [set() for _ in range(n_targets)]

        for src_name in sorted(folder_names):
            if src_name not in src_dict:
                continue
            src_node = src_dict[src_name]
            src_sig = _folder_sig(src_node.get("__children__", {}))

            paired_target_names = []
            tgt_children_list = []
            for ti in range(n_targets):
                found = None
                # 1) 同名匹配
                # 1) same-name match
                if src_name in tgt_dicts[ti]:
                    found = src_name
                # 2) 签名匹配（找未使用的）
                # 2) signature match (find an unused one)
                elif src_sig in tgt_sig_maps[ti]:
                    available = [n for n in tgt_sig_maps[ti][src_sig] if n not in tgt_used[ti]]
                    if available:
                        found = available[0]
                if found is not None:
                    tgt_used[ti].add(found)
                paired_target_names.append(found)
                tgt_children_list.append(
                    tgt_dicts[ti][found].get("__children__", {}) if found else {}
                )

            children = _merge(src_node.get("__children__", {}), tgt_children_list)
            src_total = sum(c.get("src_size") or 0 for c in children)
            tgt_totals = [sum(c["targets"][ti]["size"] or 0 for c in children) for ti in range(n_targets)]

            # 文件夹本层状态由子节点状态综合决定
            # Folder status at this level derives from child statuses.
            tgt_statuses = []
            for ti in range(n_targets):
                child_statuses = [c["targets"][ti]["status"] for c in children]
                if all(s == "missing_src" for s in child_statuses):
                    tgt_statuses.append("missing_src")
                elif all(s == "missing_tgt" for s in child_statuses):
                    tgt_statuses.append("missing_tgt")
                elif all(s == "match" for s in child_statuses):
                    tgt_statuses.append("match")
                else:
                    tgt_statuses.append("mismatch")

            target_entries = [
                {"size": tgt_totals[ti], "status": tgt_statuses[ti], "name": paired_target_names[ti]}
                for ti in range(n_targets)
            ]

            all_child_match = all(c["status"] == "match" for c in children)
            items.append({
                "name": src_name,
                "type": "folder",
                "src_size": src_total,
                "targets": target_entries,
                "status": "match" if all_child_match else "mismatch",
                "children": children,
            })

        # === 未配对的目标文件夹（源中没有）===
        # Unpaired target folders (absent from source)
        for ti in range(n_targets):
            for tgt_name in sorted(tgt_dicts[ti].keys()):
                if tgt_name in file_names or tgt_name in tgt_used[ti]:
                    continue
                tgt_node = tgt_dicts[ti][tgt_name]
                empty_dicts = [{} for _ in range(n_targets)]
                empty_dicts[ti] = tgt_node.get("__children__", {})
                children = _merge({}, empty_dicts)
                tgt_totals = [sum(c["targets"][t]["size"] or 0 for c in children) for t in range(n_targets)]
                tgt_statuses = []
                for t in range(n_targets):
                    child_statuses = [c["targets"][t]["status"] for c in children]
                    if all(s == "missing_src" for s in child_statuses):
                        tgt_statuses.append("missing_src")
                    elif all(s == "missing_tgt" for s in child_statuses):
                        tgt_statuses.append("missing_tgt")
                    elif all(s == "match" for s in child_statuses):
                        tgt_statuses.append("match")
                    else:
                        tgt_statuses.append("mismatch")
                targets = [{"size": tgt_totals[t], "status": tgt_statuses[t], "name": tgt_name if t == ti else None} for t in range(n_targets)]
                items.append({
                    "name": tgt_name,
                    "type": "folder",
                    "src_size": 0,
                    "targets": targets,
                    "status": "mismatch",
                    "children": children,
                })

        return items

    src_root = _nested(src_files)
    tgt_roots = [_nested(tgt) for tgt in tgt_files_list]
    return _merge(src_root, tgt_roots)


def build_smart_merged_tree(src_files, tgt_files_list, src_name=None, tgt_names=None):
    """
    已废弃：保留函数签名以兼容旧代码，内部直接调用 build_multi_tree。
    智能匹配功能已移除，统一使用深度内容对比。
    Deprecated: signature kept for old callers; delegates to build_multi_tree. Smart matching
    removed; deep content comparison everywhere.
    """
    return build_multi_tree(src_files, tgt_files_list)
    if tgt_names is None:
        tgt_names = [None] * len(tgt_files_list)

    def build_nested(files):
        root = {}
        for relpath, info in files.items():
            parts = relpath.split("/")
            node = root
            for i, part in enumerate(parts):
                if part not in node:
                    node[part] = {"__children__": {}}
                if i == len(parts) - 1:
                    node[part]["__is_file__"] = True
                    node[part]["__size__"] = info["size"]
                node = node[part]["__children__"]
        return root

    def folder_sig(node):
        """递归内容签名：所有文件 basename 的 frozenset（不含大小，仅按文件名配对）
        Recursive content signature: frozenset of all file basenames (no sizes; pairing by name
        only).
        """
        sig = set()
        for name, info in node.items():
            if info.get("__is_file__"):
                sig.add(name)
            else:
                sig.update(folder_sig(info.get("__children__", {})))
        return frozenset(sig)

    src_root = build_nested(src_files)
    tgt_roots = [build_nested(tgt) for tgt in tgt_files_list]
    n_targets = len(tgt_files_list)

    # 虚拟文件夹包装：如果根级只有文件（无子文件夹），包装成虚拟文件夹
    # 使其能与对方的子文件夹按内容签名配对
    # Virtual-folder wrap: if the root holds only files (no subfolders), wrap them so they can
    # pair with the other side's subfolders by content signature.
    def wrap_if_needed(root_dict, name):
        """如果根级只有文件无文件夹，包装成虚拟文件夹
        Wrap root-level files (no folders) into a virtual folder.
        """
        has_files = any(v.get("__is_file__") for v in root_dict.values())
        has_folders = any(not v.get("__is_file__") for v in root_dict.values())
        if has_files and not has_folders and root_dict:
            return {name: {"__children__": dict(root_dict)}}
        return root_dict

    if src_name:
        src_root = wrap_if_needed(src_root, src_name)
    for i, tgt_root in enumerate(tgt_roots):
        tn = tgt_names[i] if i < len(tgt_names) else None
        if tn:
            tgt_roots[i] = wrap_if_needed(tgt_root, tn)

    def _status(src_sz, tgt_sz):
        if src_sz is not None and tgt_sz is not None:
            return "match" if src_sz == tgt_sz else "mismatch"
        elif src_sz is not None:
            return "missing_tgt"
        else:
            return "missing_src"

    def _merge(src_dict, tgt_dicts):
        items = []
        src_names = set(src_dict.keys())
        for td in tgt_dicts:
            src_names |= set(td.keys())

        src_files_here = {n: src_dict[n] for n in src_names if n in src_dict and src_dict[n].get("__is_file__")}
        src_folders_here = {n: src_dict[n] for n in src_names if n in src_dict and not src_dict[n].get("__is_file__")}
        tgt_files_here = []
        tgt_folders_here = []
        for td in tgt_dicts:
            tgt_files_here.append({n: td[n] for n in src_names if n in td and td[n].get("__is_file__")})
            tgt_folders_here.append({n: td[n] for n in src_names if n in td and not td[n].get("__is_file__")})

        all_file_names = set(src_files_here.keys())
        for tfh in tgt_files_here:
            all_file_names |= set(tfh.keys())
        for name in sorted(all_file_names):
            src_info = src_files_here.get(name)
            tgt_infos = [tfh.get(name) for tfh in tgt_files_here]
            src_size = src_info["__size__"] if src_info else None
            tgt_sizes = [ti["__size__"] if ti else None for ti in tgt_infos]
            tgt_statuses = [_status(src_size, ts) for ts in tgt_sizes]
            items.append({
                "name": name, "type": "file", "src_size": src_size,
                "targets": [{"size": ts, "status": st, "name": name} for ts, st in zip(tgt_sizes, tgt_statuses)],
                "status": "match" if all(s == "match" for s in tgt_statuses) else "mismatch",
            })

        tgt_sig_maps = []
        tgt_used = [set() for _ in range(n_targets)]
        for ti in range(n_targets):
            sig_map = {}
            for name, node in tgt_folders_here[ti].items():
                sig = folder_sig(node.get("__children__", {}))
                sig_map.setdefault(sig, []).append(name)
            tgt_sig_maps.append(sig_map)
            for sig, names in sig_map.items():
                print(f"[SMART MATCH] 目标{ti} 文件夹签名: {names} → sig={set(sig)}")

        # 源文件夹逐个配对
        # Pair source folders one by one.
        for src_name in sorted(src_folders_here.keys()):
            src_node = src_folders_here[src_name]
            src_sig = folder_sig(src_node.get("__children__", {}))
            tgt_names = []
            tgt_children_list = []
            for ti in range(n_targets):
                found = None
                if src_sig in tgt_sig_maps[ti]:
                    available = [n for n in tgt_sig_maps[ti][src_sig] if n not in tgt_used[ti]]
                    if available:
                        # 优先配同名文件夹，没有才取第一个可用
                        # Prefer the same-name folder; else take the first available.
                        same_name = [n for n in available if n == src_name]
                        found = same_name[0] if same_name else available[0]
                        tgt_used[ti].add(found)
                print(f"[SMART MATCH] src='{src_name}' sig={set(src_sig)} → tgt[{ti}]='{found}'")
                tgt_names.append(found)
                tgt_children_list.append(
                    tgt_folders_here[ti][found].get("__children__", {}) if found else {}
                )
            children = _merge(src_node.get("__children__", {}), tgt_children_list)
            src_total = sum(c.get("src_size") or 0 for c in children)
            tgt_totals = [sum(c["targets"][ti]["size"] or 0 for c in children) for ti in range(n_targets)]
            tgt_statuses = []
            for ti in range(n_targets):
                child_statuses = [c["targets"][ti]["status"] for c in children]
                if all(s == "missing_src" for s in child_statuses):
                    tgt_statuses.append("missing_src")
                elif all(s == "missing_tgt" for s in child_statuses):
                    tgt_statuses.append("missing_tgt")
                elif all(s == "match" for s in child_statuses):
                    tgt_statuses.append("match")
                else:
                    tgt_statuses.append("mismatch")
            all_child_match = all(c["status"] == "match" for c in children)
            items.append({
                "name": src_name, "type": "folder", "src_size": src_total,
                "targets": [{"size": tgt_totals[ti], "status": tgt_statuses[ti], "name": tgt_names[ti]} for ti in range(n_targets)],
                "status": "match" if all_child_match else "mismatch",
                "children": children,
            })

        # 未配对的目标文件夹
        # Unpaired target folders
        for ti in range(n_targets):
            for tgt_name in sorted(tgt_folders_here[ti].keys()):
                if tgt_name in tgt_used[ti]:
                    continue
                tgt_node = tgt_folders_here[ti][tgt_name]
                tgt_children = tgt_node.get("__children__", {})
                empty_dicts = [{} for _ in range(n_targets)]
                empty_dicts[ti] = tgt_children
                children = _merge({}, empty_dicts)
                tgt_totals = [sum(c["targets"][t]["size"] or 0 for c in children) for t in range(n_targets)]
                tgt_statuses = []
                for t in range(n_targets):
                    child_statuses = [c["targets"][t]["status"] for c in children]
                    if all(s == "missing_src" for s in child_statuses):
                        tgt_statuses.append("missing_src")
                    elif all(s == "missing_tgt" for s in child_statuses):
                        tgt_statuses.append("missing_tgt")
                    elif all(s == "match" for s in child_statuses):
                        tgt_statuses.append("match")
                    else:
                        tgt_statuses.append("mismatch")
                tgt_result = [{"size": tgt_totals[t], "status": tgt_statuses[t], "name": tgt_name if t == ti else None} for t in range(n_targets)]
                items.append({
                    "name": tgt_name, "type": "folder", "src_size": 0,
                    "targets": tgt_result, "status": "mismatch", "children": children,
                })
        return items

    return _merge(src_root, tgt_roots)

def compare_lists(source, target):
    """
    比对源文件清单与目标文件清单。
    
    返回: {
        "match": [...],           # 大小一致
        "size_mismatch": [...],    # 大小不同
        "missing_in_target": [...], # 源有目标无
        "extra_in_target": [...],   # 目标有源无
        "match_count": N,
        "mismatch_count": N,
        "tree": [...],             # 合并树形结构（左右对比用）
    }
    Compare source and target file lists. Returns {match (same size), size_mismatch,
    missing_in_target, extra_in_target, match_count, mismatch_count, tree (merged tree for
    side-by-side view)}.
    """
    src_files = source["files"]
    tgt_files = target["files"]
    
    match = []
    size_mismatch = []
    hash_mismatch = []
    hash_errors = []
    missing_in_target = []
    extra_in_target = []

    for relpath, src_info in src_files.items():
        if relpath not in tgt_files:
            missing_in_target.append({
                "path": relpath,
                "src_size": src_info["size"],
                "tgt_size": None,
                "src_hash": src_info.get("hash"),
                "tgt_hash": None,
            })
        else:
            tgt_info = tgt_files[relpath]
            if src_info["size"] == tgt_info["size"]:
                entry = {
                    "path": relpath,
                    "src_size": src_info["size"],
                    "tgt_size": tgt_info["size"],
                    "src_hash": src_info.get("hash"),
                    "tgt_hash": tgt_info.get("hash"),
                    "hash_function": src_info.get("hash_function") or tgt_info.get("hash_function"),
                }
                if src_info.get("hash_error") or tgt_info.get("hash_error"):
                    entry["error"] = src_info.get("hash_error") or tgt_info.get("hash_error")
                    hash_errors.append(entry)
                elif (src_info.get("hash") and tgt_info.get("hash")
                      and src_info["hash"].lower() != tgt_info["hash"].lower()):
                    # 同大小但内容不同：必须算差异，绝不能判 pass
                    # Same size, different content: must count as a difference, never a pass.
                    entry["hash_match"] = False
                    hash_mismatch.append(entry)
                else:
                    entry["hash_match"] = (True if src_info.get("hash")
                                           and tgt_info.get("hash") else None)
                    match.append(entry)
            else:
                size_mismatch.append({
                    "path": relpath,
                    "src_size": src_info["size"],
                    "tgt_size": tgt_info["size"],
                    "src_hash": src_info.get("hash"),
                    "tgt_hash": tgt_info.get("hash"),
                })
    
    for relpath, tgt_info in tgt_files.items():
        if relpath not in src_files:
            extra_in_target.append({
                "path": relpath,
                "src_size": None,
                "tgt_size": tgt_info["size"],
                "src_hash": None,
                "tgt_hash": tgt_info.get("hash"),
            })
    
    return {
        "match": match,
        "size_mismatch": size_mismatch,
        "hash_mismatch": hash_mismatch,
        "hash_errors": hash_errors,
        "missing_in_target": missing_in_target,
        "extra_in_target": extra_in_target,
        "match_count": len(match),
        "mismatch_count": (len(size_mismatch) + len(hash_mismatch)
                           + len(hash_errors) + len(missing_in_target)
                           + len(extra_in_target)),
        "tree": build_tree(src_files, tgt_files),
    }


# ============================================================
# MHL 解析（Media Hash List，XML 格式）
# MHL parsing (Media Hash List, XML)
# ============================================================
def _local_tag(elem):
    return elem.tag.rsplit('}', 1)[-1].lower() if isinstance(elem.tag, str) else ''


def _normalize_mhl_path(raw, mhl_dir):
    relpath = (raw or '').strip()
    if relpath.startswith('file://'):
        relpath = urllib.parse.unquote(urllib.parse.urlparse(relpath).path)
    relpath = relpath.replace('\\', '/')
    if os.path.isabs(relpath):
        try:
            relpath = os.path.relpath(relpath, mhl_dir)
        except ValueError:
            pass
    relpath = os.path.normpath(relpath).replace(os.sep, '/')
    while relpath.startswith('./'):
        relpath = relpath[2:]
    return relpath


def parse_mhl(mhl_path):
    """解析 MHL（兼容命名空间、<hash>+<hashfunction> 与 <md5>/<xxh64> 等标签写法）。
    Parse MHL (tolerates namespaces and both <hash>+<hashfunction> and <md5>/<xxh64>-style
    tags).
    """
    import xml.etree.ElementTree as ET
    try:
        root_elem = ET.parse(mhl_path).getroot()
    except Exception as e:
        return {"error": f"MHL 解析失败: {e}", "files": {}, "count": 0,
                "mhl_path": mhl_path}
    files = {}
    mhl_dir = os.path.dirname(os.path.abspath(mhl_path))
    for elem in root_elem.iter():
        if _local_tag(elem) not in ('file', 'hash'):
            continue
        children = {}
        for child in elem:
            children.setdefault(_local_tag(child), (child.text or '').strip())
        if not children.get('path'):
            continue
        info = {}
        path_el = next((c for c in elem if _local_tag(c) == 'path'), None)
        if path_el is not None and path_el.get('size'):
            try:
                info['size'] = int(path_el.get('size'))
            except ValueError:
                info['size'] = None
        if children.get('size'):
            try:
                info['size'] = int(children['size'])
            except ValueError:
                info['size'] = None
        # 写法一：<hash>值</hash><hashfunction>md5</hashfunction>
        # Form one: <hash>value</hash><hashfunction>md5</hashfunction>
        if children.get('hash'):
            info['hash'] = children['hash'].lower()
            info['hash_function'] = normalize_hash_algo(
                children.get('hashfunction')) or 'md5'
        else:
            # 写法二：<md5>值</md5> / <xxh64>值</xxh64> 等
            # Form two: <md5>value</md5> / <xxh64>value</xxh64> etc.
            for tag, value in children.items():
                algo = normalize_hash_algo(tag)
                if algo and value:
                    info['hash'] = value.lower()
                    info['hash_function'] = algo
                    break
        if 'hash' in info:
            files[_normalize_mhl_path(children['path'], mhl_dir)] = info
    return {"files": files, "count": len(files), "mhl_path": mhl_path}



# ============================================================
# ASC MHL v2.0 生成（与 CLI verify mhl create 同口径）
# ASC MHL v2.0 generation (same basis as CLI verify mhl create)
# ============================================================
MHL_NS = "urn:ASC:MHL:v2.0"
MHL_CHAIN_NS = "urn:ASC:MHL:DIRECTORY:v2.0"
MHL_ALGOS = ("c4", "md5", "sha1", "xxh128", "xxh3", "xxh64")
MHL_IGNORE_PATTERNS = [".DS_Store", "._*", ".Spotlight-V100", ".fseventsd",
                       ".Trashes", "ascmhl/"]
# 收集时整目录跳过的系统目录（与 tuu 等工具的 ignore 口径一致）
# System directories skipped whole during collection (same ignore basis as tuu etc.)
MHL_IGNORE_DIRS = {"ascmhl", ".Spotlight-V100", ".fseventsd", ".Trashes"}
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _c4_of_digest(digest):
    n = int.from_bytes(digest, "big")
    chars = []
    while n:
        n, r = divmod(n, 58)
        chars.append(_B58[r])
    return "c4" + "".join(reversed(chars)).rjust(88, "1")


def mhl_hash_file(path, algo):
    if algo in ("md5", "sha1"):
        h = hashlib.new(algo)
    elif algo == "c4":
        h = hashlib.sha512()
    elif algo in ("xxh64", "xxh3", "xxh128"):
        if _HAS_XXHASH:
            h = {"xxh64": xxhash.xxh64, "xxh3": xxhash.xxh3_64,
                 "xxh128": xxhash.xxh3_128}[algo]()
        else:
            h = pure_xxhash(algo)
    else:
        raise ValueError(f"不支持的 MHL 算法: {algo}")
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return _c4_of_digest(h.digest()) if algo == "c4" else h.hexdigest().lower()


def _mhl_collect(root):
    items, skipped = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        keep = []
        for d in sorted(dirnames):
            full = os.path.join(dirpath, d)
            if d in MHL_IGNORE_DIRS:
                continue
            if os.path.islink(full):
                skipped.append(os.path.relpath(full, root).replace(os.sep, "/"))
                continue
            keep.append(d)
        dirnames[:] = keep
        for name in sorted(filenames):
            if name == ".DS_Store" or name.startswith("._"):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                skipped.append(rel)
                continue
            if os.path.isfile(full):
                st = os.stat(full)
                items.append({"path": rel, "full": full, "size": st.st_size,
                              "mtime": st.st_mtime})
    items.sort(key=lambda x: x["path"])
    return items, skipped


def _iso_local(ts=None):
    dt = datetime.fromtimestamp(ts).astimezone() if ts else datetime.now().astimezone()
    return dt.isoformat(timespec="seconds")


def create_mhl_history(root, algo=None, process="in-place"):
    """在 root/ascmhl 建/追加 ASC MHL v2.0 历史，维护 ascmhl_chain.xml。
    Create/append ASC MHL v2.0 history under root/ascmhl; maintain ascmhl_chain.xml.
    """
    import xml.etree.ElementTree as ET
    if process not in ("in-place", "transfer"):
        raise ValueError("process 只支持 in-place 或 transfer")
    algo = algo.lower() if algo else None
    if algo and algo not in MHL_ALGOS:
        raise ValueError(f"不支持的 MHL 算法: {algo}")
    items, skipped = _mhl_collect(root)
    if not items:
        raise ValueError("目录里没有可收录文件（空目录或全被忽略），不生成空清单")
    hist_dir = os.path.join(root, "ascmhl")
    os.makedirs(hist_dir, exist_ok=True)
    chain_path = os.path.join(hist_dir, "ascmhl_chain.xml")
    entries = []
    if os.path.isfile(chain_path):
        chain_root = ET.parse(chain_path).getroot()
        for el in chain_root.iter():
            if _local_tag(el) != "hashlist":
                continue
            path = c4 = None
            for child in el:
                if _local_tag(child) == "path":
                    path = (child.text or "").strip()
                elif _local_tag(child) == "c4":
                    c4 = (child.text or "").strip()
            if path and c4:
                try:
                    seq = int(el.get("sequencenr") or len(entries) + 1)
                except ValueError:
                    seq = len(entries) + 1
                entries.append({"sequencenr": seq, "path": path, "c4": c4})
        entries.sort(key=lambda x: x["sequencenr"])
    if not entries:
        for name in sorted(os.listdir(hist_dir)):
            if name.lower().endswith(".mhl"):
                entries.append({"sequencenr": len(entries) + 1, "path": name,
                                "c4": mhl_hash_file(os.path.join(hist_dir, name), "c4")})
    prev = {}
    prev_algo = None
    for e in entries:
        prev_path = os.path.join(hist_dir, os.path.basename(e["path"]))
        if os.path.isfile(prev_path):
            parsed = parse_mhl(prev_path)
            for rel, info in (parsed.get("files") or {}).items():
                # parse_mhl 只留一种算法；够定 verified/failed
                # parse_mhl keeps one algorithm; enough to decide verified/failed.
                algo_key = {"xxh3_128": "xxh128", "xxh3_64": "xxh3"}.get(
                    info.get("hash_function"), info.get("hash_function"))
                if algo_key and info.get("hash"):
                    prev[rel] = {algo_key: info["hash"]}
                    prev_algo = algo_key
    # 续写沿用上一代算法（没指定 algo 时）：不换算法、全标 original 断链义
    # Continuation inherits the previous generation's algorithm (when algo is not
    # given): no algorithm switch, no all-original chain break.
    algo = algo or prev_algo or "xxh64"
    for it in items:
        it["hash"] = mhl_hash_file(it["full"], algo)
    actions = {}
    for it in items:
        old = prev.get(it["path"]) or {}
        if not old:
            actions[it["path"]] = "original"
        elif algo in old:
            actions[it["path"]] = "verified" if old[algo] == it["hash"] else "failed"
        else:
            check_algo = next((a for a in old
                               if a in ("md5", "sha1", "c4", "xxh64", "xxh3",
                                        "xxh128")), None)
            actions[it["path"]] = (
                "verified" if check_algo
                and mhl_hash_file(it["full"], check_algo) == old[check_algo]
                else "failed" if check_algo else "original")
    generation = (max(e["sequencenr"] for e in entries) + 1) if entries else 1
    now_utc = datetime.now(timezone.utc)
    folder = os.path.basename(os.path.abspath(root)) or "root"
    name = "%04d_%s_%s_%sZ.mhl" % (generation, folder,
                                   now_utc.strftime("%Y-%m-%d"),
                                   now_utc.strftime("%H%M%S"))
    manifest = os.path.join(hist_dir, name)
    if os.path.exists(manifest):
        raise ValueError(f"清单文件已存在（同秒重复生成？）: {manifest}")
    ET.register_namespace("", MHL_NS)
    ns = "{%s}" % MHL_NS
    root_el = ET.Element(ns + "hashlist", {"version": "2.0"})
    creator = ET.SubElement(root_el, ns + "creatorinfo")
    ET.SubElement(creator, ns + "creationdate").text = _iso_local()
    ET.SubElement(creator, ns + "hostname").text = socket.gethostname() or "unknown"
    ET.SubElement(creator, ns + "tool", {"version": VERSION}).text = "J-DIT Workbench"
    proc = ET.SubElement(root_el, ns + "processinfo")
    ET.SubElement(proc, ns + "process").text = process
    ignore = ET.SubElement(proc, ns + "ignore")
    for pat in MHL_IGNORE_PATTERNS:
        ET.SubElement(ignore, ns + "pattern").text = pat
    hashes = ET.SubElement(root_el, ns + "hashes")
    for it in items:
        h_el = ET.SubElement(hashes, ns + "hash")
        ET.SubElement(h_el, ns + "path",
                      {"size": str(it["size"]),
                       "lastmodificationdate": _iso_local(it["mtime"])}).text = it["path"]
        ET.SubElement(h_el, ns + algo,
                      {"action": actions[it["path"]],
                       "hashdate": _iso_local()}).text = it["hash"]
    ET.indent(root_el, space="  ")
    data = ET.tostring(root_el, encoding="utf-8", xml_declaration=True) + b"\n"
    tmp = manifest + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, manifest)
    entries.append({"sequencenr": generation, "path": name,
                    "c4": _c4_of_digest(hashlib.sha512(data).digest())})
    ET.register_namespace("", MHL_CHAIN_NS)
    cns = "{%s}" % MHL_CHAIN_NS
    chain_el = ET.Element(cns + "ascmhldirectory")
    for e in entries:
        h_el = ET.SubElement(chain_el, cns + "hashlist",
                             {"sequencenr": str(e["sequencenr"])})
        ET.SubElement(h_el, cns + "path").text = e["path"]
        ET.SubElement(h_el, cns + "c4").text = e["c4"]
    ET.indent(chain_el, space="  ")
    tmp = chain_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(ET.tostring(chain_el, encoding="utf-8", xml_declaration=True) + b"\n")
    os.replace(tmp, chain_path)
    counts = {}
    for a in actions.values():
        counts[a] = counts.get(a, 0) + 1
    return {"manifest": manifest, "chain": chain_path, "generation": generation,
            "algorithm": algo, "files": len(items), "actions": counts,
            "skipped_symlinks": skipped}


def find_mhl_files(folder_path):
    """在文件夹中查找全部 MHL 文件（排序保证结果稳定）。
    Find all MHL files in a folder (sorted for stable results).
    """
    mhl_files = []
    for dirpath, dirnames, filenames in os.walk(folder_path):
        dirnames[:] = [d for d in dirnames
                       if d not in EXCLUDE_NAMES
                       and not any(d.startswith(p) for p in EXCLUDE_PREFIXES)]
        for fname in filenames:
            if fname.lower().endswith('.mhl'):
                mhl_files.append(os.path.join(dirpath, fname))
    return sorted(mhl_files)


def apply_mhl_hashes(scan, folder_path):
    """合并文件夹内全部 MHL，把哈希填入 scan；返回 (mhl文件数, 命中文件数, 错误列表)。
    Merge all MHLs in a folder into the scan hashes; return (MHL count, files hit, error list).
    """
    mhl_files = find_mhl_files(folder_path)
    merged, errors = {}, []
    for mhl_path in mhl_files:
        result = parse_mhl(mhl_path)
        if result.get('error'):
            errors.append({'path': mhl_path, 'error': result['error']})
        # MHL 内的相对路径以 MHL 所在目录为基准，换算到扫描根目录基准
        # MHL relative paths are relative to the MHL's directory; rebase to the scan root.
        mhl_dir = os.path.dirname(os.path.abspath(mhl_path))
        prefix = os.path.relpath(mhl_dir, scan['root']).replace(os.sep, '/')
        for relpath, info in result.get('files', {}).items():
            key = relpath if prefix in ('.', '') else f"{prefix}/{relpath}"
            merged[os.path.normpath(key).replace(os.sep, '/')] = info
    hit = 0
    for relpath, info in merged.items():
        target = scan['files'].get(relpath)
        if target is not None and info.get('hash'):
            target['hash'] = info['hash']
            target['hash_function'] = info.get('hash_function') or 'md5'
            target['hash_source'] = 'mhl'
            hit += 1
    return len(mhl_files), hit, errors


def ensure_pair_hashes(src_scan, tgt_scan, mode, progress=None, cancelled=None):
    """为大小一致的文件对补齐可比哈希。

    full：两边都现场算默认算法。
    mhl ：已有 MHL 哈希优先；缺的一边按对方算法现场算；两边算法不同则
          两边重算 MD5；两边都没有则按默认算法算（等同 full）。
    progress(done_files, total_files, done_bytes, current_path) 可选回调。
    返回实际现场计算的文件数。
    Fill in comparable hashes for same-size file pairs. full: compute the default algorithm on
    both sides. mhl: prefer existing MHL hashes; compute the missing side with the other side's
    algorithm; differing algorithms -> recompute MD5 on both; neither side -> default algorithm
    (like full). Optional progress(done_files, total_files, done_bytes, current_path) callback.
    Returns files actually computed.
    """
    pairs = []
    for relpath, src_info in src_scan['files'].items():
        tgt_info = tgt_scan['files'].get(relpath)
        if tgt_info is not None and src_info['size'] == tgt_info['size']:
            pairs.append(relpath)

    # 先规划每个文件要算的算法，避免重复计算同一文件
    # Plan each file's algorithm first to avoid computing the same file twice.
    plan = {}  # (side, relpath) -> algo
    for relpath in pairs:
        s = src_scan['files'][relpath]
        t = tgt_scan['files'][relpath]
        if mode == 'full':
            plan[('src', relpath)] = _HASH_ALGO
            plan[('tgt', relpath)] = _HASH_ALGO
            continue
        s_algo = normalize_hash_algo(s.get('hash_function')) if s.get('hash') else None
        t_algo = normalize_hash_algo(t.get('hash_function')) if t.get('hash') else None
        if s_algo and t_algo and s_algo == t_algo:
            continue
        if s_algo and not t_algo:
            plan[('tgt', relpath)] = s_algo
        elif t_algo and not s_algo:
            plan[('src', relpath)] = t_algo
        else:
            # 两边都没有，或算法不同：统一重算（算法不同用 MD5 保证可比）
            # Neither side has one, or algorithms differ: recompute uniformly (MD5 when algorithms
            # differ, to stay comparable).
            algo = 'md5' if (s_algo and t_algo) else _HASH_ALGO
            plan[('src', relpath)] = algo
            plan[('tgt', relpath)] = algo

    total = len(plan)
    done = 0
    done_bytes = 0
    for (side, relpath), algo in sorted(plan.items()):
        if cancelled and cancelled():
            raise InterruptedError('校验已取消')
        scan = src_scan if side == 'src' else tgt_scan
        info = scan['files'][relpath]
        fullpath = os.path.join(scan['root'], relpath)
        try:
            info['hash'] = compute_hash_algo(fullpath, algo)
            info['hash_function'] = algo
            info['hash_source'] = 'computed'
            info.pop('hash_error', None)
        except Exception as e:
            info['hash_error'] = f"{relpath}: {e}"
        done += 1
        done_bytes += info['size']
        if progress:
            progress(done, total, done_bytes, relpath)
    return total


# ============================================================
# 比对执行（同步与异步共用同一逻辑，保证结论一致）
# Comparison execution (sync and async share one logic, same verdict)
# ============================================================
def perform_compare(src_path, tgt_paths, mode, progress=None, cancelled=None):
    """mode: size | full | mhl。返回与旧版兼容的结果 dict，并新增
    verify_mode / verified_level / hash_mismatch / scan_errors 等字段。
    mode: size | full | mhl. Returns the legacy-compatible result dict plus verify_mode /
    verified_level / hash_mismatch / scan_errors etc.
    """
    if mode not in ('size', 'full', 'mhl'):
        mode = 'size'
    def report(phase, done=0, total=0, done_bytes=0, current=''):
        if progress:
            progress({'phase': phase, 'done_files': done, 'total_files': total,
                      'done_bytes': done_bytes, 'current_file': current})
    def check_cancel():
        if cancelled and cancelled():
            raise InterruptedError('校验已取消')

    report('scan_source')
    src_scan = scan_folder(src_path)
    src_mhl_count = src_mhl_hit = 0
    warnings = []
    if mode == 'mhl':
        src_mhl_count, src_mhl_hit, errs = apply_mhl_hashes(src_scan, src_path)
        warnings += [e['error'] for e in errs]

    target_results, tgt_file_lists = [], []
    computed_total = 0
    for tgt_path in tgt_paths:
        check_cancel()
        if not os.path.isdir(tgt_path):
            target_results.append({'path': tgt_path, 'error': '路径不可访问'})
            tgt_file_lists.append({})
            continue
        report('scan_target', current=tgt_path)
        tgt_scan = scan_folder(tgt_path)
        tgt_mhl_count = tgt_mhl_hit = 0
        if mode == 'mhl':
            tgt_mhl_count, tgt_mhl_hit, errs = apply_mhl_hashes(tgt_scan, tgt_path)
            warnings += [e['error'] for e in errs]
        if mode in ('full', 'mhl'):
            report('hashing', current=tgt_path)
            computed_total += ensure_pair_hashes(
                src_scan, tgt_scan, mode,
                progress=lambda d, t, b, cur: report('hashing', d, t, b, cur),
                cancelled=cancelled)
        diff = compare_lists(src_scan, tgt_scan)
        tgt_file_lists.append(tgt_scan['files'])
        scan_error_count = tgt_scan['error_count']
        if diff['mismatch_count'] > 0:
            status = 'fail'
        elif scan_error_count > 0 or src_scan['error_count'] > 0:
            status = 'warning'   # 有文件没验到，不能判 pass / Some files were not verified; cannot pass.
        else:
            status = 'pass'
        target_results.append({
            'path': tgt_path,
            'name': os.path.basename(tgt_path),
            'total_count': tgt_scan['total_count'],
            'total_size': tgt_scan['total_size'],
            'total_size_formatted': format_size(tgt_scan['total_size']),
            'scan_time': tgt_scan['scan_time'],
            'mhl_found': tgt_mhl_count > 0,
            'mhl_file_count': tgt_mhl_count,
            'mhl_hit_count': tgt_mhl_hit,
            'match_count': diff['match_count'],
            'mismatch_count': diff['mismatch_count'],
            'size_mismatch': diff['size_mismatch'][:500],
            'hash_mismatch': diff['hash_mismatch'][:500],
            'hash_mismatch_count': len(diff['hash_mismatch']),
            'hash_errors': diff['hash_errors'][:500],
            'missing_in_target': diff['missing_in_target'][:500],
            'extra_in_target': diff['extra_in_target'][:500],
            'total_mismatches': diff['mismatch_count'],
            'match_rate': round(diff['match_count'] / max(src_scan['total_count'], 1) * 100, 2),
            'status': status,
            'scan_errors': tgt_scan['errors'],
            'scan_error_count': scan_error_count,
        })

    if mode == 'size':
        verified_level = '仅大小（未计算哈希）'
        hash_algorithm = '无（仅大小）'
    elif mode == 'full':
        verified_level = f'大小 + {_HASH_NAME} 哈希（现场计算 {computed_total} 个文件）'
        hash_algorithm = _HASH_NAME
    else:
        verified_level = (f'大小 + 哈希（优先 MHL，现场补算 {computed_total} 个文件）'
                          if (src_mhl_hit or any(t.get('mhl_hit_count') for t in target_results))
                          else f'大小 + {_HASH_NAME} 哈希（未找到可用 MHL，已现场计算）')
        hash_algorithm = _HASH_NAME

    return {
        'source': {
            'path': src_scan['root'],
            'name': os.path.basename(src_scan['root']),
            'total_count': src_scan['total_count'],
            'total_size': src_scan['total_size'],
            'total_size_formatted': format_size(src_scan['total_size']),
            'scan_time': src_scan['scan_time'],
            'mhl_found': src_mhl_count > 0,
            'mhl_file_count': src_mhl_count,
            'mhl_hit_count': src_mhl_hit,
            'scan_errors': src_scan['errors'],
            'scan_error_count': src_scan['error_count'],
        },
        'targets': target_results,
        'tree': build_multi_tree(src_scan['files'], tgt_file_lists),
        'hash_algorithm': hash_algorithm,
        'verify_mode': mode,
        'verified_level': verified_level,
        'warnings': warnings,
        'verify_time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'version': VERSION,
        'smart_match': False,
    }


class CompareJob:
    """后台比对任务：大容量哈希校验不阻塞 HTTP 请求，可查进度、可取消。
    Background comparison job: large hash verification without blocking HTTP; progress
    queryable, cancellable.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self.active = False
        self.cancel = False
        self.job_id = None
        self.progress = {}
        self.result = None
        self.error = None
        self.start_time = 0

    def start(self, src_path, tgt_paths, mode):
        with self._lock:
            if self.active:
                return None
            self.active = True
            self.cancel = False
            self.job_id = secrets.token_urlsafe(12)
            self.progress = {'phase': 'starting'}
            self.result = None
            self.error = None
            self.start_time = time.time()
            job_id = self.job_id
        def _run():
            try:
                result = perform_compare(
                    src_path, tgt_paths, mode,
                    progress=lambda p: self._set_progress(p),
                    cancelled=lambda: self.cancel)
                with self._lock:
                    self.result = result
                    self.progress = {'phase': 'done'}
            except InterruptedError:
                with self._lock:
                    self.error = '校验已取消'
                    self.progress = {'phase': 'cancelled'}
            except Exception as e:
                with self._lock:
                    self.error = str(e)
                    self.progress = {'phase': 'error'}
            finally:
                with self._lock:
                    self.active = False
        threading.Thread(target=_run, daemon=True).start()
        return job_id

    def _set_progress(self, p):
        with self._lock:
            self.progress = p

    def status(self, job_id):
        with self._lock:
            if job_id != self.job_id:
                return None
            elapsed = time.time() - self.start_time if self.start_time else 0
            done_bytes = self.progress.get('done_bytes', 0)
            return {
                'job_id': job_id,
                'active': self.active,
                'done': (not self.active) and self.result is not None,
                'error': self.error,
                'progress': dict(self.progress),
                'elapsed_seconds': round(elapsed, 1),
                'speed_gbps': round(done_bytes / elapsed / (1024 ** 3), 2) if elapsed > 0 else 0,
            }

_compare_job = CompareJob()


# ============================================================
# 哈希计算任务管理（后台线程 + 进度查询）
# Hash job management (background thread + progress)
# ============================================================
class HashJob:
    """后台哈希计算任务
    Background hash-computation job
    """
    
    def __init__(self):
        self.active = False
        self.cancel = False
        self.completed = 0
        self.total = 0
        self.current_file = ""
        self.speed = 0.0
        self.start_time = 0
        self.results = {}  # {relpath: hash}
        self.error = None
        self._lock = threading.Lock()
        self._bytes_done = 0
    
    def status(self):
        with self._lock:
            elapsed = time.time() - self.start_time if self.start_time else 0
            speed = self._bytes_done / elapsed / (1024**3) if elapsed > 0 else 0
            remaining = (self.total - self.completed)
            eta = remaining / (self.completed / elapsed) if self.completed > 0 and elapsed > 0 else 0
            
            return {
                "active": self.active,
                "completed": self.completed,
                "total": self.total,
                "current_file": self.current_file,
                "speed_gbps": round(speed, 2),
                "eta_seconds": round(eta, 1) if eta > 0 else None,
                "error": self.error,
                "done": self.completed >= self.total if self.total > 0 else False,
            }

_hash_job = HashJob()

def run_hash_job(root_path, file_list, algorithm=None):
    """
    后台线程：对 file_list 中的文件计算哈希。
    
    file_list: [{"path": "rel/path", "size": N}, ...]
    Background thread: hash the files in file_list ([{"path": "rel/path", "size": N}, ...]).
    """
    global _hash_job
    
    with _hash_job._lock:
        _hash_job.active = True
        _hash_job.cancel = False
        _hash_job.completed = 0
        _hash_job.total = len(file_list)
        _hash_job.current_file = ""
        _hash_job.start_time = time.time()
        _hash_job.results = {}
        _hash_job._bytes_done = 0
        _hash_job.error = None
    
    for entry in file_list:
        if _hash_job.cancel:
            break
        
        relpath = entry["path"]
        fullpath = os.path.normpath(os.path.join(root_path, relpath))
        if os.path.commonpath([os.path.abspath(root_path), fullpath]) != os.path.abspath(root_path):
            with _hash_job._lock:
                _hash_job.error = f"{relpath}: 路径超出根目录，已拒绝"
            continue
        
        with _hash_job._lock:
            _hash_job.current_file = relpath
        
        try:
            if os.path.isfile(fullpath):
                h = compute_hash(fullpath)
                with _hash_job._lock:
                    _hash_job.results[relpath] = h
                    _hash_job.completed += 1
                    try:
                        _hash_job._bytes_done += os.path.getsize(fullpath)
                    except OSError:
                        pass
        except Exception as e:
            with _hash_job._lock:
                _hash_job.error = f"{relpath}: {e}"
    
    with _hash_job._lock:
        _hash_job.active = False
        _hash_job.current_file = ""


# ============================================================
# 文件夹选择（macOS osascript）
# Folder picker (macOS osascript)
# ============================================================
def select_folder():
    """通过 macOS 原生对话框选择文件夹
    Pick a folder via the native macOS dialog.
    """
    try:
        result = subprocess.run(
            ["osascript", "-e", FOLDER_PICKER_SCRIPT],
            capture_output=True, text=True, timeout=120
        )
        if result.returncode == 0:
            # osascript 返回的路径可能带引号或换行
            # osascript paths may carry quotes or newlines.
            path = result.stdout.strip().strip('"').strip("'")
            if path and os.path.isdir(path):
                return path
        return None
    except Exception:
        return None


# ============================================================
# 格式化工具
# Formatting helpers
# ============================================================
def format_size(bytes_val):
    """字节数 → 人类可读
    Bytes -> human-readable
    """
    if bytes_val is None:
        return "—"
    if bytes_val == 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if abs(bytes_val) < 1024:
            return f"{bytes_val:.1f} {unit}"
        bytes_val /= 1024
    return f"{bytes_val:.1f} EB"

def format_duration(seconds):
    """秒 → 人类可读
    Seconds -> human-readable
    """
    if seconds < 1:
        return f"{seconds:.3f}秒"
    if seconds < 60:
        return f"{seconds:.1f}秒"
    mins = int(seconds // 60)
    secs = seconds % 60
    if mins < 60:
        return f"{mins}分{secs:.0f}秒"
    hours = int(mins // 60)
    mins = mins % 60
    return f"{hours}时{mins}分"


# ============================================================
# HTTP 服务
# HTTP service
# ============================================================
class VerifyHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

    # ---------- 安全：Host / Origin / 令牌 ----------
    # Security: Host / Origin / token
    def _host_origin_ok(self):
        host = (self.headers.get('Host') or '').strip().lower()
        if host not in _ALLOWED_HOSTS:
            return False
        origin = self.headers.get('Origin')
        if origin and origin.strip().lower() not in _ALLOWED_ORIGINS:
            return False
        return True

    def _token_ok(self):
        supplied = self.headers.get('X-JDIT-Token') or ''
        return hmac.compare_digest(supplied, API_TOKEN)

    def _guard(self, require_token=True):
        """返回 True 表示放行；否则已发送错误响应。
        True means allowed; otherwise an error response was already sent.
        """
        if not self._host_origin_ok():
            self._send_json({'error': 'forbidden origin/host'}, 403)
            return False
        if require_token and not self._token_ok():
            self._send_json(
                {'error': 'unauthorized: 请通过 J-DIT Workbench App 打开页面'
                          '（直接打开 HTML 文件无法调用校验服务）'}, 401)
            return False
        return True

    def _send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, content, code=200):
        body = content.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self, max_bytes=_MAX_BODY_BYTES):
        """返回 dict；请求体过大或 JSON 无效时返回 None。
        Return a dict; None when the body is too large or JSON invalid.
        """
        try:
            length = int(self.headers.get('Content-Length', 0))
        except ValueError:
            return None
        if length < 0 or length > max_bytes:
            return None
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    def do_OPTIONS(self):
        # 同源页面不需要 CORS；跨源预检一律不放行
        # Same-origin pages need no CORS; cross-origin preflight never allowed.
        if not self._host_origin_ok():
            self._send_json({'error': 'forbidden origin/host'}, 403)
            return
        self.send_response(204)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path in ('/', '/index.html'):
            if not self._guard(require_token=False):
                return
            if os.path.exists(HTML_FILE):
                with open(HTML_FILE, 'r', encoding='utf-8') as f:
                    html = f.read()
                # 注入本次启动的令牌，页面调用 /api/* 时携带
                # Inject this launch's token; the page sends it on /api/* calls.
                inject = f'<script>window.__JDIT_TOKEN__="{API_TOKEN}";</script>'
                if '__JDIT_TOKEN__' in html and 'window.__JDIT_TOKEN__' not in html:
                    html = html.replace('__JDIT_TOKEN__', API_TOKEN)
                elif '</head>' in html:
                    html = html.replace('</head>', inject + '</head>', 1)
                else:
                    html = inject + html
                self._send_html(html)
            else:
                self._send_html('<h1>找不到 J-DIT_Workbench.html</h1>', 404)

        elif path.startswith('/libs/'):
            if not self._guard(require_token=False):
                return
            name = os.path.basename(path)
            if name not in _LIB_WHITELIST:
                self._send_json({'error': 'not found'}, 404)
                return
            lib_path = os.path.join(LIBS_DIR, name)
            if not os.path.isfile(lib_path):
                self._send_json({'error': f'本地库缺失: {name}（请确认 libs 文件夹完整）'}, 404)
                return
            with open(lib_path, 'rb') as f:
                body = f.read()
            self.send_response(200)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'public, max-age=86400')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        elif path == '/ping':
            if not self._guard(require_token=False):
                return
            self._send_json({
                'status': 'ok',
                'app': 'j-dit-workbench',
                'hash_algorithm': _HASH_NAME,
                'xxhash_available': _HAS_XXHASH,
                'version': VERSION,
            })

        elif path == '/api/compare/status':
            if not self._guard():
                return
            status = _compare_job.status((query.get('job_id') or [''])[0])
            if status is None:
                self._send_json({'error': '任务不存在或已过期'}, 404)
            else:
                self._send_json(status)

        elif path == '/api/compare/result':
            if not self._guard():
                return
            job_id = (query.get('job_id') or [''])[0]
            with _compare_job._lock:
                if job_id != _compare_job.job_id:
                    self._send_json({'error': '任务不存在或已过期'}, 404)
                elif _compare_job.error:
                    self._send_json({'error': _compare_job.error}, 409)
                elif _compare_job.result is None:
                    self._send_json({'error': '校验尚未完成'}, 409)
                else:
                    self._send_json(_compare_job.result)

        elif path == '/api/backup/latest':
            if not self._guard():
                return
            latest = os.path.join(BACKUP_DIR, 'latest.json')
            if not os.path.isfile(latest):
                self._send_json({'exists': False})
                return
            try:
                with open(latest, 'r', encoding='utf-8') as f:
                    payload = json.load(f)
                self._send_json({'exists': True, 'saved_at': payload.get('saved_at'),
                                 'data': payload.get('data', {})})
            except Exception as e:
                self._send_json({'error': f'备份读取失败: {e}'}, 500)

        elif path == '/api/hash/status':
            if not self._guard():
                return
            self._send_json(_hash_job.status())

        elif path == '/api/hash/results':
            if not self._guard():
                return
            with _hash_job._lock:
                self._send_json({'results': _hash_job.results})

        else:
            self._send_json({'error': 'not found'}, 404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if not path.startswith('/api/'):
            self._send_json({'error': 'not found'}, 404)
            return
        if not self._guard():
            return
        body = self._read_body(_MAX_BACKUP_BYTES if path == '/api/backup'
                               else _MAX_BODY_BYTES)
        if body is None:
            self._send_json({'error': '请求体无效或过大'}, 400)
            return

        if path == '/api/select_folder':
            folder = select_folder()
            if folder:
                self._send_json({'path': folder, 'name': os.path.basename(folder)})
            else:
                self._send_json({'error': '未选择文件夹'}, 400)

        elif path == '/api/scan':
            folder = body.get('path')
            if not folder or not os.path.isdir(folder):
                self._send_json({'error': f'无效路径: {folder}'}, 400)
                return
            result = scan_folder(folder)
            self._send_json({
                'root': result['root'],
                'total_count': result['total_count'],
                'total_size': result['total_size'],
                'scan_time': result['scan_time'],
                'total_size_formatted': format_size(result['total_size']),
                'scan_time_formatted': format_duration(result['scan_time']),
                'scan_errors': result['errors'],
                'scan_error_count': result['error_count'],
            })

        elif path == '/api/scan_full':
            folder = body.get('path')
            if not folder or not os.path.isdir(folder):
                self._send_json({'error': f'无效路径: {folder}'}, 400)
                return
            self._send_json(scan_folder(folder))

        elif path == '/api/compare':
            src_path = body.get('source')
            tgt_paths = body.get('targets', [])
            mode = body.get('verify_mode') or ('mhl' if body.get('use_mhl') else 'size')
            if not src_path or not os.path.isdir(src_path):
                self._send_json({'error': f'无效的 source 路径: {src_path}'}, 400)
                return
            if not isinstance(tgt_paths, list) or not tgt_paths:
                self._send_json({'error': '缺少 targets'}, 400)
                return
            if body.get('async'):
                job_id = _compare_job.start(src_path, tgt_paths, mode)
                if job_id is None:
                    self._send_json({'error': '已有校验任务在运行'}, 409)
                else:
                    self._send_json({'status': 'started', 'job_id': job_id}, 202)
            else:
                try:
                    self._send_json(perform_compare(src_path, tgt_paths, mode))
                except Exception as e:
                    self._send_json({'error': f'校验失败: {e}'}, 500)

        elif path == '/api/compare/cancel':
            with _compare_job._lock:
                if body.get('job_id') == _compare_job.job_id:
                    _compare_job.cancel = True
            self._send_json({'status': 'cancelled'})

        elif path == '/api/hash/start':
            root_path = body.get('root_path')
            file_list = body.get('file_list', [])
            if not root_path or not os.path.isdir(root_path) or not file_list:
                self._send_json({'error': '缺少参数或 root_path 无效'}, 400)
                return
            if _hash_job.active:
                self._send_json({'error': '已有哈希任务在运行'}, 409)
                return
            t = threading.Thread(target=run_hash_job,
                                 args=(root_path, file_list), daemon=True)
            t.start()
            self._send_json({'status': 'started', 'total': len(file_list)})

        elif path == '/api/hash/cancel':
            _hash_job.cancel = True
            self._send_json({'status': 'cancelled'})

        elif path == '/api/backup':
            data = body.get('data')
            if not isinstance(data, dict) or not data:
                self._send_json({'error': '备份数据为空或格式无效'}, 400)
                return
            # 只接受本应用的 localStorage 键，防止任意文件写入滥用
            # Only this app's localStorage keys accepted, preventing arbitrary-file-write abuse.
            clean = {k: v for k, v in data.items()
                     if isinstance(k, str) and isinstance(v, str)
                     and (k.startswith('scriptmerge_') or k.startswith('sm_'))}
            if not clean:
                self._send_json({'error': '没有可备份的数据键'}, 400)
                return
            try:
                os.makedirs(BACKUP_DIR, exist_ok=True)
                saved_at = time.strftime('%Y-%m-%d %H:%M:%S')
                payload = {'saved_at': saved_at, 'version': VERSION, 'data': clean}
                stamp = time.strftime('%Y%m%d-%H%M%S')
                for name in (f'backup-{stamp}.json', 'latest.json'):
                    tmp_path = os.path.join(BACKUP_DIR, name + '.tmp')
                    with open(tmp_path, 'w', encoding='utf-8') as f:
                        json.dump(payload, f, ensure_ascii=False)
                    os.replace(tmp_path, os.path.join(BACKUP_DIR, name))
                # 只保留最近 20 份历史备份
                # Keep only the latest 20 history backups.
                history = sorted(f for f in os.listdir(BACKUP_DIR)
                                 if f.startswith('backup-') and f.endswith('.json'))
                for old in history[:-20]:
                    try:
                        os.remove(os.path.join(BACKUP_DIR, old))
                    except OSError:
                        pass
                self._send_json({'status': 'saved', 'saved_at': saved_at,
                                 'keys': len(clean), 'dir': BACKUP_DIR})
            except Exception as e:
                self._send_json({'error': f'备份失败: {e}'}, 500)

        elif path == '/api/mhl/create':
            folder = body.get('path')
            if not folder or not os.path.isdir(folder):
                self._send_json({'error': f'无效路径: {folder}'}, 400)
                return
            try:
                self._send_json(create_mhl_history(
                    folder, algo=body.get('algo'),
                    process=body.get('process') or 'in-place'))
            except Exception as e:
                self._send_json({'error': f'生成 MHL 失败: {e}'}, 400)

        elif path == '/api/mhl/parse':
            mhl_path = body.get('path')
            if not mhl_path or not os.path.isfile(mhl_path):
                self._send_json({'error': '无效 MHL 文件路径'}, 400)
                return
            self._send_json(parse_mhl(mhl_path))

        else:
            self._send_json({'error': 'not found'}, 404)


def main():
    print(f"[J-DIT Workbench] 哈希引擎: {_HASH_NAME}")
    print(f"[J-DIT Workbench] HTML 文件: {HTML_FILE}")
    print(f"[J-DIT Workbench] 启动 HTTP服务 @ http://localhost:{PORT}")
    
    server = ThreadingHTTPServer(("127.0.0.1", PORT), VerifyHandler)
    server.daemon_threads = True
    
    # 自动打开浏览器（原生壳启动时设 J_DIT_NO_BROWSER=1，由壳负责打开，
    # 避免壳和后端各开一个标签；直接跑 .command/终端时保持自动打开）
    # Auto-open browser (native shell sets J_DIT_NO_BROWSER=1 and opens it itself, avoiding two
    # tabs; direct .command/terminal runs keep auto-open).
    if os.environ.get("J_DIT_NO_BROWSER") != "1":
        try:
            subprocess.Popen(["open", f"http://localhost:{PORT}/"], start_new_session=True)
            print(f"[J-DIT Workbench] 已打开浏览器")
        except Exception:
            pass
    
    print(f"[J-DIT Workbench] 服务运行中，按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[J-DIT Workbench] 服务已停止")
        server.shutdown()


if __name__ == "__main__":
    main()
