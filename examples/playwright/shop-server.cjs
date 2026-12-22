// A small shop. Like a real one it answers slowly, and it allows one session
// for each user: a new sign in ends the older session.
const http = require("node:http");
const sessions = new Map();

const page = `<!doctype html><title>Shop</title>
<ul id="cart"></ul>
<button data-item="shirt" disabled>Add shirt</button>
<button data-item="hat" disabled>Add hat</button>
<script>
  const user = new URLSearchParams(location.search).get("user") || "guest";
  const buttons = document.querySelectorAll("button");
  let session;
  const call = async (path, options) => {
    const answer = await fetch(path + (session ? "?session=" + session : "?user=" + user), options);
    if (!answer.ok) throw new Error("signed out");
    return answer.json();
  };
  const show = (items) => {
    document.querySelector("#cart").replaceChildren(...items.map((name) => {
      const li = document.createElement("li");
      li.textContent = name;
      return li;
    }));
    buttons.forEach((b) => { b.disabled = false; });
  };
  const fail = () => show(["You were signed out"]);
  buttons.forEach((b) => { b.onclick = () => call("/cart/" + b.dataset.item, { method: "POST" }).then(show, fail); });
  call("/login").then((id) => { session = id; return call("/cart"); }).then(show, fail);
</script>`;

function answer(url, method) {
  if (url.pathname === "/login") {
    const user = url.searchParams.get("user"), id = user + "-" + Math.random().toString(36).slice(2);
    for (const [old, s] of sessions) if (s.user === user) sessions.delete(old);
    sessions.set(id, { user, items: ["mug"] });
    return id;
  }
  const session = sessions.get(url.searchParams.get("session"));
  if (session && method === "POST") session.items.push(url.pathname.split("/").pop());
  return session && session.items;
}

http.createServer((request, response) => {
  const url = new URL(request.url, "http://localhost");
  if (url.pathname === "/") {
    response.setHeader("content-type", "text/html");
    return response.end(page);
  }
  setTimeout(() => {
    const result = answer(url, request.method);
    response.writeHead(result ? 200 : 401, { "content-type": "application/json" });
    response.end(JSON.stringify(result || null));
  }, Math.random() * (url.pathname === "/login" ? 300 : 800));
}).listen(Number(process.argv[2]), "127.0.0.1");
