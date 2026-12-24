import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";
import { Registry } from "./worker.mjs";
import { Cloudflare } from "./cloudflare.mjs";
const hash = (v) => createHash("sha256").update(v).digest("hex");
const key = () => randomBytes(32).toString("base64url");
const admin = key(),
  code = key(),
  device = key(),
  label = "Office 1";
const env = {
  ACCOUNT: randomBytes(16).toString("hex"),
  ZONE: randomBytes(16).toString("hex"),
  CF_TOKEN: key(),
  DOMAIN: "example.com",
  PREFIX: "gc-test-",
  ADMIN_HASH: hash(admin),
};
const item = { device, label };
function fixture() {
  const cache = new Map();
  const registry = new Registry(
    {
      storage: {
        get: (k) => structuredClone(cache.get(k)),
        put: (k, v) => cache.set(k, structuredClone(v)),
      },
      blockConcurrencyWhile: (cb) => cb(),
    },
    env,
  );
  const tunnels = new Map(),
    records = new Map(),
    calls = [];
  let errorAfter = "";
  const api = new Cloudflare(env, async (url, opts) => {
    assert.equal(opts.headers.Authorization, "Bearer " + env.CF_TOKEN);
    assert.equal(opts.redirect, "manual");
    const { pathname, searchParams } = new URL(url);
    const path = pathname.slice("/client/v4".length);
    const data = JSON.parse(opts.body ?? "{}");
    const op = opts.method + " " + path;
    calls.push(op);
    let result = {};
    if (path === api.tunnels) {
      if (opts.method === "POST") {
        const id = crypto.randomUUID();
        result = { ...data, id };
        tunnels.set(id, { ...result });
      } else
        result = [...tunnels.values()].filter((t) =>
          searchParams.has("uuid")
            ? t.id === searchParams.get("uuid")
            : t.name === searchParams.get("name"),
        );
    } else if (path === api.records) {
      if (opts.method === "POST") {
        result = { ...data, id: randomBytes(16).toString("hex") };
        records.set(result.id, result);
      } else
        result = [...records.values()].filter(
          (t) => t.name === searchParams.get("name"),
        );
    } else if (path.startsWith(api.records + "/")) {
      assert.equal(opts.method, "DELETE");
      assert(records.delete(path.split("/").at(-1)));
    } else {
      const [id, action] = path.slice(api.tunnels.length + 1).split("/");
      const t = tunnels.get(id);
      assert(t);
      if (action === "configurations") {
        if (opts.method === "PUT") t.config = data.config;
        if (t.config === undefined) return new Response(null, { status: 404 });
        result = { config: t.config };
      } else if (action === "token")
        result = t.token ??= btoa(
          JSON.stringify({ a: env.ACCOUNT, t: id, s: key() }),
        );
      else if (opts.method === "PATCH")
        assert.equal(atob(data.tunnel_secret).length, 32);
      else if (action === "connections") assert.equal(opts.method, "DELETE");
      else {
        assert.equal(opts.method, "DELETE");
        tunnels.delete(id);
      }
    }
    if (errorAfter === op) {
      errorAfter = "";
      throw new Error("connection lost");
    }
    return Response.json({ success: true, result });
  });
  const run = (path, bearer, body = {}, ip = "loopback") =>
    registry.handle("/v1/" + path, body, bearer, ip, api);
  const init = () =>
    run("admin/rotate", admin, { version: 0, codeHash: hash(code) });
  return {
    run,
    init,
    registry,
    cache,
    records,
    tunnels,
    api,
    calls,
    interrupt: (path) => {
      errorAfter = path;
    },
  };
}

test("中断后只回收仍为空或符合原登记的隧道，不碰他人添加的路由", async () => {
  const { init, run, interrupt, api, tunnels, calls } = fixture();
  await init();
  interrupt("POST " + api.tunnels);
  await assert.rejects(run("join", code, item), /connection lost/);
  const t = [...tunnels.values()][0];
  t.config = {
    ingress: [
      { hostname: "other.example.com", service: "http://127.0.0.1:1234" },
    ],
  };
  await assert.rejects(run("leave", device), { status: 409 });
  assert(!calls.some((s) => /^(PATCH|DELETE)/.test(s)));
  delete t.config;
  await run("leave", device);
  assert.equal(tunnels.size, 0);
});

