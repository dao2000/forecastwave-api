const ALLOWED_DATASETS = new Set(["tides", "tides2", "tides3", "waves", "waves_om", "currency"]);
const KV_CACHE_TTL = 300;

async function verifySecret(provided, expected) {
  if (!provided || !expected) return false;
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(String(provided))),
    crypto.subtle.digest("SHA-256", enc.encode(String(expected))),
  ]);
  return crypto.subtle.timingSafeEqual(a, b);
}

function jsonResponse(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...extraHeaders,
    },
  });
}

function round4(val) {
  return Math.round((val + Number.EPSILON) * 10000) / 10000;
}

function safeDecode(segment) {
  try {
    return decodeURIComponent(segment);
  } catch {
    return null;
  }
}

async function isAuthorizedUpload(request, env) {
  const auth = request.headers.get("Authorization") || "";
  const token = auth.startsWith("Bearer ") ? auth.slice(7) : "";
  return await verifySecret(token, env.UPLOAD_SECRET);
}

async function handleSpotLookup(env, kvKey, point, unwrapDays) {
  const dataset = await env.SURF_KV.get(kvKey, { type: "json", cacheTtl: KV_CACHE_TTL });
  if (!Array.isArray(dataset)) {
    return jsonResponse({ Error: "Dataset not initialized" }, 503);
  }
  const spot = dataset.find((item) => item && item.tide_spot === point);
  if (!spot) {
    return jsonResponse({ Error: "Spot not found" }, 404);
  }
  return jsonResponse(unwrapDays ? spot.days : spot, 200, {
    "Cache-Control": "public, max-age=60",
  });
}

async function handleCurrency(env, mode, rawCur1, rawCur2) {
  const queryset = await env.SURF_KV.get("currency", { type: "json", cacheTtl: KV_CACHE_TTL });
  if (!queryset || typeof queryset !== "object" || !queryset.conversion_rates) {
    return jsonResponse({ Error: "Dataset not initialized" }, 503);
  }
  const rates = queryset.conversion_rates;
  const cur1 = rawCur1.toUpperCase();
  const cur2 = rawCur2.toUpperCase();

  if (mode === 1) {
    return jsonResponse(queryset, 200, { "Cache-Control": "public, max-age=60" });
  }
  if (mode === 2) {
    if (Object.prototype.hasOwnProperty.call(rates, cur1)) {
      return jsonResponse(rates[cur1], 200, { "Cache-Control": "public, max-age=60" });
    }
    return jsonResponse("{Валюта " + cur1 + " отсутствует в списке}");
  }
  if (mode === 3) {
    if (Object.prototype.hasOwnProperty.call(rates, cur1) && Object.prototype.hasOwnProperty.call(rates, cur2)) {
      const var1 = Number(rates[cur1]);
      const var2 = Number(rates[cur2]);
      if (var2 !== 0) {
        return jsonResponse(round4(var1 / var2), 200, { "Cache-Control": "public, max-age=60" });
      }
      return jsonResponse("{Деление на ноль. Вторая валюта имеет нулевое значение}");
    }
    return jsonResponse("{Одна из валют отсутствует в списке}");
  }
  if (mode === 4) {
    if (Object.prototype.hasOwnProperty.call(rates, cur1)) {
      const var1 = Number(rates[cur1]);
      if (var1 === 0) {
        return jsonResponse("{Деление на ноль. Выбранная валюта имеет нулевое значение}");
      }
      const scaled = {};
      for (const [code, value] of Object.entries(rates)) {
        scaled[code] = round4(Number(value) / var1);
      }
      return jsonResponse({ ...queryset, conversion_rates: scaled }, 200, { "Cache-Control": "public, max-age=60" });
    }
    return jsonResponse("{Валюта " + cur1 + " отсутствует в списке}");
  }
  if (mode === 5) {
    if ((cur1 === "ALL" || Object.prototype.hasOwnProperty.call(rates, cur1)) && Object.prototype.hasOwnProperty.call(rates, cur2)) {
      const var2 = Number(rates[cur2]);
      if (var2 === 0) {
        return jsonResponse("{Деление на ноль. Вторая валюта имеет нулевое значение}");
      }
      if (cur1 === "ALL") {
        const scaled = {};
        for (const [code, value] of Object.entries(rates)) {
          scaled[code] = round4(Number(value) / var2);
        }
        return jsonResponse({ ...queryset, conversion_rates: scaled }, 200, { "Cache-Control": "public, max-age=60" });
      }
      const var1 = Number(rates[cur1]);
      return jsonResponse(round4(var1 / var2), 200, { "Cache-Control": "public, max-age=60" });
    }
    return jsonResponse("{Одна из валют отсутствует в списке}");
  }
  return jsonResponse({ Error: "Key  incorrect" }, 400);
}

