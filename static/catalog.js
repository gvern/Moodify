const get = id => document.getElementById(id);
const selected = new Set();
let data;
let view = "dj";
let limit = 60;

function element(tag, value = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function normalized(value) {
  return value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

async function api(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "La requête a échoué.");
  return payload;
}

function options(id, values, label) {
  const select = get(id);
  const previous = select.value;
  select.replaceChildren(new Option(label, ""), ...values.map(([value, name]) => new Option(name, value)));
  if ([...select.options].some(option => option.value === previous)) select.value = previous;
}

async function refresh() {
  data = await api("/api/catalog");
  const tags = data.catalog.tracks.map(track => data.tags[track.id] || {});
  const genres = [...new Set(tags.flatMap(tag => tag.genres || []))].sort();
  const languages = [...new Set(tags.map(tag => tag.language).filter(Boolean))].sort();
  options("genre", [["__unknown", "Genre à renseigner"], ...genres.map(value => [value, value])], "Tous");
  options("language", [["__unknown", "Langue à renseigner"], ...languages.map(value => [value, value])], "Toutes");
  options("source", [["liked", "Titres likés"], ["history", "Retrouvés dans l’historique"], ...data.catalog.playlists.map(p => [p.id, p.name])], "Toute la collection");
  render();
}

function updateSelection() {
  get("selected").textContent = selected.size ? `(${selected.size})` : "";
}

function trackCard(track, reasons) {
  const card = element("article");
  card.className = "track";
  const check = element("input");
  check.type = "checkbox";
  check.checked = selected.has(track.id);
  check.setAttribute("aria-label", `Sélectionner ${track.title}`);
  check.onchange = () => {
    if (check.checked) selected.add(track.id);
    else selected.delete(track.id);
    updateSelection();
  };
  if (!reasons) card.append(check);
  const info = element("div");
  const tags = data.tags[track.id] || {};
  info.append(element("strong", track.title));
  info.append(element("small", [track.artist, track.album, ...(tags.genres || []), tags.language].filter(Boolean).join(" · ")));
  if (reasons) info.append(element("small", reasons.join(" · ")));
  if (reasons) info.style.gridColumn = "2";
  card.append(info);
  const action = trackAction(track);
  if (action) {
    const link = element("a", action.label);
    link.href = action.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    card.append(link);
  }
  return card;
}

function albumSection(label, tracks) {
  const section = element("details");
  section.append(element("summary", `${label} · ${tracks.length} titre(s)`));
  section.addEventListener("toggle", () => {
    if (section.open && section.childElementCount === 1) section.append(...tracks.map(track => trackCard(track)));
  });
  return section;
}

function renderAudit(container) {
  const audit = data.audit;
  const counts = [
    `${audit.tracks} entrées distinctes · ${audit.liked} titres likés · ${audit.saved} albums enregistrés`,
    `${audit.genre} titres avec un genre · ${audit.language} avec une langue · ${audit.moments} avec une ambiance`,
    `${audit.multi_playlist} titres présents dans plusieurs playlists`,
    `${audit.duplicates} groupes de doublons potentiels · ${audit.without_uri} entrées sans lien Spotify · ${audit.skipped} entrées ignorées`,
  ];
  container.append(...counts.map(line => element("p", line)));
  const history = data.history;
  if (history.events) {
    container.append(element("p", `Historique Spotify · ${history.events} écoutes et passages, ${history.tracks} titres identifiés · du ${history.first} au ${history.last}`));
    container.append(element("p", `${audit.history_only} titres retrouvés uniquement dans l’historique.`));
  }
  container.append(element("h2", "Playlists"));
  for (const p of audit.playlists) {
    container.append(element("article", `${p.name} · ${p.unique} titres distincts · ${p.liked} aussi likés · ${p.repeated} répétitions`));
  }
  container.append(element("h2", "Albums avec plusieurs titres likés"));
  for (const group of audit.albums) container.append(albumSection(`${group[0].album} — ${group[0].artist}`, group));
  container.append(element("h2", "Albums enregistrés"));
  for (const album of data.catalog.saved_albums) {
    const row = element("article", [album.title, album.artist].filter(Boolean).join(" — "));
    const match = /^spotify:album:([a-zA-Z0-9]{22})$/.exec(album.uri);
    if (match) {
      const link = element("a", " · Ouvrir dans Spotify");
      link.href = `https://open.spotify.com/album/${match[1]}`;
      row.append(link);
    }
    container.append(row);
  }
  container.append(element("h2", "Doublons potentiels"));
  for (const group of audit.duplicate_examples) container.append(albumSection(`${group[0].title} — ${group[0].artist}`, group));
}

function render() {
  if (!data) return;
  const results = get("results");
  results.replaceChildren();
  get("browse").hidden = view === "audit" || view === "dj";
  get("dj").hidden = view !== "dj";
  get("more").hidden = true;
  if (view === "dj") return;
  if (view === "audit") {
    renderAudit(results);
    return;
  }
  const query = normalized(get("search").value.trim());
  const genre = get("genre").value;
  const language = get("language").value;
  const source = get("source").value;
  const tracks = data.catalog.tracks.filter(track => {
    const tags = data.tags[track.id] || {};
    return normalized([track.title, track.artist, track.album].join(" ")).includes(query)
      && (!genre || (genre === "__unknown" ? !tags.genres?.length : tags.genres?.includes(genre)))
      && (!language || (language === "__unknown" ? !tags.language : tags.language === language))
      && (!source || (source === "liked" ? track.liked : source === "history" ? track.history_only : track.playlists.includes(source)));
  });
  if (!tracks.length) {
    results.append(element("p", data.catalog.tracks.length ? "Aucun titre pour ces filtres." : "Importe tes fichiers Spotify pour commencer."));
    return;
  }
  const groups = new Map();
  if (view === "albums") {
    for (const track of tracks) {
      const label = track.album ? `${track.album} — ${track.artist}` : "Album inconnu";
      if (!groups.has(label)) groups.set(label, []);
      groups.get(label).push(track);
    }
  }
  const items = view === "tracks" ? tracks : [...groups].sort(([a], [b]) => a.localeCompare(b, "fr"));
  results.append(element("p", `${tracks.length} titre(s)${view === "albums" ? ` · ${groups.size} groupe(s) d’albums` : ""}`));
  for (const item of items.slice(0, limit)) {
    results.append(view === "tracks" ? trackCard(item) : albumSection(...item));
  }
  get("more").hidden = items.length <= limit;
}

document.querySelectorAll("nav button").forEach(button => {
  button.onclick = () => {
    view = button.dataset.view;
    limit = 60;
    document.querySelectorAll("nav button").forEach(item => item.setAttribute("aria-pressed", item === button));
    render();
    if (view === "dj" && !djQueue.length && !djHistory.size) composeDj();
  };
});
for (const id of ["search", "genre", "language", "source"]) get(id).oninput = () => {
  limit = 60;
  render();
};
get("more").onclick = () => { limit += 60; render(); };
get("clear").onclick = () => { selected.clear(); updateSelection(); render(); };

get("import").onsubmit = async event => {
  event.preventDefault();
  const body = new FormData();
  for (const file of get("files").files) body.append("files", file);
  get("status").textContent = "Import en cours…";
  try {
    const result = await api("/api/import", {method: "POST", headers: {"X-Moodify": "1"}, body});
    selected.clear();
    updateSelection();
    get("suggestions").replaceChildren();
    resetDj();
    await refresh();
    if (view === "dj") composeDj();
    get("status").textContent = `${result.tracks} entrées importées.`;
  } catch (error) {
    get("status").textContent = error.message;
  }
};

get("history-import").onsubmit = async event => {
  event.preventDefault();
  const status = get("history-status");
  const button = event.currentTarget.querySelector("button");
  const body = new FormData();
  for (const file of get("history-files").files) body.append("files", file);
  status.textContent = "Import de l’historique…";
  button.disabled = true;
  try {
    const result = await api("/api/history", {
      method: "POST", headers: {"X-Moodify": "1"}, body,
    });
    await refresh();
    status.textContent = `${result.added} nouveaux événements · ${result.duplicates} déjà connus · ${result.skipped} ignorés.`;
    if (view === "dj") composeDj();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
};

get("tags").onsubmit = async event => {
  event.preventDefault();
  const changes = {};
  for (const field of ["language", "genres", "moods"]) {
    const value = get(`tag-${field}`).value.trim();
    if (!value) continue;
    const clean = ["-", "−"].includes(value) ? "" : value;
    changes[field] = field === "language" ? clean : clean.split(",").map(label => label.trim()).filter(Boolean);
  }
  if (!selected.size || !Object.keys(changes).length) {
    get("status").textContent = "Sélectionne des titres et renseigne au moins une étiquette.";
    return;
  }
  try {
    const result = await api("/api/tags", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ids: [...selected], ...changes}),
    });
    await refresh();
    get("status").textContent = `${result.saved} titre(s) mis à jour.`;
  } catch (error) {
    get("status").textContent = error.message;
  }
};