test("共享口令不能列出、撤销其他设备或指定域名、回源", async () => {
  const { init, run, cache, calls } = fixture();
  await init();
  for (const cmd of [
    "admin/status",
    "admin/revoke",
    "admin/rotate",
    "admin/reset",
    "admin/finish",
    "admin/adopt",
  ])
    await assert.rejects(run(cmd, code), { status: 401 });
  await assert.rejects(
    run("join", code, { ...item, host: "other.example.com" }),
    { status: 400 },
  );
  await assert.rejects(run("join", code, { ...item, label: "a\nb" }), {
    status: 400,
  });
  assert.equal(calls.length, 0);
  const a = await run("join", code, item);
  const b = await run("join", code, { device: key(), label });
  assert.notEqual(a.host, b.host);
  assert.deepEqual(await run("status", code), { state: "absent" });
  await run("leave", code);
  assert.equal((await run("status", device)).state, "active");
  const info = await run("admin/status", admin);
  assert.equal(info.devices.length, 2);
  for (const s of [code, admin, device, a.token, env.CF_TOKEN]) {
    assert(!JSON.stringify(cache.get("state")).includes(s));
    assert(!JSON.stringify(info).includes(s));
  }
});

test("丢失创建响应后恢复，重复申请保持一台，退出轮换并断开", async () => {
  const { run, init, api, interrupt, tunnels, records, calls } = fixture();
  await init();
  for (const path of [api.tunnels, api.records]) {
    interrupt("POST " + path);
    await assert.rejects(run("join", code, item), /connection lost/);
    assert.equal((await run("status", device)).state, "pending");
  }
  const a = await run("join", code, item);
  assert.equal((await run("join", code, item)).id, a.id);
  assert.equal(tunnels.size, 1);
  assert.equal(records.size, 1);
  const t = [...tunnels.values()][0];
  assert.deepEqual(t.config.ingress, [
    { hostname: a.host, service: "http://127.0.0.1:8765" },
    { service: "http_status:404" },
  ]);
  await run("leave", device);
  await run("leave", device);
  assert.equal(tunnels.size + records.size, 0);
  const mutations = calls.filter((s) => /^(PATCH|DELETE)/.test(s));
  assert.equal(mutations.length, 4);
  assert.match(mutations[0], /^PATCH/);
  assert.match(mutations[1], /connections$/);
  assert.match(mutations[2], /dns_records/);
  assert.equal((await run("status", device)).state, "absent");
});

test("正常换口令只影响申请，批量重置拒绝新申请直至清空，旧版本不能提交", async () => {
  const { run, init, api, interrupt } = fixture();
  await init();
  const a = await run("join", code, item);
  const status = () => run("admin/status", admin);
  const next = key(),
    last = key();
  const v = (await status()).version;
  await run("admin/rotate", admin, { version: v, codeHash: hash(next) });
  await assert.rejects(
    run("admin/reset", admin, { version: v, codeHash: hash(last) }),
    { status: 409 },
  );
  await assert.rejects(run("join", code, item), { status: 401 });
  assert.equal((await run("status", device)).id, a.id);
  const b = await run("join", next, { ...item, device: key() });
  await run("admin/reset", admin, {
    version: (await status()).version,
    codeHash: hash(last),
  });
  await assert.rejects(run("join", last, item), { status: 409 });
  await assert.rejects(
    run("admin/finish", admin, { version: (await status()).version }),
    { status: 409 },
  );
  interrupt("DELETE " + api.records + "/" + (await runRecord()));
  async function runRecord() {
    return (await api.call("GET", api.records + "?name=" + a.host))[0].id;
  }
  await assert.rejects(
    run("admin/revoke", admin, { id: a.id }),
    /connection lost/,
  );
  assert((await status()).locked);
  for (const d of [a, b]) await run("admin/revoke", admin, { id: d.id });
  await run("admin/finish", admin, { version: (await status()).version });
  await assert.rejects(run("join", next, item), { status: 401 });
  assert.notEqual((await run("join", last, item)).host, a.host);
});

