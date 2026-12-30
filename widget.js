const { html, hooks, live: state = window.DashHub.state, registerWidget, Icon, Empty, openSheet, t, locale, now, editing } = window.DashHub;
const { useState, useEffect, useLayoutEffect, useRef } = hooks;

const src = (id, size = "small") => `/p/fortnite/picture?id=${id}&size=${size}`;
const number = (n, digits = 0) => (n == null ? "–" : n.toLocaleString(locale(), { maximumFractionDigits: digits }));
const percent = (n) => (n / 100).toLocaleString(locale(), { style: "percent", maximumFractionDigits: 1 });
const backdrop = (o) => (o.colors.length ? `background: linear-gradient(160deg, ${o.colors[0]}, ${o.colors[1] ?? o.colors[0]})` : "");

const art = (o) => `fortnite-art${o.photo ? " photo" : ""}`;
const shade = (o) => (o.ink ? `background: linear-gradient(transparent, ${o.ink}e6 55%, ${o.ink})` : "");

function chosen(offers, w) {
  const show = w.show || "all";
  if (show === "all") return offers;
  return offers.filter((o) => (show === "new" || show === "leaving" ? o[show] : o.kind === show));
}

function missing(part, icon) {
  const s = state.value.fortnite;
  if (!s) return html`<${Empty} icon=${icon} title=${t("fortnite.is_off")} hint=${t("fortnite.turn_it_on")} />`;
  const problem = s.problems[part];
  if (problem) return html`<${Empty} icon=${icon} title=${t("fortnite.not_available")} hint=${t(`fortnite.problem_${problem}`)} />`;
  return html`<${Empty} icon=${icon} title=${t("fortnite.loading")} />`;
}

function left(until) {
  const minutes = Math.max(0, Math.ceil((until - now()) / 60));
  const [d, h, m] = [Math.floor(minutes / 1440), Math.floor(minutes / 60) % 24, minutes % 60];
  if (d) return t("fortnite.days_hours", { d, h });
  return h ? t("fortnite.hours_minutes", { h, m }) : t("fortnite.minutes", { m });
}

const reset = () => (Math.floor(now() / 86400) + 1) * 86400;

function useTick(seconds) {
  const [, tick] = useState(0);
  useEffect(() => {
    const wait = setTimeout(() => tick((n) => n + 1), (seconds - (now() % seconds)) * 1000 + 50);
    return () => clearTimeout(wait);
  });
  return Math.floor(now() / seconds);
}

function Price({ offer }) {
  const vbuck = state.value.fortnite?.vbuck;
  return html`
    <span class="fortnite-price">
      ${vbuck && html`<img src=${src(vbuck)} alt="V-Bucks" />`}
      <b>${number(offer.price)}</b>
      ${offer.was && html`<s>${number(offer.was)}</s>`}
    </span>`;
}

const Badge = ({ offer }) => (offer.leaving || offer.new) && html`
  <span class=${`fortnite-badge${offer.leaving ? " leaving" : ""}`}>${t(offer.leaving ? "fortnite.last_day" : "fortnite.new")}</span>`;

function Offer({ offer }) {
  useTick(60);
  return html`
    <div class="fortnite-offer" style=${backdrop(offer)}>
      ${offer.img && html`<img class="fortnite-art" src=${src(offer.img, "large")} alt="" />`}
      <div class="fortnite-about">
        ${offer.section && html`<span class="fortnite-section">${offer.section}</span>`}
        <h2>${offer.name}</h2>
        ${offer.sub && html`<p>${offer.sub}</p>`}
        ${offer.text && html`<p>${offer.text}</p>`}
        <${Price} offer=${offer} />
        <p>${t("fortnite.leaves_in", { time: left(offer.until) })}</p>
        ${offer.items.length > 0 && html`
          <ul>${offer.items.map(([name, type], i) => html`<li key=${i}><b>${name}</b>${type && html`<span>${type}</span>`}</li>`)}</ul>`}
      </div>
    </div>`;
}

const openOffer = (w, offer) => !editing.value && openSheet(Offer, { offer }, w.id);

