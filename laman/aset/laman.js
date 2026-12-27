/* The direct call, the filter and the headline. Everything a service says goes in as text, never as markup. */
"use strict";
(() => {
  const data = JSON.parse(document.getElementById("data").textContent), words = data.words;
  const by = Object.fromEntries(data.services.map((service) => [service.name, service]));
  const $ = (id) => document.getElementById(id);
  const say = (text, values) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]);
  const form = $("form"), pick = $("service"), box = $("question"), send = $("send"), screen = $("reply"), problem = $("problem");
  const hint = $("grain").textContent;
  let turn = 0;

  function make(tag, text, name) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (name) node.className = name;
    return node;
  }

  function show(body) {
    const room = $("answer"), answer = String(body.answer || "");
    room.replaceChildren(make("p", answer, answer.length > 170 ? "said long" : "said"));
    const lang = document.documentElement.lang;
    if (typeof body.confidence === "number") room.append(Object.assign(make("p", say(words.confidence, { value: body.confidence }), "rule"), { lang }));
    room.append(Object.assign(make("h4", words.sources), { lang }));
    const read = Array.isArray(body.evidence) ? body.evidence : [];
    if (read.length) {
      const list = make("ul");
      for (const item of read) {
        const line = make("li"), safe = /^https?:\/\//.test(item.url || "");
        line.append(safe ? Object.assign(make("a", item.source), { href: item.url, rel: "noreferrer" }) : make("span", item.source));
        if (item.retrieved_at) line.append(make("small", say(words.read_at, { time: String(item.retrieved_at).replace("T", " ").replace(/\.\d+|\+00:00/g, "") })));
        list.append(line);
      }
      room.append(list);
    } else room.append(Object.assign(make("p", words.no_sources), { lang }));
    if (Array.isArray(body.limits) && body.limits.length) {
      const list = make("ul");
      for (const limit of body.limits) list.append(make("li", limit));
      room.append(Object.assign(make("h4", words.limits), { lang }), list);
    }
    const whole = make("details");
    whole.append(Object.assign(make("summary", words.raw), { lang }), make("pre", JSON.stringify(body, null, 1)));
    room.append(whole);
  }

  function choose(name) {
    if (!by[name]) return;
    pick.value = name;
    box.value = by[name].ask;
    problem.textContent = "";
    form.action = `/m/${name}`;
    curl();
    if (scene) scene.mark(name);
    label(by[name]);
  }
  function label(service) { $("grain").textContent = service ? `${service.title}: ${data.states[service.state]}` : hint; }
  function curl() { $("curl").textContent = `curl -G ${data.base}/m/${pick.value} --data-urlencode 'question=${box.value.trim().replace(/'/g, "'\\''")}'`; }

  async function ask(event) {
    event.preventDefault();
    const question = box.value.trim(), name = pick.value, mine = ++turn;
    problem.textContent = !question ? words.error_empty : question.length > data.max ? say(words.error_long, { max: data.max }) : "";
    if (problem.textContent) { box.focus(); return; }
    send.disabled = true;
    send.textContent = words.asking;
    screen.classList.add("busy");
    const stop = new AbortController(), clock = setTimeout(() => stop.abort(), data.timeout * 1000), started = performance.now();
    try {
      const reply = await fetch(`/m/${encodeURIComponent(name)}?question=${encodeURIComponent(question)}`, { signal: stop.signal });
      if (!reply.ok) throw new Error(String(reply.status));
      const body = await reply.json();
      if (mine !== turn) return;
      $("kind").textContent = `${by[name].title}. ${say(words.reply_live, { ms: Math.round(performance.now() - started) })}`;
      $("asked").textContent = question;
      show(body);
      screen.scrollTop = 0;
      const top = screen.getBoundingClientRect().top;
      if (top > innerHeight * .75) screen.parentElement.scrollIntoView({ block: "start" });
    } catch {
      problem.textContent = words.error_network;
    } finally {
      clearTimeout(clock);
      send.disabled = false;
      send.textContent = words.ask;
      screen.classList.remove("busy");
    }
  }

  const title = $("headline"), spoken = title.textContent;
  let n = 0;
  title.setAttribute("aria-label", spoken);
  title.replaceChildren(...spoken.split(" ").flatMap((word, i) => {
    const whole = make("span", undefined, "word");
    whole.setAttribute("aria-hidden", "true");
    for (const letter of word) { const one = make("span", letter, "letter"); one.style.setProperty("--n", n++); whole.append(one); }
    return i ? [" ", whole] : [whole];
  }));
  title.classList.add("falling");

  const scene = window.Gantang && window.Gantang.scene
    ? window.Gantang.scene($("scene"), data.services, (service) => label(service || by[pick.value]), (service) => choose(service.name)) : null;
  form.addEventListener("submit", ask);
  pick.addEventListener("change", () => choose(pick.value));
  box.addEventListener("input", curl);
  document.addEventListener("click", (event) => {
    const link = event.target.closest(".pick");
    if (link) { choose(link.dataset.service); setTimeout(() => box.focus({ preventScroll: true }), 0); }
  });
  if (pick.value !== data.first) choose(pick.value);  // the browser may restore an earlier choice
  if (data.sample) show(data.sample);

  const filter = $("filter");
  document.querySelector(".find").hidden = false;
  filter.addEventListener("input", () => {
    const wanted = filter.value.trim().toLowerCase();
    let left = 0;
    for (const shelf of document.querySelectorAll(".shelf")) {
      let here = 0;
      for (const row of shelf.querySelectorAll(".row")) { row.hidden = !row.textContent.toLowerCase().includes(wanted); here += !row.hidden; }
      shelf.hidden = !here;
      left += here;
    }
    document.querySelector("#none span").hidden = left > 0;
  });

  const copy = $("copy");
  if (navigator.clipboard) {
    copy.hidden = false;
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText($("curl").textContent); copy.textContent = words.copied; } catch { getSelection().selectAllChildren($("curl")); }
      setTimeout(() => { copy.textContent = words.copy; }, 2000);
    });
  }
})();
