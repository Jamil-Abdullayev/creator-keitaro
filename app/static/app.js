// Single-page UI: campaign creator + list ("#/") and stream offers editor ("#/campaigns/:id").
// No build step: plain ES module, DOM is built with a tiny hyperscript helper (no innerHTML).

const app = document.getElementById("app");

// --- helpers -------------------------------------------------------------------

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key in el) el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.flat().filter((child) => child != null && child !== false));
  return el;
}

async function api(method, path, body) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("The wrapper backend is not reachable");
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(describeError(payload) || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

function describeError(payload) {
  const detail = payload?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc: ["body", "geo"], msg: "..."}]
    return detail
      .map((e) => `${e.loc?.at(-1) ?? "field"}: ${e.msg.replace(/^Value error, /, "")}`)
      .join("; ");
  }
  return null;
}

/** Replaces the page content; accepts nested arrays of nodes like ``h`` does. */
function mount(...children) {
  app.replaceChildren(...children.flat().filter(Boolean));
}

function toast(message, kind = "info") {
  const el = h("div", { class: `toast ${kind}` }, message);
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), kind === "error" ? 7000 : 3000);
}

/** Runs an async action with the button disabled; errors go to a toast. */
async function run(button, action) {
  if (button) button.disabled = true;
  try {
    return await action();
  } catch (error) {
    toast(error.message, "error");
    return undefined;
  } finally {
    if (button) button.disabled = false;
  }
}

// --- offer autocomplete ----------------------------------------------------------

function offerAutocomplete({ placeholder = "Search offers by name or ID" } = {}) {
  let selected = null;
  let items = [];
  let active = -1;
  let timer = null;
  let requestId = 0;

  const input = h("input", { type: "text", placeholder, autocomplete: "off" });
  const list = h("ul", { hidden: true });
  const root = h("div", { class: "autocomplete" }, input, list);

  const close = () => { list.hidden = true; active = -1; };

  const choose = (offer) => {
    selected = offer;
    input.value = offer.name;
    close();
  };

  const render = () => {
    list.replaceChildren(
      ...(items.length
        ? items.map((offer, index) =>
            h("li", {
              class: index === active ? "active" : "",
              // mousedown fires before the input's blur, so the click is not lost
              onmousedown: (event) => { event.preventDefault(); choose(offer); },
            }, offer.name))
        : [h("li", { class: "empty" }, "No offers found")]),
    );
    list.hidden = false;
  };

  const search = async () => {
    const id = ++requestId;
    try {
      const found = await api("GET", `/offers?q=${encodeURIComponent(input.value.trim())}`);
      if (id !== requestId) return; // a newer keystroke already asked again
      items = found;
      active = -1;
      render();
    } catch (error) {
      toast(error.message, "error");
    }
  };

  input.addEventListener("input", () => {
    selected = null;
    clearTimeout(timer);
    timer = setTimeout(search, 200);
  });
  input.addEventListener("focus", () => { if (!selected) search(); });
  input.addEventListener("blur", close);
  input.addEventListener("keydown", (event) => {
    if (list.hidden) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!items.length) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      active = (active + step + items.length) % items.length;
      render();
    } else if (event.key === "Enter" && active >= 0) {
      event.preventDefault();
      choose(items[active]);
    } else if (event.key === "Escape") {
      close();
    }
  });

  return {
    el: root,
    get value() { return selected; },
    clear() { selected = null; input.value = ""; },
  };
}

// --- home: creator + campaign list -------------------------------------------------

function renderHome() {
  const listCard = h("section", { class: "card" }, h("h2", {}, "Campaigns"), h("p", { class: "muted" }, "Loading…"));
  mount(h("h1", {}, "Campaigns"), creatorCard(), listCard);
  loadCampaigns(listCard);
}

function creatorCard() {
  const name = h("input", { type: "text", id: "name", placeholder: "test_ivanov_campaign1", required: true, maxLength: 255 });
  const geo = h("input", { type: "text", id: "geo", placeholder: "AU or MX, AU, RO", required: true });
  const offer = offerAutocomplete();
  const submit = h("button", { class: "primary", type: "submit" }, "Create");

  const form = h("form", {
    class: "form",
    onsubmit: (event) => {
      event.preventDefault();
      if (!offer.value) {
        toast("Choose an offer from the list", "error");
        return;
      }
      run(submit, async () => {
        const campaign = await api("POST", "/campaigns", {
          name: name.value,
          geo: geo.value,
          offer_id: offer.value.id,
        });
        toast(`Campaign "${campaign.name}" created`);
        location.hash = `#/campaigns/${campaign.id}`;
      });
    },
  },
    h("div", { class: "field" }, h("label", { for: "name" }, "Name"), name),
    h("div", { class: "field" },
      h("label", { for: "geo" }, "Geo"), geo,
      h("span", { class: "hint" }, "ISO country codes, comma separated. Visitors from these countries go to Google.")),
    h("div", { class: "field" },
      h("label", {}, "Offer"), offer.el,
      h("span", { class: "hint" }, "Everyone else goes to this offer.")),
    h("div", {}, submit),
  );

  return h("section", { class: "card" }, h("h2", {}, "New campaign"), form);
}