async function handleUpload(request, env, dataset) {
  if (!(await isAuthorizedUpload(request, env))) {
    return jsonResponse({ Error: "Unauthorized" }, 401);
  }
  if (!ALLOWED_DATASETS.has(dataset)) {
    return jsonResponse({ Error: "Unknown dataset" }, 400);
  }
  const raw = await request.text();
  if (!raw || raw.length > 10 * 1024 * 1024) {
    return jsonResponse({ Error: "Invalid payload size" }, 400);
  }
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return jsonResponse({ Error: "Invalid JSON" }, 400);
  }
  if (dataset === "currency") {
    if (!parsed || typeof parsed !== "object" || !parsed.conversion_rates || Object.keys(parsed.conversion_rates).length === 0) {
      return jsonResponse({ Error: "Currency payload must contain non-empty conversion_rates" }, 400);
    }
  } else {
    if (!Array.isArray(parsed) || parsed.length === 0) {
      return jsonResponse({ Error: "Spot dataset must be a non-empty JSON array" }, 400);
    }
  }
  const updatedAt = new Date().toISOString();
  await env.SURF_KV.put(dataset, raw, { metadata: { updatedAt, bytes: raw.length } });
  console.log(JSON.stringify({ event: "dataset_uploaded", dataset, bytes: raw.length, updatedAt }));
  return jsonResponse({ ok: true, dataset, bytes: raw.length, updatedAt });
}

async function handleGetDataset(request, env, dataset) {
  if (!(await isAuthorizedUpload(request, env))) {
    return jsonResponse({ Error: "Unauthorized" }, 401);
  }
  if (!ALLOWED_DATASETS.has(dataset)) {
    return jsonResponse({ Error: "Unknown dataset" }, 400);
  }
  const raw = await env.SURF_KV.get(dataset, { type: "text" });
  if (raw === null) {
    return jsonResponse({ Error: "Dataset not found" }, 404);
  }
  return new Response(raw, {
    status: 200,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

async function handleStatus(request, env) {
  if (!(await isAuthorizedUpload(request, env))) {
    return jsonResponse({ Error: "Unauthorized" }, 401);
  }
  const listed = await env.SURF_KV.list();
  const datasets = Object.fromEntries(listed.keys.map((k) => [k.name, k.metadata || {}]));
  return jsonResponse({ ok: true, datasets });
}

export default {
  async fetch(request, env) {
    try {
      const url = new URL(request.url);
      const path = url.pathname;

      if (request.method === "PUT" && path.startsWith("/_upload/")) {
        return await handleUpload(request, env, path.slice("/_upload/".length));
      }

      if (request.method !== "GET" && request.method !== "HEAD") {
        return jsonResponse({ Error: "Method not allowed" }, 405);
      }

      if (path === "/") {
        return new Response("Что-то есть!!", {
          status: 200,
          headers: { "Content-Type": "text/plain; charset=utf-8" },
        });
      }

      if (path === "/health") {
        return jsonResponse({ ok: true, service: "forecastwave-api" });
      }

      if (path === "/_status") {
        return await handleStatus(request, env);
      }

      if (path.startsWith("/_dataset/")) {
        return await handleGetDataset(request, env, path.slice("/_dataset/".length));
      }

      const wavesKeyMatch = path.match(/^\/(waves_key|waves_om_key)\/(.+)$/);
      if (wavesKeyMatch) {
        const [, route, rawPoint] = wavesKeyMatch;
        const providedKey = request.headers.get("Key");
        if (!(await verifySecret(providedKey, env.HEADER_API_KEY))) {
          return jsonResponse({ Error: "Key  incorrect" }, 403);
        }
        const point = safeDecode(rawPoint);
        if (!point) return jsonResponse({ Error: "Invalid spot encoding" }, 400);
        const kvKey = route === "waves_om_key" ? "waves_om" : "waves";
        return await handleSpotLookup(env, kvKey, point, true);
      }

      const keyRouteMatch = path.match(/^\/(tides|tides2|tides3|waves1|waves_om)\/(\d+)-(.+)$/);
      if (keyRouteMatch) {
        const [, route, providedKey, rawPoint] = keyRouteMatch;
        if (!(await verifySecret(providedKey, env.URL_API_KEY))) {
          return jsonResponse({ Error: "Key  incorrect" }, 403);
        }
        const point = safeDecode(rawPoint);
        if (!point) return jsonResponse({ Error: "Invalid spot encoding" }, 400);
        const kvKey = route === "waves1" ? "waves" : route;
        const unwrapDays = route === "waves1" || route === "waves_om";
        return await handleSpotLookup(env, kvKey, point, unwrapDays);
      }

      const currencyMatch = path.match(/^\/currency\/(\d+)-([^-]+)-([^-]+)$/);
      if (currencyMatch) {
        const mode = Number(currencyMatch[1]);
        const cur1 = safeDecode(currencyMatch[2]);
        const cur2 = safeDecode(currencyMatch[3]);
        if (!cur1 || !cur2) return jsonResponse({ Error: "Invalid currency encoding" }, 400);
        return await handleCurrency(env, mode, cur1, cur2);
      }

      return jsonResponse({ Error: "Not found" }, 404);
    } catch (err) {
      console.error(JSON.stringify({
        event: "unhandled_error",
        path: new URL(request.url).pathname,
        error: err instanceof Error ? err.message : String(err),
      }));
      return jsonResponse({ Error: "Internal server error" }, 500);
    }
  },
};