function Cell({ w, offer: o }) {
  return html`
    <button class=${`fortnite-cell${o.kind === "bundle" ? " wide" : ""}`} style=${backdrop(o)} aria-label=${`${o.name}, ${o.price} V-Bucks`} onClick=${() => openOffer(w, o)}>
      ${o.img && html`<img class=${art(o)} src=${src(o.img)} alt="" loading="lazy" decoding="async" />`}
      <${Badge} offer=${o} />
      <span class="fortnite-label" style=${shade(o)}><b>${o.name}</b><${Price} offer=${o} /></span>
    </button>`;
}

const CHIPS = [["all", "all"], ["new", "chip_new"], ["leaving", "chip_leaving"], ["bundle", "bundles"], ["outfit", "outfits"], ["track", "jam_tracks"]];

function Shop({ w }) {
  useTick(60);
  const [show, setShow] = useState(w.show || "all");
  useEffect(() => setShow(w.show || "all"), [w.show]);
  const list = useRef(null);
  const shop = state.value.fortnite_shop;
  if (!shop) return missing("shop", "cart");
  const sections = new Map();
  for (const o of chosen(shop, { show })) sections.set(o.section, [...(sections.get(o.section) ?? []), o]);
  const pick = (key) => {
    setShow(key);
    if (list.current) list.current.scrollTop = 0;
  };
  return html`
    <div class="fortnite-shop">
      ${w.header !== false && html`
        <div class="fortnite-head">
          <b>${t("fortnite.item_shop")}</b>
          <span>${t("fortnite.resets_in", { time: left(reset()) })}</span>
        </div>
        <div class="fortnite-chips">
          ${CHIPS.map(([key, label]) => {
            const n = chosen(shop, { show: key }).length;
            return (n > 0 || key === show) && html`
              <button key=${key} aria-pressed=${key === show} onClick=${() => pick(key)}>${t(`fortnite.${label}`)}<small>${n}</small></button>`;
          })}
        </div>`}
      <div class="fortnite-list" ref=${list}>
        ${[...sections].map(([name, offers]) => html`
          <section key=${name}>
            ${sections.size > 1 && html`<h3>${name || t("fortnite.more")}</h3>`}
            <div class="fortnite-grid">${offers.map((o) => html`<${Cell} key=${o.id} w=${w} offer=${o} />`)}</div>
          </section>`)}
        ${!sections.size && html`<${Empty} icon="cart" title=${t("fortnite.nothing_here")} />`}
      </div>
    </div>`;
}

function useSlides(list, every) {
  const turn = useTick(Math.max(4, Number(every) || 10));
  const next = list?.length ? list[turn % list.length] : null;
  const [shown, setShown] = useState([]);
  useEffect(() => {
    if (!next) return;
    const img = new Image();
    const show = () => setShown((old) => (old.at(-1)?.id === next.id ? old : [...old.slice(-1), next]));
    img.onload = show;
    img.onerror = show;
    img.src = src(next.img, "large");
    return () => { img.onload = img.onerror = null; };
  }, [next?.id]);
  const slides = shown.filter((s) => list?.some((l) => l.id === s.id));
  return slides.length || !next ? slides : [next];
}

function Showcase({ w }) {
  const shop = state.value.fortnite_shop;
  const offers = shop && chosen(shop, w).filter((o) => o.img);
  const slides = useSlides(offers, w.every);
  if (!shop) return missing("shop", "gift");
  if (!offers.length) return html`<${Empty} icon="gift" title=${t("fortnite.nothing_here")} />`;
  const offer = slides.at(-1);
  if (!offer) return null;
  return html`
    <button class="fortnite-slide" aria-label=${`${offer.name}, ${offer.price} V-Bucks`} onClick=${() => openOffer(w, offer)}>
      ${slides.map((o) => html`<span key=${o.id} class="fortnite-layer" style=${backdrop(o)}><img class=${art(o)} src=${src(o.img, "large")} alt="" /></span>`)}
      <${Badge} offer=${offer} />
      <span class="fortnite-label" style=${shade(offer)}>
        <b>${offer.name}</b>
        <span class="fortnite-line"><${Price} offer=${offer} /><small>${t("fortnite.leaves_in", { time: left(offer.until) })}</small></span>
      </span>
    </button>`;
}

