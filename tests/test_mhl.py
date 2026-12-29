# -*- coding: utf-8 -*-
"""ASC MHL v2.0 生成/解析/校验测试。

运行：python3 -m unittest tests.test_mhl -v（项目根目录）
ASC MHL v2.0 generate/parse/verify tests. Run: python3 -m unittest tests.test_mhl -v (project
root).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JDIT = os.path.join(ROOT, "jdit")
sys.path.insert(0, os.path.join(ROOT, "cli"))
import jdit  # noqa: E402


class MhlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jdit-mhl-test-")
        self.media = os.path.join(self.tmp, "素材 A001")
        os.makedirs(os.path.join(self.media, "sub"))
        with open(os.path.join(self.media, "a&b.mov"), "wb") as f:
            f.write(b"hello")
        with open(os.path.join(self.media, "sub", "c.mov"), "wb") as f:
            f.write(b"world!")
        with open(os.path.join(self.media, ".DS_Store"), "wb") as f:
            f.write(b"junk")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_json(self, *args):
        proc = subprocess.run([JDIT] + list(args) + ["--json"],
                              capture_output=True, text=True, cwd=ROOT, timeout=60)
        return proc, json.loads(proc.stdout)

    def test_create_history_and_check(self):
        proc, data = self.run_json("verify", "mhl", "create", self.media,
                                   "--algo", "md5")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        r = data["result"]
        self.assertEqual(r["generation"], 1)
        self.assertEqual(r["files"], 2)  # .DS_Store 被忽略 / .DS_Store ignored
        self.assertTrue(os.path.basename(r["manifest"]).startswith("0001_"))
        self.assertTrue(os.path.isfile(r["chain"]))

        root_el = ET.parse(r["manifest"]).getroot()
        self.assertEqual(root_el.tag, "{urn:ASC:MHL:v2.0}hashlist")
        self.assertEqual(root_el.get("version"), "2.0")
        entries = jdit.parse_mhl(r["manifest"])
        by_file = {e["file"]: e for e in entries}
        self.assertEqual(by_file["a&b.mov"]["size"], 5)
        self.assertEqual(by_file["a&b.mov"]["hashes"]["md5"],
                         hashlib.md5(b"hello").hexdigest())
        self.assertEqual(by_file["a&b.mov"]["actions"]["md5"], "original")

        proc, data = self.run_json("verify", "mhl", "check",
                                   "--mhl", r["manifest"], "--dir", self.media)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(data["result"]["pass"])

        # 改一字节（同大小）→ 哈希不符
        # Flip one byte (same size) -> hash mismatch
        with open(os.path.join(self.media, "a&b.mov"), "wb") as f:
            f.write(b"hellx")
        proc, data = self.run_json("verify", "mhl", "check",
                                   "--mhl", r["manifest"], "--dir", self.media)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(data["result"]["hashDiff"], ["a&b.mov"])

        # 多出文件 → 不通过
        # Extra file -> fail
        with open(os.path.join(self.media, "a&b.mov"), "wb") as f:
            f.write(b"hello")
        with open(os.path.join(self.media, "extra.mov"), "wb") as f:
            f.write(b"new")
        proc, data = self.run_json("verify", "mhl", "check",
                                   "--mhl", r["manifest"], "--dir", self.media)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(data["result"]["extra"], ["extra.mov"])

    def test_second_generation_actions_and_chain(self):
        jdit.create_mhl(self.media, algo="md5")
        with open(os.path.join(self.media, "extra.mov"), "wb") as f:
            f.write(b"new")
        r = jdit.create_mhl(self.media, algo="sha1")
        self.assertEqual(r["generation"], 2)
        self.assertEqual(r["actions"], {"verified": 2, "original": 1})
        chain = jdit._mhl_chain_entries(r["chain"])
        self.assertEqual([e["sequencenr"] for e in chain], [1, 2])
        for e in chain:
            manifest = os.path.join(self.media, "ascmhl", e["path"])
            self.assertEqual(e["c4"], jdit.mhl_hash_file(manifest, "c4"))
            self.assertEqual(len(e["c4"]), 90)

    def test_c4_known_vector(self):
        self.assertEqual(
            jdit._c4_of_digest(hashlib.sha512(b"").digest()),
            "c459dsjfscH38cYeXXYogktxf4Cd9ibshE3BHUo6a58hBXmRQdZrAkZzsWcbWtDg5oQstpDuni4Hirj75GEmTc1sFT")

    def test_standalone_out_and_empty_dir(self):
        out = os.path.join(self.tmp, "list.mhl")
        r = jdit.create_mhl(self.media, algo="c4", out=out)
        self.assertIsNone(r["generation"])
        entries = jdit.parse_mhl(out)
        self.assertTrue(all(len(e["hashes"]["c4"]) == 90 for e in entries))
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        with self.assertRaises(jdit.CliError):
            jdit.create_mhl(empty, algo="md5")

    def test_path_traversal_rejected_in_check(self):
        evil = os.path.join(self.tmp, "evil.mhl")
        with open(evil, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0"?><hashlist version="2.0" '
                    'xmlns="urn:ASC:MHL:v2.0"><hashes><hash>'
                    '<path size="1">../secret.txt</path>'
                    '<md5 action="original">%s</md5></hash></hashes></hashlist>'
                    % hashlib.md5(b"x").hexdigest())
        proc, data = self.run_json("verify", "mhl", "check",
                                   "--mhl", evil, "--dir", self.media)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(data["result"]["invalid"], ["../secret.txt"])

    def test_pure_xxhash_fallback_vectors(self):
        # 纯 Python 兜底已知向量（空输入）+ 分块一致性
        # Pure-Python fallback known vectors (empty input) + chunk consistency
        for algo, expected in (("xxh64", "ef46db3751d8e999"),
                               ("xxh3", "2d06800538d394c2"),
                               ("xxh128", "99aa06d3014798d86001c324468d497f")):
            h = jdit.pure_xxhash(algo)
            h.update(b"")
            self.assertEqual(h.hexdigest(), expected, algo)
        data = bytes(range(256)) * 20
        for algo in ("xxh64", "xxh3", "xxh128"):
            whole = jdit.pure_xxhash(algo)
            whole.update(data)
            chunked = jdit.pure_xxhash(algo)
            for i in range(0, len(data), 13):
                chunked.update(data[i:i + 13])
            self.assertEqual(whole.hexdigest(), chunked.hexdigest(), algo)

    def test_xxh3_check_and_continuation_inherits_algo(self):
        # 别人写的 xxh3 清单（tuu 同口径）：无 xxhash 库也能验；续写沿用 xxh3 标 verified
        # Foreign xxh3 manifest (tuu basis): verifies without the xxhash library;
        # continuation inherits xxh3 and marks verified.
        r1 = jdit.create_mhl(self.media, algo="xxh3")
        entries = jdit.parse_mhl(r1["manifest"])
        self.assertTrue(all("xxh3" in e["hashes"] for e in entries))
        proc, data = self.run_json("verify", "mhl", "check",
                                   "--mhl", r1["manifest"], "--dir", self.media)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(data["result"]["pass"])
        # 不指定算法续写：沿用 xxh3，未改文件 verified，改过的文件 failed
        # Continuation without --algo inherits xxh3; unchanged verified, changed failed
        with open(os.path.join(self.media, "a&b.mov"), "wb") as f:
            f.write(b"hellx")
        r2 = jdit.create_mhl(self.media)
        self.assertEqual(r2["algorithm"], "xxh3")
        self.assertEqual(r2["actions"], {"verified": 1, "failed": 1})
        entries2 = jdit.parse_mhl(r2["manifest"])
        self.assertTrue(all("xxh3" in e["hashes"] for e in entries2))

    def test_ignore_patterns_system_files(self):
        # ._* 与系统目录整目录忽略，清单 ignore 模式齐全
        # ._* and system directories ignored whole; manifest ignore patterns complete
        with open(os.path.join(self.media, "._a&b.mov"), "wb") as f:
            f.write(b"junk")
        for d in (".Spotlight-V100", ".fseventsd", ".Trashes"):
            os.makedirs(os.path.join(self.media, d))
            with open(os.path.join(self.media, d, "x"), "wb") as f:
                f.write(b"junk")
        r = jdit.create_mhl(self.media, algo="md5")
        self.assertEqual(r["files"], 2)
        with open(r["manifest"], encoding="utf-8") as f:
            text = f.read()
        for pat in (".DS_Store", "._*", ".Spotlight-V100", ".fseventsd",
                    ".Trashes", "ascmhl/"):
            self.assertIn("<pattern>%s</pattern>" % pat, text)
        proc, data = self.run_json("verify", "mhl", "check",
                                   "--mhl", r["manifest"], "--dir", self.media)
        self.assertTrue(data["result"]["pass"], proc.stdout)


if __name__ == "__main__":
    unittest.main()