get("recommend").onsubmit = async event => {
  event.preventDefault();
  const container = get("suggestions");
  try {
    const matches = await api(`/api/recommend?q=${encodeURIComponent(get("moment").value)}`);
    container.replaceChildren(...(matches.length ? matches.map(result => trackCard(result.track, result.reasons)) :
      [element("p", "Aucun titre correspondant. Essaie un artiste ou ajoute des étiquettes à ta collection.")]));
  } catch (error) {
    container.replaceChildren(element("p", error.message));
  }
};


const djHistory = new Map();
let djQueue = [];
let djRevision = 0;
let djMoment = "";
let djPresent = [];
let spotify = {configured: false, connected: false};
const services = {spotify: "Spotify", apple: "Apple Music", deezer: "Deezer", youtube: "YouTube Music"};
const sessionKey = "moodify-dj-v1";

function readLocal(storage, key) {
  try { return JSON.parse(storage.getItem(key)); } catch { return null; }
}

function storeLocal(storage, key, value) {
  try { storage.setItem(key, JSON.stringify(value)); } catch { /* Storage is optional. */ }
}

const savedService = readLocal(localStorage, "moodify-service");
if (Object.hasOwn(services, savedService)) get("service").value = savedService;

function trackAction(track) {
  const service = get("service").value;
  const query = encodeURIComponent([track.title, track.artist].filter(Boolean).join(" "));
  const search = {
    spotify: `https://open.spotify.com/search/${query}`,
    apple: `https://music.apple.com/fr/search?term=${query}`,
    deezer: `https://www.deezer.com/fr/search/${query}`,
    youtube: `https://music.youtube.com/search?q=${query}`,
  };
  if (service === "spotify" && /^spotify:track:[A-Za-z0-9]{22}$/.test(track.id)) {
    return {url: `https://open.spotify.com/track/${track.id.slice(14)}`, label: "Ouvrir dans Spotify"};
  }
  return {url: search[service], label: `Chercher sur ${services[service]}`};
}

