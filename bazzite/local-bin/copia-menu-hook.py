import importlib.util
import pathlib

helper = pathlib.Path(__file__).resolve().parent / "reload-menu.py"
if not helper.exists():
    helper = pathlib.Path("/tmp/reload-menu.py")
spec = importlib.util.spec_from_file_location("reload_menu", helper)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def evaluate(title, expression):
    targets = mod.http_get("/json/list")
    target = next(t for t in targets if t.get("title") == title)
    sock = mod.connect(target["webSocketDebuggerUrl"])
    result = mod.call(sock, "Runtime.evaluate", {"expression": expression, "returnByValue": True})
    sock.close()
    return (
        result.get("result", {}).get("result", {}).get("value"),
        result.get("result", {}).get("exceptionDetails"),
    )


hook, hook_error = evaluate(
    "SharedJSContext",
    r'''(() => {
      async function aggiornaConProgresso() {
        const toast = (body) => {
          try { window.DeckyPluginLoader.toaster.toast({ title: "Libreria", body: body }); } catch (err) {}
        };
        try {
          const result = await window.DeckyBackend.call("loader/call_plugin_method", "Copia Giochi", "refresh_library");
          const body = (result && (result.message || result.error)) || "Scansione avviata";
          toast(body);
          localStorage.setItem("copia-refresh-label", (result && result.ok === false) ? String(result.error || body) : "Scansione in corso...");
          if (result && result.ok === false) return body;
          for (let i = 0; i < 180; i++) {
            await new Promise(r => setTimeout(r, 1000));
            const status = await window.DeckyBackend.call("loader/call_plugin_method", "Copia Giochi", "copy_status");
            const msg = (status && (status.scan_message || status.message)) || "Scansione in corso...";
            localStorage.setItem("copia-refresh-label", status && status.scan ? msg : "Libreria aggiornata");
            if (status && !status.scan) {
              toast(msg || "Libreria aggiornata");
              setTimeout(() => localStorage.setItem("copia-refresh-label", "Aggiorna libreria"), 2500);
              return msg;
            }
            if (i === 0 || i % 3 === 0) toast(msg);
          }
          toast("Scansione ancora in corso");
          return "timeout";
        } catch (error) {
          toast(String(error));
          localStorage.setItem("copia-refresh-label", "Aggiorna libreria");
          return String(error);
        }
      }
      async function passaAPlaynite() {
        const toast = (body) => {
          try { window.DeckyPluginLoader.toaster.toast({ title: "Playnite", body: body }); } catch (err) {}
        };
        try {
          toast("Riavvio su Playnite...");
          const result = await window.DeckyBackend.call("loader/call_plugin_method", "Copia Giochi", "reboot_to_windows");
          if (result && result.ok === false) {
            toast(String(result.error || "Riavvio non riuscito"));
            return String(result.error || "fail");
          }
          return "ok";
        } catch (error) {
          toast(String(error));
          return String(error);
        }
      }
      window.__copiaAggiornaLibreria = aggiornaConProgresso;
      window.__copiaPassaPlaynite = passaAPlaynite;
      if (!window.__copiaRefreshHook) {
        window.__copiaRefreshHook = function (event) {
          if (event.key === "copia-refresh-request") window.__copiaAggiornaLibreria();
          if (event.key === "copia-playnite-request") window.__copiaPassaPlaynite();
        };
        window.addEventListener("storage", window.__copiaRefreshHook);
      }
      return "hooked";
    })()''',
)
print("HOOK", hook, "ERR", hook_error)

