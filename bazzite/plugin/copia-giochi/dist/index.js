import { ButtonItem, PanelSection, PanelSectionRow, staticClasses, afterPatch, findModuleChild, MenuItem } from "@decky/ui";
import { callable, definePlugin, toaster } from "@decky/api";
import { createElement as h, useEffect, useState } from "react";

const listGames = callable("list_games");
const copyToLocal = callable("copy_to_local");
const restoreToPi = callable("restore_to_pi");
const copyStatus = callable("copy_status");
const refreshLibrary = callable("refresh_library");
const menuHooked = callable("menu_hooked");

const state = { byApp: {}, byName: {}, busy: false };

function percent(done, total) {
  if (!total) return 0;
  return Math.max(0, Math.min(100, Math.floor((done / total) * 100)));
}

function labelFor(info) {
  if (!info) return "Copia su SSD";
  if (info.where === "local") return "Riporta sul Pi";
  if (info.where === "copying") return "Copia su SSD in corso";
  return "Copia su SSD";
}

function infoFor(app) {
  const id = String((Number(app && app.appid) >>> 0));
  if (state.byApp[id]) return state.byApp[id];
  const name = String((app && (app.display_name || app.name)) || "").toLowerCase().replace(/\.sh$/, "");
  if (name && state.byName[name]) return state.byName[name];
  return null;
}

async function refreshCache() {
  try {
    const listed = await listGames();
    const byApp = {};
    const byName = {};
    if (Array.isArray(listed)) {
      for (const game of listed) {
        const id = Number(game.appid) >>> 0;
        if (id) byApp[String(id)] = game;
        const name = String(game.name || "").toLowerCase().replace(/\.sh$/, "");
        if (name) byName[name] = game;
      }
    }
    state.byApp = byApp;
    state.byName = byName;
  } catch (error) {
    console.log("Copia Giochi cache", error);
  }
}

async function aggiornaLibreria() {
  try {
    const result = await refreshLibrary();
    toaster.toast({
      title: "Libreria",
      body: (result && (result.message || result.error)) || "Scansione avviata",
    });
  } catch (error) {
    toaster.toast({ title: "Libreria", body: String(error) });
  }
}

function hookRefresh() {
  window.__copiaAggiornaLibreria = aggiornaLibreria;
  if (!window.__copiaRefreshHook) {
    window.__copiaRefreshHook = function (event) {
      if (event.key === "copia-refresh-request") aggiornaLibreria();
    };
    window.addEventListener("storage", window.__copiaRefreshHook);
  }
}

async function onMove(app) {
  const info = infoFor(app);
  const name = (app && app.display_name) || (info && info.name) || "Gioco";
  try {
    if (state.busy || (info && info.where === "copying")) {
      toaster.toast({ title: "Copia Giochi", body: "C'è già una copia in corso" });
      return;
    }
    if (!info) {
      toaster.toast({ title: "Copia Giochi", body: "Questo titolo non è sul disco del Pi" });
      return;
    }
    const result = info.where === "pi" ? await copyToLocal(info.path) : await restoreToPi(info.path);
    if (result && result.ok === false) {
      toaster.toast({ title: "Copia Giochi", body: result.error || "Non riuscito" });
      return;
    }
    toaster.toast({
      title: "Copia Giochi",
      body: info.where === "pi" ? name + ": copia su SSD avviata." : name + " torna sul disco del Pi.",
    });
    refreshCache();
  } catch (error) {
    toaster.toast({ title: "Copia Giochi", body: String(error) });
  }
}

function installMenu() {
  let patched = false;
  let unpatch = function () {};
  function tryPatch() {
    if (patched) return;
    if (!findModuleChild || !afterPatch || !MenuItem) {
      menuHooked("moduli menu assenti");
      return;
    }
    const found = findModuleChild((exp) => {
      const proto = exp && exp.prototype;
      if (!proto || !proto.render || !proto.GetTargetApps) return false;
      const src = String(proto.render);
      return src.indexOf("RemoveShortcut") !== -1 && src.indexOf("GetTargetApps") !== -1;
    });
    const menuClass = found && found.prototype && found.prototype.GetTargetApps ? found : null;
    if (!menuClass) return;
    patched = true;
    menuHooked("menu agganciato");
    unpatch = afterPatch(menuClass.prototype, "render", function (_args, ret) {
      let apps = [];
      try {
        apps = this.GetTargetApps() || [];
      } catch (error) {
        return ret;
      }
      if (apps.length !== 1 || !ret) return ret;
      const app = apps[0];
      const title = app.display_name || "";
      if (/proton|steam linux runtime|steamworks/i.test(title)) return ret;
      const info = infoFor(app);
      if (!info) return ret;
      const item = h(MenuItem, {
        key: "copia-giochi-move",
        onSelected: function () { onMove(app); },
      }, labelFor(info));
      if (Array.isArray(ret)) return [item].concat(ret);
      if (!ret.props) return ret;
      const kids = ret.props.children;
      const next = [item].concat(Array.isArray(kids) ? kids : [kids]);
      return h(ret.type, Object.assign({}, ret.props, { children: next }));
    });
  }
  tryPatch();
  const timer = setInterval(tryPatch, 2000);
  return function () {
    clearInterval(timer);
    if (unpatch) unpatch();
  };
}

