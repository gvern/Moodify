const get = id => document.getElementById(id);
const selected = new Set();
let data;
let view = "tracks";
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
  options("source", [["liked", "Titres likés"], ...data.catalog.playlists.map(p => [p.id, p.name])], "Toute la collection");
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
  if (track.url) {
    const link = element("a", "Ouvrir dans Spotify");
    link.href = track.url;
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
  get("browse").hidden = view === "audit";
  get("more").hidden = true;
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
      && (!source || (source === "liked" ? track.liked : track.playlists.includes(source)));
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
    await refresh();
    get("status").textContent = `${result.tracks} entrées importées.`;
  } catch (error) {
    get("status").textContent = error.message;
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

refresh().catch(error => { get("status").textContent = error.message; });