test("域名或回源被外部改动时拒绝删除", async () => {
  for (const what of ["dns", "route", "rename"]) {
    const { run, init, tunnels, records, calls } = fixture();
    await init();
    const a = await run("join", code, item);
    if (what === "dns") [...records.values()][0].content = "other.example.com";
    else if (what === "rename") [...tunnels.values()][0].name = "other-tunnel";
    else
      [...tunnels.values()][0].config.ingress.push({
        service: "http_status:404",
      });
    await assert.rejects(run("admin/revoke", admin, { id: a.id }), {
      status: 409,
    });
    assert(!calls.some((s) => /^(PATCH|DELETE)/.test(s)));
  }
});

test("导入专用隧道需要管理员及本机凭据，登记不改路由，撤销清理同一台", async () => {
  const { run, init, tunnels, records, calls, cache } = fixture();
  await init();
  const suffix = "alice-win",
    id = crypto.randomUUID(),
    host = "mcp-" + suffix + "." + env.DOMAIN;
  const rid = randomBytes(16).toString("hex");
  const token = btoa(JSON.stringify({ a: env.ACCOUNT, t: id, s: key() }));
  tunnels.set(id, {
    id,
    name: "easy-toolbox-" + suffix,
    config_src: "cloudflare",
    token,
    config: {
      ingress: [
        { hostname: host, service: "http://127.0.0.1:8765" },
        { service: "http_status:404" },
      ],
    },
  });
  records.set(rid, {
    id: rid,
    type: "CNAME",
    name: host,
    proxied: true,
    content: id + ".cfargotunnel.com",
  });
  const body = { device, suffix, proof: hash(token) };
  await assert.rejects(
    run("admin/adopt", admin, { ...body, suffix: "../test" }),
    { status: 400 },
  );
  await assert.rejects(
    run("admin/adopt", admin, { ...body, proof: hash(key()) }),
    { status: 409 },
  );
  assert.equal(cache.get("state").devices.length, 0);
  const d = await run("admin/adopt", admin, body);
  assert.equal(d.host, host);
  assert.deepEqual(await run("admin/adopt", admin, body), d);
  await assert.rejects(run("admin/adopt", admin, { ...body, device: key() }), {
    status: 409,
  });
  await assert.rejects(run("join", code, item), { status: 409 });
  assert.deepEqual(await run("status", device), d);
  assert(calls.every((op) => op.startsWith("GET ")));
  assert(!JSON.stringify(cache.get("state")).includes(token));
  await run("admin/revoke", admin, { id: d.id });
  assert.equal(tunnels.size + records.size, 0);
});

test("连续错误限速，设备上限与小时额度", async () => {
  const { run, init, cache } = fixture();
  await init();
  for (let i = 0; i < 5; i++)
    await assert.rejects(run("join", key(), item), { status: 401 });
  await assert.rejects(run("join", code, item), { status: 429 });
  for (let j = 0; j < 30; j++) {
    if (j === 20) {
      await assert.rejects(run("join", code, item, "another"), { status: 429 });
      cache.get("state").issued = [];
    }
    await run("join", code, { ...item, device: key() }, "another");
  }
  await assert.rejects(run("join", code, item, "another"), { status: 429 });
});

test("错误响应不泄露凭据，拒绝非 HTTPS、查询串、浏览器来源和超长正文", async () => {
  const { registry } = fixture();
  for (const [url, headers, status] of [
    ["https://example.com/v1/admin/status", {}, 401],
    ["http://example.com/v1/status", {}, 400],
    ["https://example.com/v1/status?foo", {}, 400],
    ["https://example.com/v1/status", { Origin: "https://example.org" }, 400],
    ["https://example.com/v1/status", { "content-length": "4000" }, 413],
  ]) {
    const req = new Request(url, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "content-length": "2",
        authorization: "Bearer " + code,
        ...headers,
      },
      body: "{}",
    });
    const r = await registry.fetch(req);
    assert.equal(r.status, status);
    assert.equal(r.headers.get("cache-control"), "no-store");
    assert(!(await r.text()).includes(code));
  }
});