function Story({ id }) {
  const news = state.value.fortnite_news ?? [];
  const [at, setAt] = useState(id);
  const i = Math.max(0, news.findIndex((n) => n.id === at));
  const story = news[i];
  if (!story) return null;
  const go = (by) => setAt(news[(i + by + news.length) % news.length].id);
  return html`
    <div class="fortnite-story">
      ${story.img && html`<img key=${story.id} src=${src(story.img, "large")} alt="" />`}
      <div class="fortnite-about"><h2>${story.title}</h2><p>${story.body}</p></div>
      ${news.length > 1 && html`
        <div class="fortnite-tools">
          <button aria-label=${t("fortnite.previous")} onClick=${() => go(-1)}><${Icon} name="chevron-left" size=${24} /></button>
          <button aria-label=${t("fortnite.next")} onClick=${() => go(1)}><${Icon} name="chevron-right" size=${24} /></button>
        </div>`}
    </div>`;
}

function News({ w }) {
  const news = state.value.fortnite_news;
  const slides = useSlides(news, w.every || 12);
  if (!news) return missing("news", "image");
  if (!news.length) return html`<${Empty} icon="image" title=${t("fortnite.no_news")} />`;
  const story = slides.at(-1);
  if (!story) return null;
  return html`
    <button class="fortnite-slide" aria-label=${story.title} onClick=${() => !editing.value && openSheet(Story, { id: story.id }, w.id)}>
      ${slides.map((s) => html`<span key=${s.id} class="fortnite-layer">${s.img && html`<img src=${src(s.img, "large")} alt="" />`}</span>`)}
      <span class="fortnite-label"><b>${story.title}</b><span class="fortnite-text">${story.body}</span></span>
      ${news.length > 1 && html`<span class="fortnite-steps">${news.map((n) => html`<i key=${n.id} class=${n.id === story.id ? "on" : ""} />`)}</span>`}
    </button>`;
}

function BigMap({ named, plain, names }) {
  const [on, setOn] = useState(names);
  const [zoom, setZoom] = useState(1);
  const pan = useRef(null);
  const last = useRef(1);
  useLayoutEffect(() => {
    const el = pan.current;
    const by = zoom / last.current;
    last.current = zoom;
    if (by === 1) return;
    el.scrollLeft = zoom - by < 0.01 ? (el.scrollWidth - el.clientWidth) / 2 : (el.scrollLeft + el.clientWidth / 2) * by - el.clientWidth / 2;
    el.scrollTop = zoom - by < 0.01 ? (el.scrollHeight - el.clientHeight) / 2 : (el.scrollTop + el.clientHeight / 2) * by - el.clientHeight / 2;
  }, [zoom]);
  return html`
    <div class="fortnite-bigmap">
      <div class="fortnite-pan" ref=${pan}>
        <img style=${`width: ${zoom * 100}vmin; height: ${zoom * 100}vmin`} src=${src(on ? named : plain, "full")} alt=${t("fortnite.map")} />
      </div>
      <div class="fortnite-tools">
        <button aria-label=${t("fortnite.zoom_out")} disabled=${zoom === 1} onClick=${() => setZoom(zoom - 1)}><${Icon} name="minus" size=${22} /></button>
        <button aria-label=${t("fortnite.zoom_in")} disabled=${zoom === 4} onClick=${() => setZoom(zoom + 1)}><${Icon} name="plus" size=${22} /></button>
        <button aria-label=${t("fortnite.show_names")} aria-pressed=${on} onClick=${() => setOn(!on)}><${Icon} name="map-pin" size=${22} /></button>
      </div>
    </div>`;
}

function GameMap({ w }) {
  const map = state.value.fortnite_map;
  if (!map) return missing("map", "map-pin");
  const names = w.names !== false;
  return html`
    <button class="fortnite-slide" aria-label=${t("fortnite.open_map")} onClick=${() => !editing.value && openSheet(BigMap, { ...map, names }, w.id)}>
      <img src=${src(names ? map.named : map.plain, "large")} alt="" />
    </button>`;
}

function Ring({ share, children }) {
  return html`
    <div class="fortnite-ring">
      <svg viewBox="0 0 100 100" aria-hidden="true">
        <circle cx="50" cy="50" r="44" />
        <circle class="on" cx="50" cy="50" r="44" pathLength="100" stroke-dasharray=${`${Math.max(0, Math.min(100, share))} 100`} />
      </svg>
      <div>${children}</div>
    </div>`;
}