async function loadCampaigns(card) {
  let campaigns;
  try {
    campaigns = await api("GET", "/campaigns");
  } catch (error) {
    card.replaceChildren(h("h2", {}, "Campaigns"), h("p", { class: "muted" }, error.message));
    return;
  }

  const body = campaigns.length
    ? h("table", {},
        h("thead", {}, h("tr", {},
          h("th", {}, "ID"), h("th", {}, "Name"), h("th", {}, "State"), h("th", { class: "actions" }, ""))),
        h("tbody", {}, campaigns.map((campaign) =>
          h("tr", {},
            h("td", {}, String(campaign.id)),
            h("td", {}, h("a", { href: `#/campaigns/${campaign.id}` }, campaign.name)),
            h("td", {}, h("span", { class: `badge ${campaign.state === "active" ? "" : "off"}` }, campaign.state)),
            h("td", { class: "actions" },
              h("a", { class: "button", href: `#/campaigns/${campaign.id}` }, "Edit offers"), " ",
              h("a", { class: "button", href: campaign.keitaro_url, target: "_blank", rel: "noopener" }, "View in KT ↗"))))))
    : h("p", { class: "muted" }, "No campaigns yet. Create the first one above.");

  card.replaceChildren(h("h2", {}, "Campaigns"), body);
}

// --- editor ---------------------------------------------------------------------------

async function renderEditor(campaignId) {
  mount(h("p", { class: "muted" }, "Loading…"));

  let campaign;
  try {
    try {
      campaign = await api("GET", `/campaigns/${campaignId}`);
    } catch (error) {
      if (error.status !== 404) throw error;
      // First visit: the wrapper has no local copy yet, pull it from Keitaro.
      campaign = await api("POST", `/campaigns/${campaignId}/sync`);
    }
  } catch (error) {
    mount(
      h("div", { class: "breadcrumbs" }, h("a", { href: "#/" }, "Campaigns")),
      h("div", { class: "card" }, error.message));
    return;
  }
  drawEditor(campaign);
}

function drawEditor(campaign) {
  const fetchButton = h("button", {
    onclick: () => run(fetchButton, async () => {
      const hasDrafts = campaign.streams.some((stream) => stream.dirty);
      const fresh = await api("POST", `/campaigns/${campaign.id}/sync`);
      toast(hasDrafts ? "Streams fetched, unpublished changes were discarded" : "Streams fetched from Keitaro");
      drawEditor(fresh);
    }),
  }, "⭳ Fetch streams from KT");

  mount(
    h("div", { class: "breadcrumbs" },
      h("a", { href: "#/" }, "Campaigns"), " / ", campaign.name, " / Keitaro streams"),
    h("div", { class: "toolbar" },
      fetchButton,
      h("a", { class: "button", href: campaign.keitaro_url, target: "_blank", rel: "noopener" }, "View in KT ↗"),
      h("span", { class: "muted small" }, `Fetched ${new Date(campaign.synced_at).toLocaleString()}`)),
    campaign.streams.length
      ? campaign.streams.map((stream) => streamCard(stream, campaign))
      : h("div", { class: "card muted" }, "This campaign has no streams in Keitaro."),
  );
}

