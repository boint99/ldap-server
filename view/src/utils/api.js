// Fetch wrapper — base rỗng → dùng path tương đối "/api/...".
// Dev: Vite proxy /api → :5000. Production: IIS proxy cùng origin.
const BASE = "";

async function parse(res) {
  let data = {};
  try {
    data = await res.json();
  } catch (_) {
    data = {};
  }
  return { ok: res.ok, status: res.status, data };
}

export const api = {
  get: (path) =>
    fetch(`${BASE}${path}`, { credentials: "include" }).then(parse),
  post: (path, body) =>
    fetch(`${BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
      credentials: "include",
    }).then(parse),
};
