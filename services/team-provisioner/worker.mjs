import { Cloudflare, Failure } from "./cloudflare.mjs";

const enc = new TextEncoder();
async function digest(value) {
  const bytes = await crypto.subtle.digest("SHA-256", enc.encode(value));
  return Array.from(new Uint8Array(bytes), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
function reply(status, body) {
  return Response.json(body, {
    status,
    headers: {
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
function ensure(ok, status = 400, reason = "invalid") {
  if (!ok) throw new Failure(status, reason);
}
function checkFields(body, keys) {
  ensure(
    body &&
      typeof body === "object" &&
      !Array.isArray(body) &&
      Object.keys(body).every((k) => keys.includes(k)) &&
      keys.every((k) => Object.hasOwn(body, k)),
  );
}
const validHash = (h) => typeof h === "string" && /^[a-f0-9]{64}$/.test(h);
const labelPattern = /^[\p{L}\p{N} _.-]{1,40}$/u;
const publicDevice = (d) => ({
  id: d.id,
  host: d.host,
  label: d.label,
  state: d.state,
  created: d.created,
});
function credential(req) {
  const match = /^Bearer ([A-Za-z0-9_-]{20,128})$/.exec(
    req.headers.get("authorization") ?? "",
  );
  ensure(match, 401, "denied");
  return match[1];
}
function pathFor(req) {
  const url = new URL(req.url);
  ensure(
    req.method === "POST" &&
      url.protocol === "https:" &&
      !url.search &&
      !req.headers.has("origin"),
    400,
  );
  ensure(
    /^application\/json(?:;|$)/i.test(req.headers.get("content-type") ?? ""),
    415,
  );
  const size = req.headers.get("content-length");
  ensure(size === null || (Number(size) > 0 && Number(size) <= 2048), 413);
  return url.pathname;
}
async function readBody(req) {
  const reader = req.body?.getReader();
  ensure(reader, 400);
  const bytes = new Uint8Array(2048);
  let pos = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if (pos + value.length > bytes.length) {
      void reader.cancel();
      throw new Failure(413, "invalid");
    }
    bytes.set(value, pos);
    pos += value.length;
  }
  return bytes.slice(0, pos);
}

export default {
  async fetch(req, env) {
    try {
      pathFor(req);
      const id = env.REGISTRY.idFromName("team");
      const body = await readBody(req);
      return await env.REGISTRY.get(id).fetch(req.url, {
        method: "POST",
        headers: req.headers,
        body,
      });
    } catch (e) {
      return e instanceof Failure
        ? reply(e.status, { error: e.message })
        : reply(503, { error: "retry" });
    }
  },
};

// 同一团队只有一个对象。每次回收只做一台，重置中断后仍拒绝发号。
export class Registry {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
  }
  fetch(req) {
    return this.ctx.blockConcurrencyWhile(async () => {
      try {
        const path = pathFor(req);
        let body;
        try {
          body = JSON.parse(new TextDecoder().decode(await readBody(req)));
        } catch (e) {
          throw e instanceof Failure ? e : new Failure(400, "invalid");
        }
        const key = credential(req);
        const ip = req.headers.get("CF-Connecting-IP") ?? "unknown";
        return reply(
          200,
          await this.handle(path, body, key, ip, new Cloudflare(this.env)),
        );
      } catch (e) {
        return e instanceof Failure
          ? reply(e.status, { error: e.message })
          : reply(503, { error: "retry" });
      }
    });
  }

  async handle(path, body, key, ip, api) {
    const store = this.ctx.storage;
    const state = (await store.get("state")) ?? {
      version: 0,
      devices: [],
      issued: [],
      code: null,
      locked: false,
    };
    const save = async () => {
      state.version++;
      await store.put("state", state);
    };
    const drop = async (d) => {
      d.state = "revoking";
      await save();
      await api.revoke(d, async () => {
        state.devices = state.devices.filter((item) => item.id !== d.id);
        await save();
      });
      return { removed: true };
    };
    const hash = await digest(key);
    if (path.startsWith("/v1/admin/")) {
      ensure(
        validHash(this.env.ADMIN_HASH) && hash === this.env.ADMIN_HASH,
        401,
        "denied",
      );
      if (path === "/v1/admin/status" || path === "/v1/admin/doctor") {
        checkFields(body, []);
        if (path.endsWith("/doctor")) await api.check();
        return {
          version: state.version,
          locked: state.locked,
          codeHash: state.code,
          devices: state.devices.map(publicDevice),
        };
      }
      if (path === "/v1/admin/adopt") {
        checkFields(body, ["device", "suffix", "proof"]);
        ensure(!state.locked, 409, "pending");
        ensure(
          typeof body.suffix === "string" &&
            /^[a-z0-9][a-z0-9-]{0,58}$/.test(body.suffix) &&
            typeof body.device === "string" &&
            /^[a-zA-Z0-9_-]{43}$/.test(body.device) &&
            validHash(body.proof),
        );
        const owner = await digest(body.device);
        const existing = state.devices.find((d) => d.owner === owner);
        const suffix = body.suffix;
        const host = "mcp-" + suffix + "." + this.env.DOMAIN;
        if (existing) {
          ensure(
            existing.imported &&
              existing.host === host &&
              existing.state === "active",
            409,
            "ownership",
          );
          return publicDevice(existing);
        }
        ensure(
          state.devices.length < 30 &&
            !state.devices.some((d) => d.host === host),
          409,
          "ownership",
        );
        const d = {
          id: crypto.randomUUID().replaceAll("-", "").slice(0, 24),
          host,
          suffix,
          owner,
          created: Date.now(),
          state: "active",
          name: "easy-toolbox-" + suffix,
          label: "admin-local",
          imported: true,
          creating: true,
          publishing: true,
          configured: true,
        };
        const token = await api.adopt(d);
        ensure(
          typeof token === "string" &&
            token &&
            (await digest(token)) === body.proof,
          409,
          "ownership",
        );
        state.devices.push(d);
        await save();
        return publicDevice(d);
      }
      if (path === "/v1/admin/revoke") {
        checkFields(body, ["id"]);
        const d = state.devices.find((d) => d.id === body.id);
        return d ? drop(d) : { removed: true };
      }
      ensure(
        ["/v1/admin/rotate", "/v1/admin/reset", "/v1/admin/finish"].includes(
          path,
        ),
        404,
      );
      const finish = path.endsWith("/finish");
      checkFields(body, finish ? ["version"] : ["version", "codeHash"]);
      ensure(body.version === state.version, 409, "stale");
      if (finish) {
        ensure(state.locked && !state.devices.length, 409, "pending");
        state.locked = false;
        state.issued = [];
      } else {
        ensure(!state.locked, 409, "pending");
        ensure(
          validHash(body.codeHash) &&
            body.codeHash !== state.code &&
            body.codeHash !== this.env.ADMIN_HASH,
        );
        state.code = body.codeHash;
        state.locked = path.endsWith("/reset");
      }
      await save();
      return { version: state.version, locked: state.locked };
    }

    if (path === "/v1/status" || path === "/v1/leave") {
      checkFields(body, []);
      const d = state.devices.find((d) => d.owner === hash);
      if (path === "/v1/leave") return d ? drop(d) : { removed: true };
      return d ? publicDevice(d) : { state: "absent" };
    }
    ensure(path === "/v1/join", 404);
    const now = Date.now();
    const rateKey = "rate:" + (await digest(ip)).slice(0, 3);
    const failures = ((await store.get(rateKey)) ?? []).filter(
      (t) => t > now - 60000,
    );
    ensure(failures.length < 5, 429, "limit");
    if (!state.code || hash !== state.code) {
      await store.put(rateKey, [...failures, now]);
      throw new Failure(401, "denied");
    }
    ensure(!state.locked, 409, "pending");
    checkFields(body, ["device", "label"]);
    ensure(
      typeof body.device === "string" &&
        /^[a-zA-Z0-9_-]{43}$/.test(body.device) &&
        body.device !== key &&
        typeof body.label === "string" &&
        labelPattern.test(body.label),
    );
    const owner = await digest(body.device);
    let d = state.devices.find((d) => d.owner === owner);
    if (!d) {
      state.issued = state.issued.filter((t) => t > now - 3600000);
      ensure(
        state.devices.length < 30 && state.issued.length < 20,
        429,
        "capacity",
      );
      const id = crypto.randomUUID().replaceAll("-", "").slice(0, 24);
      d = {
        id,
        owner,
        created: now,
        state: "pending",
        label: body.label,
        name: this.env.PREFIX + id,
        host: "mcp-" + id + "." + this.env.DOMAIN,
      };
      state.devices.push(d);
      state.issued.push(now);
      await save();
    }
    ensure(d.state !== "revoking", 409, "pending");
    ensure(!d.imported, 409, "ownership");
    const token = await api.issue(d, save);
    d.state = "active";
    await save();
    return { ...publicDevice(d), token };
  }
}