function Stats({ w }) {
  const all = state.value.fortnite_stats;
  if (!state.value.fortnite) return missing("stats", "trophy");
  if (!all) return html`<${Empty} icon="trophy" title=${t("fortnite.no_replays")} hint=${t("fortnite.no_replays_hint")} />`;
  const period = all[w.period] ? w.period : "all";
  const s = all[period];
  const cells = [["kd", number(s.kd, 2)], ["kills", number(s.kills)], ["matches", number(s.matches)], ["hours", number(s.minutes / 60, s.minutes < 600 ? 1 : 0)]];
  return html`
    <div class="fortnite-stats">
      <div class="fortnite-head">
        <b>${t("fortnite.stats")}</b>
        <span>${t(`fortnite.${period === "all" ? "lifetime" : period}`)}</span>
      </div>
      <div class="fortnite-numbers">
        <${Ring} share=${s.win_rate}>
          <b data-fit>${number(s.wins)}</b>
          <small>${t("fortnite.wins")}</small>
          <small class="fortnite-rate">${t("fortnite.win_rate_n", { rate: percent(s.win_rate) })}</small>
        <//>
        <dl>${cells.map(([key, text]) => html`<div key=${key}><dt>${t(`fortnite.${key}`)}</dt><dd data-fit>${text}</dd></div>`)}</dl>
      </div>
      <div class="fortnite-recent">
        <small>${t("fortnite.recent")}</small>
        <ol>${all.recent.map((m) => html`<li key=${m.at} class=${m.place === 1 ? "won" : ""}><b>${m.place}</b><span>${m.kills}</span></li>`)}</ol>
      </div>
    </div>`;
}

function clock(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function Match() {
  useTick(1);
  const m = state.value.fortnite_match;
  if (!m || m.state === "off") return html`<${Empty} icon="target" title=${t(m ? "fortnite.game_closed" : "fortnite.is_off")} hint=${t(m ? "fortnite.game_closed_hint" : "fortnite.turn_it_on")} />`;
  if (m.state === "lobby") return html`<${Empty} icon="target" title=${t("fortnite.in_lobby")} hint=${t("fortnite.in_lobby_hint")} />`;
  if (m.state === "joined") return html`<${Empty} icon="target" title=${m.mode || t("fortnite.in_match")} hint=${t("fortnite.in_match_hint")} />`;
  const royale = m.players == null;
  const count = royale ? m.left : m.players;
  const over = m.state === "ended";
  const share = royale ? (m.total && m.started ? m.left / m.total : 1) : m.players / m.max;
  const waiting = !royale || m.phase === "warmup";
  const phase = over ? t("fortnite.match_over") : royale && m.phase ? t(`fortnite.phase_${m.phase}`) : "";
  return html`
    <div class=${`fortnite-match${!over && royale && m.phase === "shrinking" ? " closing" : ""}`} style=${`--share: ${Math.sqrt(share).toFixed(3)}`}>
      <div class="fortnite-head">
        <b data-fit="0.6">${m.mode}</b>
        ${m.started != null && html`<span>${clock((m.ended ?? now()) - m.started)}</span>`}
      </div>
      <div class="fortnite-eye">
        <i /><div>
          <b>${count ?? "–"}${!royale && html`<small>/${m.max}</small>`}</b>
          <span>${t(waiting ? "fortnite.players" : "fortnite.players_left")}</span>
        </div>
      </div>
      ${phase && html`
        <div class="fortnite-phase">
          <b>${phase}</b>
          ${!over && m.circle > 0 && html`<span>${t("fortnite.circle_n", { n: m.circle })}</span>`}
          ${!over && m.since != null && html`<span>${clock(now() - m.since)}</span>`}
        </div>`}
    </div>`;
}

registerWidget("fortnite.match", Match);
registerWidget("fortnite.shop", Shop);
registerWidget("fortnite.showcase", Showcase);
registerWidget("fortnite.map", GameMap);
registerWidget("fortnite.news", News);
registerWidget("fortnite.stats", Stats);
