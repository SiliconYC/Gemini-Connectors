import secrets
from pathlib import Path, PureWindowsPath

from scripts.admin.team_store import generate
from scripts.audit_public import scan
from shared.path_guard.guard import api_敏感


def test_public_gate():
    private = secrets.token_hex(12)
    for text in [
        "eyJ" + secrets.token_urlsafe(64),
        "dpapi:" + secrets.token_hex(48),
        "https://mcp-alice-win.example.com/mcp-" + secrets.token_urlsafe(32),
        str(PureWindowsPath("C:/", "Users", private, "my-project")),
        "https://example.org/mcp-" + private * 2 + "-",
        "-----BEGIN " + "PRIVATE KEY-----",
        "CF_API_TOKEN=" + repr(private),
        "export CF_TUNNEL_TOKEN=" + private,
        "Bearer " + private,
        generate(),
        "cfut_" + private,
        "GC_DEPLOY_TOKEN=" + private,
        "https://gc-team-" + secrets.token_hex(8) + ".demo.workers.dev",
    ]:
        result = scan("note.md", text.encode())
        assert result and text not in str(result)
    assert scan("note.md", private.encode(), (private,))
    for name in (
        "local.env",
        "test.log",
        "secret.dpapi",
        "config.json",
        "profiles/test.json",
        "access.token",
        "config.local.json",
        "tunnel.log.1.gz",
        ".cloudflared/client.json",
        "admin/credentials.dat",
        "team.json",
        "admin/team-invite.md",
        ".dev.vars",
    ):
        assert scan(name, b"")
    for name in ("test.env", "test.dpapi", "key.token", ".ssh", ".aws", ".cloudflared"):
        assert api_敏感(name)
    assert not scan(
        "templates/config.example.json",
        Path("templates/config.example.json").read_bytes(),
    )
