// 只操作本次部署登记并核实的名称和 ID。厂商响应、凭据和请求正文不进入错误消息。
export class Failure extends Error {
  constructor(status, reason) {
    super(reason);
    this.status = status;
  }
}

function requireMatch(ok) {
  if (!ok) throw new Failure(409, "ownership");
}

function unique(rows) {
  requireMatch(Array.isArray(rows) && rows.length <= 1);
  return rows[0];
}

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const origin = "http://127.0.0.1:8765";
function checkRoutes(config, host, pending) {
  const rules = config?.ingress ?? [];
  requireMatch(
    !config?.["warp-routing"]?.enabled &&
      !Object.keys(config?.originRequest ?? {}).length &&
      Object.keys(config ?? {}).every((k) =>
        ["ingress", "warp-routing", "originRequest"].includes(k),
      ),
  );
  for (const rule of rules) {
    requireMatch(
      !rule.path &&
        !Object.keys(rule.originRequest ?? {}).length &&
        Object.keys(rule).every((k) =>
          ["hostname", "path", "service", "originRequest"].includes(k),
        ),
    );
  }
  if (
    pending &&
    (!rules.length ||
      (rules.length === 1 &&
        !rules[0].hostname &&
        rules[0].service === "http_status:404"))
  )
    return false;
  requireMatch(
    rules.length === 2 &&
      rules[0].hostname === host &&
      rules[0].service === origin &&
      !rules[1].hostname &&
      rules[1].service === "http_status:404",
  );
  return true;
}

export class Cloudflare {
  constructor(env, send = (url, options) => fetch(url, options)) {
    this.env = env;
    this.send = send;
    this.tunnels = "/accounts/" + env.ACCOUNT + "/cfd_tunnel";
    this.records = "/zones/" + env.ZONE + "/dns_records";
    this.signal = AbortSignal.timeout(21000);
  }

  async call(method, path, body) {
    const r = await this.send("https://api.cloudflare.com/client/v4" + path, {
      method,
      headers: {
        Authorization: "Bearer " + this.env.CF_TOKEN,
        "Content-Type": "application/json",
      },
      redirect: "manual",
      signal: this.signal,
      body: body && JSON.stringify(body),
    });
    if (!r.ok) throw new Failure(502, "cloudflare_" + r.status);
    const result = await r.json();
    if (
      result.success !== true ||
      !("result" in result) ||
      result.result_info?.total_pages > 1
    )
      throw new Failure(502, "cloudflare");
    return result.result;
  }

  async check() {
    await this.call(
      "GET",
      this.tunnels + "?is_deleted=false&name=gc-check-" + crypto.randomUUID(),
    );
    await this.call(
      "GET",
      this.records +
        "?name=gc-check-" +
        crypto.randomUUID() +
        "." +
        this.env.DOMAIN,
    );
  }

  async routes(d, path) {
    // 创建后可能在写入回源规则前断网。只有从未完成配置的登记允许空路由。
    let config;
    try {
      config = (await this.call("GET", path + "/configurations"))?.config;
    } catch (e) {
      if (
        d.configured ||
        !(e instanceof Failure) ||
        e.message !== "cloudflare_404"
      )
        throw e;
    }
    return checkRoutes(config, d.host, !d.configured);
  }

  verifyTunnel(d, t) {
    requireMatch(
      t &&
        uuid.test(t.id) &&
        t.name === d.name &&
        !t.deleted_at &&
        (t.account_tag ?? this.env.ACCOUNT) === this.env.ACCOUNT &&
        (!d.tunnel || t.id === d.tunnel) &&
        (t.tun_type ?? "cfd_tunnel") === "cfd_tunnel" &&
        (t.config_src === "cloudflare" ||
          (!t.config_src && t.remote_config === true)),
    );
    return t.id;
  }