function streamCard(stream, campaign) {
  const card = h("section", {});

  // Every stream endpoint answers with the updated stream: swap it in and redraw this card only.
  const act = (button, method, path, body) => run(button, async () => {
    const updated = await api(method, `/streams/${stream.id}${path}`, body);
    campaign.streams = campaign.streams.map((s) => (s.id === updated.id ? updated : s));
    card.replaceWith(streamCard(updated, campaign));
    return updated;
  });

  const head = h("div", { class: "stream-head" },
    h("span", { class: "title" }, `Stream: ${stream.name}`),
    h("span", { class: "muted small" }, `#${stream.position} · ${stream.type} · stream_id ${stream.id}`),
    stream.state !== "active" && h("span", { class: "badge off" }, stream.state),
    stream.dirty && h("span", { class: "badge draft" }, "not published"),
    h("span", { class: "spacer" }),
    stream.dirty && pushButton(act),
    stream.dirty && cancelButton(act));

  if (!stream.editable) {
    card.className = "card stream readonly";
    card.append(head);
    head.append(h("span", { class: "muted small" }, "no offers, managed in Keitaro"));
    return card;
  }

  card.className = `card stream ${stream.dirty ? "dirty" : ""}`;
  card.append(
    head,
    h("div", { class: "stream-body" },
      stream.offers.length
        ? h("table", {},
            h("thead", {}, h("tr", {},
              h("th", {}, "Offer"), h("th", { class: "num" }, "Share"), h("th", { class: "actions" }, "Actions"))),
            h("tbody", {}, stream.offers.map((offer) => offerRow(offer, act))))
        : h("p", { class: "muted", style: "padding: 8px 10px" }, "No offers in this stream.")),
    addOfferBar(act));
  return card;
}

function pushButton(act) {
  const button = h("button", {
    class: "primary",
    onclick: async () => { if (await act(button, "POST", "/publish")) toast("Pushed to Keitaro"); },
  }, "⭱ Push to KT");
  return button;
}

function cancelButton(act) {
  const button = h("button", { onclick: () => act(button, "POST", "/discard") }, "✕ Cancel");
  return button;
}

function offerRow(offer, act) {
  const removed = offer.status === "removed";
  const path = `/offers/${offer.offer_id}`;

  const action = removed
    ? h("button", { onclick: (event) => act(event.currentTarget, "POST", `${path}/restore`) }, "↺ Bring back")
    : h("button", { onclick: (event) => act(event.currentTarget, "DELETE", path) }, "🗑 Remove");

  return h("tr", { class: removed ? "removed" : "" },
    h("td", {}, h("span", { class: "offer-name" }, offer.name)),
    h("td", { class: "num" }, shareCell(offer, removed, act, path)),
    h("td", { class: "actions" }, action));
}

function shareCell(offer, removed, act, path) {
  const cell = h("span", { class: "share" });
  const value = h("button", {
    class: "share-value",
    title: removed ? "" : "Click to set the share by hand (it will be pinned)",
    disabled: removed,
    onclick: () => cell.replaceChildren(shareInput(offer, act, path, () => cell.replaceChildren(value, pin))),
  }, `${offer.share}%`);
  const pin = removed ? null : h("button", {
    class: `pin ${offer.pinned ? "on" : ""}`,
    title: offer.pinned ? "Unpin: the share will be recalculated again" : "Pin: keep this share when others change",
    "aria-pressed": String(offer.pinned),
    onclick: (event) => act(event.currentTarget, "PATCH", path, { pinned: !offer.pinned }),
  }, "📌");
  cell.append(...[value, pin].filter(Boolean));
  return cell;
}

function shareInput(offer, act, path, cancel) {
  const input = h("input", { type: "number", min: 1, max: 100, step: 1, value: offer.share });
  let done = false;
  const commit = () => {
    if (done) return;
    done = true;
    const share = Number(input.value);
    if (!Number.isInteger(share) || share < 1 || share > 100) {
      toast("Share must be a whole number from 1 to 100", "error");
      cancel();
    } else if (share === offer.share) {
      cancel();
    } else {
      act(null, "PATCH", path, { share }).then((updated) => { if (!updated) cancel(); });
    }
  };
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") commit();
    if (event.key === "Escape") { done = true; cancel(); }
  });
  input.addEventListener("blur", commit);
  queueMicrotask(() => { input.focus(); input.select(); });
  return input;
}

function addOfferBar(act) {
  const offer = offerAutocomplete({ placeholder: "Add offer: search by name or ID" });
  const button = h("button", {
    onclick: () => {
      if (!offer.value) {
        toast("Choose an offer from the list", "error");
        return;
      }
      act(button, "POST", "/offers", { offer_id: offer.value.id });
    },
  }, "Add");
  return h("div", { class: "stream-foot" }, offer.el, button);
}

// --- router -------------------------------------------------------------------------------

function route() {
  const match = location.hash.match(/^#\/campaigns\/(\d+)$/);
  if (match) renderEditor(Number(match[1]));
  else renderHome();
}

window.addEventListener("hashchange", route);
route();