inserted, insert_error = evaluate(
    "MainMenu_uid2",
    r'''(() => {
      function requestRefresh(event) {
        if (event) {
          try { event.preventDefault(); } catch (err) {}
          try { event.stopPropagation(); } catch (err) {}
        }
        try { localStorage.setItem("copia-refresh-request", String(Date.now())); } catch (err) {}
      }
      function requestPlaynite(event) {
        if (event) {
          try { event.preventDefault(); } catch (err) {}
          try { event.stopPropagation(); } catch (err) {}
        }
        try { localStorage.setItem("copia-playnite-request", String(Date.now())); } catch (err) {}
      }
      function setLabel(item, text, matchRe) {
        item.setAttribute("aria-label", text);
        const re = matchRe || /^(Libreria|Aggiorna libreria|Scansione|Libreria aggiornata|Passa a Playnite)/;
        const label = [...item.querySelectorAll("*")].find(node => (
          node.childNodes.length === 1 &&
          node.childNodes[0].nodeType === 3 &&
          re.test(node.textContent.trim())
        )) || [...item.querySelectorAll("*")].find(node => node.childNodes.length === 1 && node.childNodes[0].nodeType === 3 && node.textContent.trim().length > 0 && node.textContent.trim().length < 40);
        if (label) label.textContent = text;
      }
      function findLibraryItem() {
        return document.querySelector('[role="menuitem"][aria-label="Libreria"]');
      }
      function wrapperOf(item) {
        return item && item.parentElement;
      }
      function menuTree(menu) {
        let fiber = menu[Object.keys(menu).find(key => key.startsWith("__reactFiber"))];
        while (fiber) {
          let hook = fiber.memoizedState;
          while (hook) {
            const current = hook.memoizedState && hook.memoizedState.current;
            if (current && current.m_rgChildren && current.m_element === menu) return current;
            hook = hook.next;
          }
          fiber = fiber.return;
        }
        return null;
      }
      function paintFocus(item, on) {
        if (!item) return;
        if (on) {
          item.classList.add("Focusable", "gpfocus");
          item.style.background = "rgba(255,255,255,0.12)";
          item.style.boxShadow = "inset 3px 0 0 #1a9fff";
        } else {
          item.classList.remove("gpfocus");
          item.style.background = "";
          item.style.boxShadow = "";
          if (!item.classList.contains("Focusable")) item.classList.add("Focusable");
        }
      }
      function wireItem(item, node, handler) {
        item.tabIndex = 0;
        item.setAttribute("role", "menuitem");
        item.classList.add("Panel", "Focusable");
        if (!item.__copiaWired) {
          item.addEventListener("click", handler);
          item.addEventListener("vgp_onok", handler);
          item.__copiaWired = true;
        }
        if (node && !node.__copiaFocusSub && node.m_Focused && typeof node.m_Focused.Subscribe === "function") {
          node.__copiaFocusSub = node.m_Focused.Subscribe((value) => paintFocus(item, !!value));
          paintFocus(item, !!(node.m_Focused.Value || node.m_Focused.m_currentValue));
        }
      }
      function ensureNode(tree, item, sampleItem) {
        let node = (tree.m_rgChildren || []).find(child => child.m_element === item);
        if (node) return node;
        const sample = (tree.m_rgChildren || []).find(child => child.m_element === sampleItem);
        if (!sample) return null;
        node = new sample.constructor(sample.m_Tree, tree, sample.m_FocusRing);
        node.m_Properties = Object.assign({}, sample.m_Properties, { preferredFocus: false, autoFocus: false, focusable: true });
        node.OnMount(item);
        return node;
      }
      function installRow(opts) {
        const libraryItem = findLibraryItem();
        const libraryWrap = wrapperOf(libraryItem);
        const menu = libraryItem && libraryItem.closest('[role="menu"]');
        const tree = menu && menuTree(menu);
        if (!libraryItem || !libraryWrap || !tree) return "missing";
        let item = document.querySelector(opts.selector);
        let wrap = item && item.parentElement;
        if (!item || !item.isConnected) {
          const after = opts.afterSelector
            ? (document.querySelector(opts.afterSelector) && wrapperOf(document.querySelector(opts.afterSelector))) || libraryWrap
            : libraryWrap;
          wrap = libraryWrap.cloneNode(true);
          item = wrap.querySelector('[role="menuitem"]') || wrap.firstElementChild;
          if (!item) return "no-item";
          item.setAttribute(opts.dataAttr, "1");
          if (opts.extraAttr) item.setAttribute(opts.extraAttr, "1");
          setLabel(item, opts.label, opts.matchRe);
          after.after(wrap);
        } else {
          setLabel(item, opts.labelGetter ? opts.labelGetter() : opts.label, opts.matchRe);
        }
        const node = ensureNode(tree, item, libraryItem);
        if (!node) return "no-sample";
        wireItem(item, node, opts.handler);
        if (typeof tree.EnsureChildrenSorted === "function") tree.EnsureChildrenSorted();
        return "ok";
      }
      function install() {
        const refresh = installRow({
          selector: '[data-copia-item="1"]',
          dataAttr: "data-copia-item",
          extraAttr: "data-copia-refresh",
          label: localStorage.getItem("copia-refresh-label") || "Aggiorna libreria",
          labelGetter: () => localStorage.getItem("copia-refresh-label") || "Aggiorna libreria",
          matchRe: /^(Libreria|Aggiorna libreria|Scansione|Libreria aggiornata)/,
          handler: requestRefresh,
        });
        const playnite = installRow({
          selector: '[data-copia-playnite="1"]',
          afterSelector: '[data-copia-item="1"]',
          dataAttr: "data-copia-playnite",
          label: "Passa a Playnite",
          matchRe: /^(Libreria|Passa a Playnite)/,
          handler: requestPlaynite,
        });
        return JSON.stringify({ refresh, playnite });
      }
      const status = install();
      if (!window.__copiaRowObserver) {
        window.__copiaRowObserver = new MutationObserver(() => {
          if (!document.querySelector('[data-copia-item="1"]') || !document.querySelector('[data-copia-playnite="1"]')) install();
        });
        window.__copiaRowObserver.observe(document.body, { childList: true, subtree: true });
      }
      if (!window.__copiaLabelHook) {
        window.__copiaLabelHook = function (event) {
          if (event.key !== "copia-refresh-label") return;
          const item = document.querySelector('[data-copia-item="1"]');
          if (item) setLabel(item, event.newValue || "Aggiorna libreria");
        };
        window.addEventListener("storage", window.__copiaLabelHook);
      }
      return status;
    })()''',
)
print("ROW", inserted)
print("ROW_ERR", insert_error)
ok = hook == "hooked" and inserted and ("ok" in str(inserted))
raise SystemExit(0 if ok else 1)