function collectGuests() {
  return [...get("dj-guests").children].map(row => {
    const fields = Object.fromEntries([...row.querySelectorAll("input")].map(input => [input.dataset.field, input.value.trim()]));
    return {
      name: fields.name,
      likes: fields.likes.split(",").map(value => value.trim()).filter(Boolean),
      avoid: fields.avoid.split(",").map(value => value.trim()).filter(Boolean),
    };
  });
}

function saveDj() {
  storeLocal(sessionStorage, sessionKey, {
    moment: djMoment, present: djPresent, queue: djQueue,
    history: [...djHistory], guests: collectGuests(),
    profile: get("dj-profile").value, phase: get("dj-phase").value,
    length: get("dj-length").value, context: get("dj-context").value,
    saved: Date.now(),
  });
}

function updatePlayback() {
  const track = djQueue[0]?.track;
  get("dj-hero").hidden = !track;
  if (!track) return;
  get("dj-next-title").textContent = track.title;
  get("dj-next-artist").textContent = [track.artist, track.album].filter(Boolean).join(" · ");
  get("dj-play").textContent = get("service").value === "spotify" && spotify.connected ?
    "Lancer le set" : trackAction(track).label;
}

async function refreshSpotify() {
  spotify = await api("/api/playback/spotify");
  get("spotify-connect").hidden = !spotify.configured || spotify.connected;
  get("spotify-disconnect").hidden = !spotify.connected;
  get("spotify-status").textContent = spotify.connected ? "Spotify Connect est connecté." :
    spotify.configured ? "Connecte Spotify pour lancer le set sur ton appareil actif." :
      "Spotify s’ouvre par lien. Le lancement du set nécessite de configurer Spotify Connect.";
  updatePlayback();
}

get("spotify-disconnect").onclick = async () => {
  try {
    await api("/api/playback/spotify/disconnect", {method: "POST", headers: {"X-Moodify": "1"}});
    await refreshSpotify();
  } catch (error) {
    get("spotify-status").textContent = error.message;
  }
};

