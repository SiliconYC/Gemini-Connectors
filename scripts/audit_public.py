"""离线检查发布文件和可选历史，输出路径、行号和规则名，不回显匹配内容。"""

import argparse
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = {
    "团队口令": r"(?<![A-Za-z0-9-])[A-HJ-NP-Z2-9]{4}(?:-[A-HJ-NP-Z2-9]{4}){6}(?![A-Za-z0-9-])",
    "团队凭据": r"""(?i)(?:\b(?:cfut|cfat)_[a-z0-9_-]{24,}|(?:GC_PROVISION_TOKEN|GC_DEPLOY_TOKEN|GC_TEAM_CODE|CF_TOKEN|ADMIN_HASH)["']?\s*[:=]\s*["']?[a-z0-9_-]{24,})""",
    "私有发号服务": r"(?i)gc-team-[a-f0-9]{16}\.[a-z0-9-]+\.workers\.dev",
    "个人目录": r"""(?i)(?:[a-z]:[\\/]+(?:users|documents and settings|projects|[0-9]+-coding)[\\/]+|/(?:Users|home)/)[^<\s$\\/{"']+""",
    "私钥": r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
    "凭据串": r"(?<![\w-])(?:eyJ[A-Za-z0-9_+/=-]{48,}|(?:gh[pousr]_|github_pat_|sk-|AKIA)[A-Za-z0-9_-]{16,})",
    "受保护地址": r"/(?:mcp-[\w-]{32,}|[\w-]{32,}/mcp)",
    "DPAPI": r"(?i)01000000d08c9ddf0115d1118c7a00c04fc297eb[a-f0-9]{20,}|AQAAANCMnd8BFdERjHoAwE/Cl\+s|dpapi:[a-z0-9+/=]{40,}",
    "明文密钥": r"""(?i)["']?(?:auth_token|tunnel_token|cf_tunnel_token|cf_api_token|ngrok_authtoken|path_key|api_key|password|client_secret|tunnel_secret)["']?\s*[:=]\s*["'][\w+/=-]{8,}["']""",
    "环境密钥": r"""(?i)(?:^|\s)(?:\$env:)?(?:cf_api_token|cf_tunnel_token|tunnel_token|ngrok_authtoken|cloudflare_api_token|api_key|auth_token|client_secret)\s*=\s*[\w+/-]{16,}={0,2}(?=\s|$)""",
    "授权头": r"""(?i)\bBearer\s+[a-z0-9._~+/-]{24,}=*""",
    "带身份的 URL": r"https?://[^/\s@]+:[^/\s@]+@",
}
FILES = re.compile(
    r"(?i)(?:^|/)(?:credentials\.dat|team\.json|team-invite\.md|\.dev\.vars(?:\..+)?|[^/]+\.local\.toml)$|"
    r"(?:^|/)(?:\.gemini-connectors|\.cloudflared|\.ssh|\.aws|\.kube|logs?|backups|profiles)(?:/|$)"
    r"|(?:^|/)(?:config(?:\.(?!example\.)[^/]+)?\.json|\.env(?:\..+)?|credentials[^/]*\.json|cloudflared\.ya?ml|id_rsa|id_ed25519|[._]netrc|\.npmrc|\.pypirc)$"
    r"|(?:^|/)[^/]*(?:secret|token)[^/]*\.json$"
    r"|\.(?:log(?:\.[^/]+)?|env|token(?:\.[^/]+)?|key|pem|p12|pfx|secret|dpapi|sqlite3?|session|exe|msi|plist|service|local\.json)$"
)


def scan(name: str, body: bytes, terms: tuple[str, ...] = ()) -> list[str]:
    hits = []
    if FILES.search(name):
        hits.append(f"{name}: 本机文件")
    try:
        content = body.decode("utf-8-sig")
    except UnicodeError:
        return [*hits, f"{name}: 非 UTF-8，请人工复核"]
    for n, line in enumerate([name, *content.splitlines()]):
        if any(term.casefold() in line.casefold() for term in terms if term):
            hits.append(f"{name}:{n} 私有标识")
        hits.extend(
            f"{name}:{n} {kind}"
            for kind, pattern in RULES.items()
            if re.search(pattern, line)
        )
    return hits


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def working_files() -> list[str]:
    files = (
        git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
        .decode()
        .split("\0")
    )
    paths = {name for name in files if name and (ROOT / name).is_file()}
    # 额外检查被忽略的本机文件，避免将日志、密钥随目录一起打包。
    for name in (
        git("ls-files", "--others", "--ignored", "--exclude-standard", "-z")
        .decode()
        .split("\0")
    ):
        if FILES.search(name) and not name.startswith((".venv/", "venv/")):
            paths.add(name)
    return sorted(paths)


def audit(history: bool = False, terms: tuple[str, ...] = ()) -> tuple[int, list[str]]:
    findings = []
    count = 0
    if history:
        seen = set()
        for commit in git("rev-list", "--all").decode().splitlines():
            for item in git("ls-tree", "-rz", commit).decode().split("\0"):
                if not item:
                    continue
                info, name = item.split("\t", 1)
                _, kind, oid = info.split()
                if kind != "blob" or (oid, name) in seen:
                    continue
                seen.add((oid, name))
                count += 1
                findings.extend(
                    f"{commit[:10]}:{hit}"
                    for hit in scan(name, git("cat-file", "blob", oid), terms)
                )
    else:
        for name in working_files():
            path = ROOT / name
            count += 1
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                findings.append(f"{name}: 需核对链接")
            else:
                findings.extend(scan(name, path.read_bytes(), terms))
    return count, findings


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history", action="store_true", help="扫描所有本地引用的历史文件版本"
    )
    args = parser.parse_args()
    total, hits = audit(args.history, tuple(os.getenv("GC_AUDIT_TERMS", "").split(",")))
    for hit in hits:
        print(hit)
    print(f"检查 {total} 项，命中 {len(hits)} 项。")
    raise SystemExit(int(bool(hits)))