  verifyRecord(d, r) {
    requireMatch(
      r &&
        /^[a-f0-9]{32}$/.test(r.id) &&
        (!d.record || d.record === r.id) &&
        r.name === d.host &&
        r.type === "CNAME" &&
        r.proxied === true &&
        r.content.replace(/\.$/, "") === d.tunnel + ".cfargotunnel.com",
    );
    return r.id;
  }

  async adopt(d) {
    const { tunnel, record } = await this.lookup(d);
    requireMatch(tunnel && record);
    const path = this.tunnels + "/" + d.tunnel;
    checkRoutes(
      (await this.call("GET", path + "/configurations")).config,
      d.host,
      false,
    );
    return await this.call("GET", path + "/token");
  }

  async lookup(d) {
    requireMatch(/^[a-f0-9]{24}$/.test(d.id));
    const tag = d.imported ? d.suffix : d.id;
    requireMatch(/^[a-z0-9][a-z0-9-]{0,58}$/.test(tag));
    requireMatch(
      d.name === (d.imported ? "easy-toolbox-" : this.env.PREFIX) + tag &&
        d.host === "mcp-" + tag + "." + this.env.DOMAIN,
    );
    const tunnel = unique(
      await this.call("GET", this.tunnels + "?is_deleted=false&name=" + d.name),
    );
    const record = unique(
      await this.call("GET", this.records + "?name=" + d.host),
    );
    if (tunnel) {
      requireMatch(d.creating);
      d.tunnel = this.verifyTunnel(d, tunnel);
    }
    if (record) {
      requireMatch(d.publishing && d.tunnel);
      d.record = this.verifyRecord(d, record);
    }
    if (!tunnel && d.tunnel) {
      // 名称缺失时仍需防止隧道只是被改名而仍在接收流量。
      const active = await this.call(
        "GET",
        this.tunnels + "?is_deleted=false&uuid=" + d.tunnel,
      );
      requireMatch(Array.isArray(active) && active.length === 0);
    }
    return { tunnel, record };
  }

  // 每次发起不可逆请求前记录意图。HTTP 超时后同一设备可以续做。
  async issue(d, save) {
    const { tunnel, record } = await this.lookup(d);
    if (!tunnel) {
      requireMatch(!d.tunnel && !record);
      d.creating = true;
      await save();
      const created = await this.call("POST", this.tunnels, {
        name: d.name,
        config_src: "cloudflare",
      });
      d.tunnel = this.verifyTunnel(d, created);
      await save();
    }
    const path = this.tunnels + "/" + d.tunnel;
    if (!tunnel || !(await this.routes(d, path))) {
      const ingress = [
        { hostname: d.host, service: origin },
        { service: "http_status:404" },
      ];
      const response = await this.call("PUT", path + "/configurations", {
        config: { ingress },
      });
      checkRoutes(response.config, d.host, false);
    }
    d.configured = true;
    if (!record) {
      requireMatch(!d.record);
      d.publishing = true;
      await save();
      d.record = this.verifyRecord(
        d,
        await this.call("POST", this.records, {
          type: "CNAME",
          name: d.host,
          content: d.tunnel + ".cfargotunnel.com",
          proxied: true,
        }),
      );
      await save();
    }
    const token = await this.call("GET", path + "/token");
    const values = JSON.parse(atob(token));
    requireMatch(
      values.t === d.tunnel && values.a === this.env.ACCOUNT && values.s,
    );
    return token;
  }

  async revoke(d, save) {
    const { tunnel, record } = await this.lookup(d);
    if (tunnel) {
      const path = this.tunnels + "/" + d.tunnel;
      await this.routes(d, path);
      // 轮换不能终止活跃副本，必须另外断开连接。
      const fresh = btoa(
        String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))),
      );
      await this.call("PATCH", path, { tunnel_secret: fresh });
      await this.call("DELETE", path + "/connections");
    }
    if (record) await this.call("DELETE", this.records + "/" + d.record);
    if (tunnel) await this.call("DELETE", this.tunnels + "/" + d.tunnel);
    const remaining = await this.lookup(d);
    if (remaining.record || remaining.tunnel) throw new Failure(503, "retry");
    await save();
  }
}