get("dj-play").onclick = async () => {
  if (!djQueue.length) return;
  const status = get("playback-status");
  if (get("service").value !== "spotify" || !spotify.connected) {
    window.open(trackAction(djQueue[0].track).url, "_blank", "noopener,noreferrer");
    return;
  }
  const uris = djQueue.map(item => item.track.id).filter(id => /^spotify:track:[A-Za-z0-9]{22}$/.test(id));
  get("dj-play").disabled = true;
  try {
    await api("/api/playback/spotify/play", {
      method: "POST", headers: {"Content-Type": "application/json", "X-Moodify": "1"},
      body: JSON.stringify({uris}),
    });
    status.textContent = "Spotify a accepté le lancement du set.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    get("dj-play").disabled = false;
  }
};

get("service").onchange = () => {
  storeLocal(localStorage, "moodify-service", get("service").value);
  get("playback-status").textContent = "";
  get("suggestions").replaceChildren();
  renderDj();
  render();
};

document.querySelectorAll("[data-energy]").forEach(button => {
  button.onclick = () => {
    get("dj-profile").value = button.dataset.energy;
    composeDj();
  };
});

function addGuest(initial = {}) {
  const parent = get("dj-guests");
  if (parent.children.length >= 20) return;
  const guest = element("fieldset");
  guest.className = "filters";
  for (const [field, label, placeholder] of [
    ["name", "Prénom ou pseudo", "Camille"],
    ["likes", "Aime", "Jazz, soul, français"],
    ["avoid", "Évite", "Techno"],
  ]) {
    const wrapper = element("label", label);
    const input = element("input");
    input.dataset.field = field;
    input.placeholder = placeholder;
    input.value = initial[field] || "";
    input.maxLength = field === "name" ? 60 : 1000;
    input.required = field === "name";
    wrapper.append(input);
    guest.append(wrapper);
  }
  const remove = element("button", "Retirer cette personne");
  remove.type = "button";
  remove.onclick = () => guest.remove();
  guest.append(remove);
  parent.append(guest);
  return guest;
}

get("dj-add").onclick = () => addGuest()?.querySelector("input").focus();

function djAction(label, action) {
  const button = element("button", label);
  button.type = "button";
  button.onclick = action;
  return button;
}

function renderDj() {
  const queue = get("dj-queue");
  queue.replaceChildren();
  djQueue.forEach((item, index) => {
    const row = element("li");
    const {track, reasons, guests, energy} = item;
    const matches = [...reasons];
    if (guests.length) matches.push(`Affinités : ${guests.join(", ")}`);
    if (energy) matches.push(`Énergie : ${energy.toLowerCase()}`);
    const card = trackCard(track, matches.length ? matches : ["Correspondance à confirmer"]);
    const actions = element("div");
    actions.className = "dj-actions";
    if (index > 0) {
      actions.append(djAction("Remonter", () => {
        [djQueue[index - 1], djQueue[index]] = [djQueue[index], djQueue[index - 1]];
        renderDj();
      }));
    }
    for (const label of index === 0 ? ["Joué", "Passer"] : ["Passer"]) {
      actions.append(djAction(label, async () => {
        djHistory.set(track.id, label);
        djQueue.splice(index, 1);
        renderDj();
        get("dj-status").textContent = `${djMoment} · ${djQueue.length} titre(s) à suivre.`;
        const revision = djRevision;
        try {
          await api("/api/dj/feedback", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
              track_id: track.id, moment: djMoment, guests: djPresent,
              action: label === "Joué" ? "played" : "skipped",
            }),
          });
        } catch {
          if (revision === djRevision) get("dj-status").textContent += " Retour non enregistré.";
        }
        if (revision === djRevision && !djQueue.length) composeDj();
      }));
    }
    card.append(actions);
    row.append(card);
    queue.append(row);
  });
  get("dj-reset").hidden = !djHistory.size && !djQueue.length;
  updatePlayback();
  saveDj();
}

function resetDj() {
  djRevision++;
  djHistory.clear();
  djQueue = [];
  get("dj-build").disabled = false;
  get("dj-status").textContent = "";
  renderDj();
}

get("dj-reset").onclick = () => { resetDj(); composeDj(); };
get("dj-form").onsubmit = event => {
  event.preventDefault();
  composeDj();
};

function localTime() {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 19);
}