function Content() {
  const [games, setGames] = useState([]);
  const [job, setJob] = useState({ busy: false, message: "", done: 0, total: 0, error: "", name: "" });

  async function refresh() {
    try {
      const listed = await listGames();
      const status = await copyStatus();
      setGames(Array.isArray(listed) ? listed : []);
      setJob(status || { busy: false });
      state.busy = !!(status && status.busy);
    } catch (error) {
      setJob({ busy: false, error: String(error), message: "", done: 0, total: 0, name: "" });
    }
  }

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, []);

  async function act(game) {
    try {
      const result = game.where === "pi" ? await copyToLocal(game.path) : await restoreToPi(game.path);
      if (result && result.ok === false) {
        toaster.toast({ title: "Copia Giochi", body: result.error || "Non riuscito" });
      } else if (game.where === "local") {
        toaster.toast({ title: "Copia Giochi", body: "Il gioco usa di nuovo il disco del Pi. Chiudilo e riaprilo." });
      } else {
        toaster.toast({ title: "Copia Giochi", body: "Copia avviata. Puoi chiudere questo menu." });
      }
      refresh();
      refreshCache();
    } catch (error) {
      toaster.toast({ title: "Copia Giochi", body: String(error) });
    }
  }

  const header = job.busy
    ? (job.name || "Copia") + " — " + percent(job.done, job.total) + "%"
    : (job.error || "Nel menu del gioco: Copia su SSD oppure Riporta sul Pi.");

  const rows = [
    h(PanelSectionRow, { key: "scan" },
      h(ButtonItem, {
        layout: "below",
        disabled: !!job.busy || !!job.scan,
        onClick: aggiornaLibreria,
      }, job.scan ? (job.scan_message || "Scansione...") : "Aggiorna libreria")
    ),
    h(PanelSectionRow, { key: "header" }, h("div", null, header)),
  ];

  if (!games.length) {
    rows.push(h(PanelSectionRow, { key: "empty" }, h("div", null, "Nessun gioco collegato al disco del Pi.")));
  }

  for (const game of games) {
    let label = game.name;
    let disabled = !!job.busy;
    if (game.where === "copying") {
      label = game.name + " — copia in corso " + percent(game.size, game.total) + "%";
      disabled = true;
    } else if (game.where === "pi") {
      label = (game.running ? "Aperto: " : "") + game.name + " — copia su SSD";
    } else {
      label = (game.running ? "Aperto: " : "") + game.name + " — riporta sul Pi";
    }
    rows.push(h(PanelSectionRow, { key: game.path },
      h(ButtonItem, {
        layout: "below",
        disabled: disabled,
        onClick: () => act(game),
      }, label)
    ));
  }

  return h(PanelSection, { title: "Disco del Pi" }, rows);
}

function Icon() {
  return h(
    "svg",
    { width: "16", height: "16", viewBox: "0 0 16 16", fill: "currentColor" },
    h("path", { d: "M2 2.5h12v3H2v-3zm0 4h12v7H2v-7zm1.5 1.5v4h9v-4h-9z" })
  );
}

export default definePlugin(() => {
  hookRefresh();
  const unpatch = installMenu();
  refreshCache();
  const timer = setInterval(refreshCache, 3000);
  return {
    name: "Copia Giochi",
    titleView: h("div", { className: staticClasses.Title }, "Copia Giochi"),
    content: h(Content, null),
    icon: h(Icon, null),
    onDismount() {
      clearInterval(timer);
      if (unpatch) unpatch();
      if (window.__copiaAggiornaLibreria === aggiornaLibreria) {
        window.__copiaAggiornaLibreria = undefined;
      }
      if (window.__copiaRefreshHook) {
        window.removeEventListener("storage", window.__copiaRefreshHook);
        window.__copiaRefreshHook = undefined;
      }
    },
  };
});