async function composeDj() {
  if (!data?.catalog.tracks.length) {
    get("dj-status").textContent = "Importe ta bibliothèque pour obtenir ton premier set.";
    return;
  }
  const revision = ++djRevision;
  const guests = collectGuests();
  const button = get("dj-build");
  button.disabled = true;
  get("dj-status").textContent = "Composition en cours…";
  try {
    const result = await api("/api/dj", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        context: get("dj-context").value.trim(),
        profile: get("dj-profile").value || undefined,
        local_time: localTime(),
        phase: get("dj-phase").value,
        length: Number(get("dj-length").value),
        guests,
        excluded: [...djHistory.keys()],
      }),
    });
    if (revision !== djRevision) return;
    djMoment = result.moment;
    djPresent = guests.map(guest => guest.name);
    djQueue = result.queue.filter(item => !djHistory.has(item.track.id));
    get("dj-status").textContent = djQueue.length ?
      `${djMoment}${result.inferred ? " · ambiance estimée d’après l’heure" : " · ambiance ajustée"} · ${djQueue.length} titre(s).${result.phases.length ? ` · ${result.phases.join(" / ")}` : ""}` : "Aucun autre morceau disponible pour cette session.";
    renderDj();
  } catch (error) {
    if (revision === djRevision) get("dj-status").textContent = error.message;
  } finally {
    if (revision === djRevision) button.disabled = false;
  }
}

function timelineRow(entry = {}) {
  const row = element("fieldset");
  row.className = "filters";
  const typeLabel = element("label", "Type de repère");
  const kind = element("select");
  kind.name = "kind";
  kind.append(new Option("Phase de vie", "phase"), new Option("Période associée à une personne", "person"));
  kind.value = entry.kind || "phase";
  typeLabel.append(kind);
  row.append(typeLabel);
  for (const [name, label, type] of [
    ["label", "Nom de la phase ou pseudo", "text"], ["start", "Début", "date"], ["end", "Fin (facultative)", "date"],
  ]) {
    const wrapper = element("label", label);
    const input = element("input");
    input.name = name;
    input.type = type;
    input.value = entry[name] || "";
    input.required = name !== "end";
    if (type === "text") input.maxLength = 60;
    wrapper.append(input);
    row.append(wrapper);
  }
  row.append(djAction("Retirer le repère", () => row.remove()));
  return row;
}

function renderTimeline(entries) {
  get("timeline-entries").replaceChildren(...entries.map(timelineRow));
  const phases = [...new Set(entries.filter(entry => entry.kind === "phase").map(entry => entry.label))];
  options("dj-phase", phases.map(phase => [phase, phase]), "Automatique");
}

get("timeline-add").onclick = () => {
  const container = get("timeline-entries");
  if (container.children.length < 200) container.append(timelineRow());
};

get("timeline").onsubmit = async event => {
  event.preventDefault();
  const entries = [...get("timeline-entries").children].map(row =>
    Object.fromEntries([...row.querySelectorAll("input, select")].map(input => [input.name, input.value])));
  try {
    const saved = await api("/api/timeline", {
      method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(entries),
    });
    renderTimeline(saved);
    get("timeline-status").textContent = `${saved.length} repère(s) enregistré(s).`;
    if (view === "dj") composeDj();
  } catch (error) {
    get("timeline-status").textContent = error.message;
  }
};

api("/api/timeline").then(renderTimeline).catch(error => { get("timeline-status").textContent = error.message; });
function restoreDj() {
  const saved = readLocal(sessionStorage, sessionKey);
  if (!saved || Date.now() - saved.saved > 12 * 60 * 60 * 1000) return false;
  const catalog = new Map(data.catalog.tracks.map(track => [track.id, track]));
  djQueue = saved.queue.filter(item => catalog.has(item.track.id)).map(item => ({...item, track: catalog.get(item.track.id)}));
  for (const [id, label] of saved.history) if (catalog.has(id)) djHistory.set(id, label);
  djMoment = saved.moment;
  djPresent = saved.present;
  get("dj-profile").value = saved.profile;
  get("dj-context").value = saved.context;
  get("dj-phase").value = saved.phase;
  get("dj-length").value = saved.length;
  for (const guest of saved.guests) addGuest({name: guest.name, likes: guest.likes.join(", "), avoid: guest.avoid.join(", ")});
  if (!djQueue.length) return false;
  get("dj-status").textContent = `${djMoment} · ${djQueue.length} titre(s) à suivre.`;
  renderDj();
  return true;
}

refreshSpotify().catch(error => { get("spotify-status").textContent = error.message; });
const spotifyResult = new URLSearchParams(location.search).get("spotify");
if (spotifyResult && spotifyResult !== "connected") {
  get("settings").open = true;
  get("status").textContent = "Connexion Spotify interrompue. Tu peux réessayer depuis les réglages.";
}
refresh().then(() => { if (!restoreDj()) composeDj(); }).catch(error => { get("status").textContent = error.message; });
